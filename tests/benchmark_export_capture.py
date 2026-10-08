"""Synthetic export-size stress probe; not physical-model or browser acceptance.

Builds independent schema-shaped account point dictionaries for the full roster.
No archived rooms, credentials, sessions or external files are read.
"""
import argparse
import ctypes
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from arena import server as api
from arena.config import load_rules_for_date
from arena.room import TrainingRoom
from arena.settlement import SettlementResult


class Counters(ctypes.Structure):
    _fields_ = [('cb', ctypes.c_ulong), ('PageFaultCount', ctypes.c_ulong),
               ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
               ('QuotaPeakPagedPoolUsage', ctypes.c_size_t), ('QuotaPagedPoolUsage', ctypes.c_size_t),
               ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t), ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
               ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t)]


def memory():
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    ctypes.windll.kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    query = ctypes.windll.psapi.GetProcessMemoryInfo
    query.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
    if not query(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError()
    return {'working_set_bytes': counters.WorkingSetSize, 'peak_working_set_bytes': counters.PeakWorkingSetSize,
            'private_bytes': counters.PagefileUsage, 'peak_private_bytes': counters.PeakPagefileUsage}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--days', type=int, default=8)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    start = date(2026, 10, 1)
    room = TrainingRoom(load_rules_for_date(start), start, 71, '', '',
                        training_end_day=start + timedelta(days=args.days - 1),
                        physical_options={'npc_enabled': False})
    claimable = [row.id for row in room.roster if row.kind != 'retail_customer']
    fields = ('meter_mwh', 'contract_mwh', 'base_contract_mwh', 'fusion_contract_mwh',
        'contract_cash_yuan', 'spot_cash_yuan', 'recovery_charge_yuan', 'cash_yuan',
        'physical_cash_yuan', 'contract_effect_yuan', 'price_yuan_per_mwh',
        'reference_price_yuan_per_mwh', 'over_contract_exposure_mwh', 'under_contract_exposure_mwh',
        'contract_price_yuan_per_kwh', 'original_cash_yuan', 'settlement_adjustment_yuan',
        'net_contract_mwh', 'contract_value_yuan', 'spot_price_yuan_per_kwh', 'spot_energy_yuan',
        'contract_adjustment_yuan', 'total_yuan')
    began = monotonic()
    for offset in range(args.days):
        day = start + timedelta(days=offset)
        for point in range(96):
            row = {'step': offset * 96 + point, 'day': str(day), 'point': point,
                   'meters_mwh': {key: .01 for key in claimable}, 'prices_yuan_per_mwh': {'west': 180., 'central': 180., 'east': 180.}}
            room.physical.rows.append(row)
            room.physical._day_rows.setdefault(str(day), []).append(row)
            room.interval_ledger.append({'step': row['step'], 'day': str(day), 'point': point, 'cash_balance_yuan': 0.})
        for actor in claimable:
            points = tuple({**dict.fromkeys(fields, .01), 'day': str(day), 'point': point,
                'step': offset * 96 + point, 'period': point // 4, 'settlement_mode': 'volume_difference',
                'settlement_status': 'provisional', 'recovery_pending': False, 'as_of_trade_count': 0,
                'reference_scope': 'synthetic-stress', 'reference_version': 'stress-v1',
                'contract_price_source': 'synthetic-stress'} for point in range(96))
            room.settlements[actor].append(SettlementResult(actor, day, 0., 0., 0., point_rows=points))
        # The service enforces append-only records before each durable save;
        # this shape-only probe follows that lifecycle once per synthetic day.
        api._prepare_export_records(room)
    room.physical.step = args.days * 96
    room.current_point = 96
    room.contract_book
    before = memory()
    with TemporaryDirectory() as folder:
        old = api.ROOM_DATA
        api.ROOM_DATA = Path(folder)
        try:
            capture = api.capture_training_export('synthetic1350', room)
        finally:
            api.ROOM_DATA = old
        result = {'fixture': 'independent synthetic schema stress; not simulated physical acceptance',
                  'participants': len(room.roster), 'settlement_accounts': len(claimable),
                  'days': args.days, 'physical_points': len(room.physical.rows),
                  'account_points': len(claimable) * args.days * 96,
                  'build_seconds': monotonic() - began - capture.boundary['capture_seconds'],
                  'capture_seconds': capture.boundary['capture_seconds'], 'memory_before': before,
                  'memory_after_capture': memory()}
        args.output.write_text(json.dumps(result, indent=2), encoding='utf-8')
        print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
