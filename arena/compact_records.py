"""Lossless, process-local storage for immutable historical economic records.

Pickle bytes are produced and consumed only inside this process. They are never
persisted, accepted from a request, or loaded from an archive. Room commands
remain the durable source of truth. Public serializers materialize ordinary
Python records explicitly; this container is not a JSON list impersonator.
"""
from collections import OrderedDict
from collections.abc import MutableSequence, Sequence
from copy import deepcopy
from dataclasses import fields, is_dataclass, replace
from operator import index as integer_index
import pickle
import zlib


class ImmutableDict(dict):
    def _immutable(self, *args, **kwargs):
        raise TypeError("committed economic record is immutable")
    __setitem__ = __delitem__ = __ior__ = clear = pop = popitem = setdefault = update = _immutable
    def __deepcopy__(self, memo):
        return self
    def __reduce_ex__(self, protocol):
        return type(self), (dict(self),)


class ImmutableList(list):
    def _immutable(self, *args, **kwargs):
        raise TypeError("committed economic record is immutable")
    __setitem__ = __delitem__ = __iadd__ = __imul__ = append = clear = extend = insert = pop = remove = reverse = sort = _immutable
    def __deepcopy__(self, memo):
        return self
    def __reduce_ex__(self, protocol):
        return type(self), (list(self),)


class ImmutableTuple(tuple):
    def __deepcopy__(self, memo):
        return self
    def __reduce_ex__(self, protocol):
        return type(self), (tuple(self),)


_SCALAR_TYPES = frozenset((str, int, float, bool, bytes, type(None)))


def immutable_record(value):
    # Physical rows and 96-point bills contain millions of scalar leaves. These
    # exact built-in types are already immutable; avoid container/dataclass
    # introspection for every leaf while retaining the same recursive freeze.
    # Subclasses still take the original path (including dataclass subclasses).
    if type(value) in _SCALAR_TYPES:
        return value
    if isinstance(value, (ImmutableDict, ImmutableList, ImmutableTuple)):
        return value
    if isinstance(value, dict):
        return ImmutableDict({key: immutable_record(item) for key, item in value.items()})
    if isinstance(value, list):
        return ImmutableList(immutable_record(item) for item in value)
    if isinstance(value, tuple):
        return ImmutableTuple(immutable_record(item) for item in value)
    if is_dataclass(value) and not isinstance(value, type):
        return replace(value, **{field.name: immutable_record(getattr(value, field.name)) for field in fields(value)})
    return value


def physical_summary(row):
    """Published historical scalars, computed in the original dict order."""
    return {"step": row["step"], "day": row["day"], "point": row["point"],
            "total_supply_mwh": -sum(min(q, 0.) for q in row["meters_mwh"].values()),
            "total_demand_mwh": sum(max(q, 0.) for q in row["meters_mwh"].values()),
            "total_requested_mwh": sum(row["requested_mw"].values())*.25,
            "unserved_mwh": sum(row["unserved_mw"].values())*.25,
            "prices_yuan_per_mwh": dict(row["prices_yuan_per_mwh"]),
            "raw_nodal_marginal_yuan_per_mwh": dict(row["raw_nodal_marginal_yuan_per_mwh"]),
            "user_price_yuan_per_mwh": row["user_price_yuan_per_mwh"]}


def settlement_input(row):
    """Exact committed inputs needed for metering and V6 interval accounts."""
    keys = ("step", "day", "point", "meters_mwh", "prices_yuan_per_mwh",
            "user_price_yuan_per_mwh", "settlement_references")
    return {key: row[key] for key in keys if key in row}


class PackedValue:
    """Opaque bytes generated from a trusted in-memory record, never external IO."""
    __slots__ = ("_bytes", "_summary", "_input_bytes")
    def __init__(self, record):
        self._bytes = zlib.compress(pickle.dumps(immutable_record(record), protocol=5), level=1)
        # Daily aggregation needs scalar totals, not 96 expanded point records.
        self._summary = (replace(record, point_rows=())
                         if is_dataclass(record) and hasattr(record, "point_rows") else None)
        self._input_bytes = None
        if isinstance(record, dict) and all(key in record for key in (
                "meters_mwh", "requested_mw", "unserved_mw", "raw_nodal_marginal_yuan_per_mwh", "user_price_yuan_per_mwh")):
            self._summary = immutable_record(physical_summary(record))
            self._input_bytes = zlib.compress(pickle.dumps(immutable_record(settlement_input(record)), protocol=5), level=1)
    def unpack(self):
        return pickle.loads(zlib.decompress(self._bytes))
    def unpack_input(self):
        return pickle.loads(zlib.decompress(self._input_bytes)) if self._input_bytes is not None else settlement_input(self.unpack())
    def __deepcopy__(self, memo):
        return self


