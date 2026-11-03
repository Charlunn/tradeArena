"""Opt-in, process-local counters for the offline restore experiment.

No loader behavior changes. Times are inclusive and must not be summed across
nested labels; the top-level wall/CPU measurement remains authoritative.
"""
from collections import Counter, defaultdict
from contextlib import ExitStack
from functools import wraps
from time import perf_counter, process_time
from unittest.mock import patch


class HistoryProfile:
    def __init__(self, checkpoint):
        self.cp = checkpoint
        self.stack = []
        self.calls = Counter()
        self.records = Counter()
        self.wall = defaultdict(float)
        self.cpu = defaultdict(float)
        self.prepares = []
        self.prefix_physical_stop = None
        self.patches = ExitStack()

    def _wrap(self, owner, name, label, *, record=False):
        original = getattr(owner, name)

        @wraps(original)
        def wrapped(*args, **kwargs):
            parent = self.stack[-1] if self.stack else 'history_materialization'
            selected = label(*args, **kwargs) if callable(label) else label
            self.calls[selected] += 1
            if selected == 'tail_economics' and self.prefix_physical_stop is None:
                self.prefix_physical_stop = len(args[0].physical.rows)
            if record:
                self.records[parent + ':' + selected] += 1
                if selected == 'json_record_unpack':
                    self.records[parent + ':' + selected + ':' + args[0]._kind] += 1
                if (selected == 'local_record_pack' and self.prefix_physical_stop is not None
                        and isinstance(args[1], dict) and 'step' in args[1]
                        and args[1]['step'] < self.prefix_physical_stop):
                    self.records[parent + ':' + selected + ':prefix_physical'] += 1
            before = self.records.copy() if selected == 'export_prepare' else None
            wall, cpu = perf_counter(), process_time()
            self.stack.append(selected)
            try:
                return original(*args, **kwargs)
            finally:
                self.stack.pop()
                elapsed = perf_counter() - wall
                self.wall[selected] += elapsed
                self.cpu[selected] += process_time() - cpu
                if before is not None:
                    self.prepares.append({'wall_seconds': elapsed,
                                          'records': dict(self.records - before)})

        self.patches.enter_context(patch.object(owner, name, wrapped))

    def __enter__(self):
        from arena.compact_records import PackedValue
        cp = self.cp
        self._wrap(cp, 'read_document', lambda path, *a, **kw:
                   'checkpoint_read_budget_parse' if str(path).endswith('shadow.json') else 'archive_read_budget_parse')
        for name, label in [('loads_document', 'body_budget_parse'),
                            ('decode', 'body_decode'), ('digest', 'binding_digest'),
                            ('tail', 'tail_economics')]:
            self._wrap(cp, name, label)
        for name, label in [('_room_from_archive', 'initial_room'),
                            ('_prepare_export_records', 'export_prepare'),
                            ('_index_room_decisions', 'outbox_index')]:
            self._wrap(cp.server, name, label)
        # replay is a bound classmethod. A staticmethod wrapper preserves that
        # binding when accessed through Market, without inserting another cls.
        replay = cp.Market.replay
        class BoundReplay:
            call = staticmethod(replay)
        self._wrap(BoundReplay, 'call', 'market_replay')
        self.patches.enter_context(patch.object(cp.Market, 'replay', staticmethod(BoundReplay.call)))
        for owner, name, label in [
                (cp.JsonCheckpointRecord, '__init__', 'json_record_pack'),
                (cp.JsonCheckpointRecord, 'unpack', 'json_record_unpack'),
                (cp.JsonCheckpointRecord, 'unpack_input', 'json_record_input_unpack'),
                (PackedValue, '__init__', 'local_record_pack'),
                (PackedValue, 'unpack', 'local_record_unpack')]:
            self._wrap(owner, name, label, record=True)
        return self

    def __exit__(self, *args):
        return self.patches.__exit__(*args)

    def result(self):
        return {'calls': dict(self.calls), 'records_by_parent': dict(self.records),
                'inclusive_wall_seconds': dict(self.wall),
                'inclusive_cpu_seconds': dict(self.cpu),
                'export_prepares': self.prepares,
                'timing_note': 'Nested inclusive times overlap; do not sum them. Oracle excluded.'}