class CompactSequence(MutableSequence):
    """List semantics with optional packed entries and a bounded decode cache.

    The index list is private to each deepcopy; immutable packed bytes may be
    shared. Unpacked entries are deep-copied normally, so live current-day records
    remain detached from candidates and export captures.
    """
    def __init__(self, values=(), *, cache_size=0):
        self._items = list(values)
        self._cache_size = cache_size
        self._cache = OrderedDict()
        self._input_cache = OrderedDict()
        self._packed_prefix = 0
    def __len__(self):
        return len(self._items)
    def _index(self, value):
        value = integer_index(value)
        if value < 0:
            value += len(self)
        if not 0 <= value < len(self):
            raise IndexError("record index out of range")
        return value
    def __getitem__(self, key):
        if isinstance(key, slice):
            return [self[index] for index in range(*key.indices(len(self)))]
        key = self._index(key)
        value = self._items[key]
        if not isinstance(value, PackedValue):
            return value
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        decoded = value.unpack()
        if self._cache_size:
            self._cache[key] = decoded
            while len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
        return decoded
    def __setitem__(self, key, value):
        if isinstance(key, slice):
            self._items[key] = list(value)
            self._cache.clear()
            self._input_cache.clear()
            self._packed_prefix = 0
        else:
            key = self._index(key)
            self._items[key] = value
            self._cache.pop(key, None)
            self._input_cache.pop(key, None)
            self._packed_prefix = min(self._packed_prefix, key)
    def __delitem__(self, key):
        del self._items[key if isinstance(key, slice) else self._index(key)]
        self._cache.clear()
        self._input_cache.clear()
        self._packed_prefix = 0
    def insert(self, index, value):
        self._items.insert(integer_index(index), value)
        self._cache.clear()
        self._input_cache.clear()
        self._packed_prefix = 0
    def append(self, value):
        self._items.append(value)
    def append_packed(self, value):
        self._items.append(PackedValue(value))
    def iter_summaries(self, start=0, stop=None):
        stop = len(self) if stop is None else min(stop, len(self))
        for index in range(start, stop):
            item = self._items[index]
            yield item._summary if isinstance(item, PackedValue) and item._summary is not None else (
                item.unpack() if isinstance(item, PackedValue) else item)
    def iter_inputs(self, start=0, stop=None):
        stop = len(self) if stop is None else min(stop, len(self))
        for index in range(start, stop):
            item = self._items[index]
            if not isinstance(item, PackedValue):
                yield settlement_input(item)
            else:
                if not self._cache_size:
                    yield item.unpack_input()
                    continue
                if index not in self._input_cache:
                    self._input_cache[index] = item.unpack_input()
                self._input_cache.move_to_end(index)
                while len(self._input_cache) > self._cache_size:
                    self._input_cache.popitem(last=False)
                # Physical histories configure a 96-row cache. Other compact
                # sequences do not use this physical-only projection.
                yield self._input_cache[index]
    def extend_compact(self, other):
        if not isinstance(other, CompactSequence):
            raise TypeError("expected compact records")
        self._items.extend(deepcopy(other._items))
    def pack_range(self, start=0, stop=None):
        stop = len(self) if stop is None else min(stop, len(self))
        for key in range(max(0, start), stop):
            if not isinstance(self._items[key], PackedValue):
                self._items[key] = PackedValue(self._items[key])
            self._cache.pop(key, None)
            self._input_cache.pop(key, None)
    def pack_before(self, stop):
        stop = min(stop, len(self))
        self.pack_range(self._packed_prefix, stop)
        self._packed_prefix = max(self._packed_prefix, stop)
    def __deepcopy__(self, memo):
        clone = type(self)(cache_size=self._cache_size)
        memo[id(self)] = clone
        clone._items = deepcopy(self._items, memo)
        clone._packed_prefix = self._packed_prefix
        return clone
    def __eq__(self, other):
        if not isinstance(other, Sequence):
            return NotImplemented
        return len(self) == len(other) and all(left == right for left, right in zip(self, other))


class RecordRange(Sequence):
    """A day index into the authoritative history, without duplicate row owners."""
    def __init__(self, records, start, stop):
        self.records, self.start, self.stop = records, start, stop
    def __len__(self):
        return self.stop - self.start
    def __getitem__(self, key):
        if isinstance(key, slice):
            return [self[index] for index in range(*key.indices(len(self)))]
        key = integer_index(key)
        if key < 0:
            key += len(self)
        if not 0 <= key < len(self):
            raise IndexError("day record index out of range")
        return self.records[self.start + key]
    def __setitem__(self, key, value):
        key = integer_index(key)
        if key < 0:
            key += len(self)
        if not 0 <= key < len(self):
            raise IndexError("day record index out of range")
        self.records[self.start + key] = value
    def __deepcopy__(self, memo):
        clone = type(self)(deepcopy(self.records, memo), self.start, self.stop)
        memo[id(self)] = clone
        return clone
    def __eq__(self, other):
        if not isinstance(other, Sequence):
            return NotImplemented
        return len(self) == len(other) and all(left == right for left, right in zip(self, other))


def plain_records(value):
    """Explicit JSON/export boundary; retain all values and ordinary list types."""
    if isinstance(value, (CompactSequence, RecordRange)):
        return [plain_records(item) for item in value]
    if isinstance(value, dict):
        return {key: plain_records(item) for key, item in value.items()}
    if isinstance(value, list):
        return [plain_records(item) for item in value]
    if isinstance(value, tuple):
        return tuple(plain_records(item) for item in value)
    return value
