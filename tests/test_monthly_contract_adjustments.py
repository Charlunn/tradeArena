"""Financial history stays immutable; a month-end correction is a new entry."""
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
import json
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from test_shared_physical import tiny_room
from arena import server
from arena.statement import build_statement


class MonthlyContractAdjustments(unittest.TestCase):
    def empty_opening_room(self):
        room = tiny_room()
        room.rules = replace(room.rules, initial_user_contract_ratio=0.)
        return room

    def test_missing_sample_stays_explicit_and_month_correction_preserves_history(self):
        room = self.empty_opening_room()
        room.start()
        actor = 'load_cement_002'
        original_interval = deepcopy(room.physical.rows[0])
        original_account = room._interval_account(actor, original_interval)
        self.assertIsNone(original_account['contract_price_yuan_per_kwh'])
        self.assertTrue(original_account['recovery_pending'])
        self.assertEqual(original_account['settlement_status'], 'pending_reference')
        day = room.start_day + timedelta(days=2)
        room.submit('gen_thermal_001', 'sell', day, 0, .1, .01)
        room.submit(actor, 'buy', day, 0, .1, .01)
        self.assertEqual(len(room.market.trades), 1)
        # A registered later-delivery trade can price a monthly reference,
        # but must not alter any earlier provisional financial/physical entry.
        self.assertEqual(room.physical.rows[0], original_interval)
        self.assertEqual(room._interval_account(actor, room.physical.rows[0]), original_account)
        while not room.finished:
            room.advance_day()
        self.assertTrue(room.financial_finalized)
        self.assertEqual(room.physical.rows[0], original_interval)
        self.assertTrue(room.settlements[actor][0].point_rows[0]['recovery_pending'])
        sheet = build_statement(room.settlements['gen_thermal_001'],room.rules.version,'confirmed',[],
                                spot_rule_version=room.spot_rules['version'])
        self.assertEqual(sheet['financial_status'],'pending_reference')
        self.assertTrue(sheet['known_amount_only'])
        self.assertGreater(sheet['pending_reference_points'],0)
        final = room._interval_account(actor, room.physical.rows[0])
        self.assertFalse(final['recovery_pending'])
        self.assertAlmostEqual(final['contract_price_yuan_per_kwh'], .1)
        self.assertAlmostEqual(final['original_cash_yuan'] + final['settlement_adjustment_yuan'], final['cash_yuan'])
        self.assertTrue(room.settlement_adjustments[actor])
        analysis = next(row for row in server.subject_analysis(room, {}) if row['seat_id'] == actor)
        expected_total = sum(row['total_yuan'] for row in room.display_settlements(actor))
        self.assertAlmostEqual(analysis['simulated_settlement_yuan'], expected_total, places=2)
        self.assertEqual(analysis['simulated_settlement_yuan'], analysis['training_evaluation']['settled_energy_yuan'])
        for entry in room.settlement_adjustments[actor]:
            self.assertAlmostEqual(entry['original_total_yuan'] + entry['adjustment_yuan'], entry['final_total_yuan'])
            for p in entry['point_rows']:
                self.assertAlmostEqual(p['original_cash_yuan'] + p['adjustment_yuan'], p['final_cash_yuan'])
        # A missing generator-day sample is not manufactured by monthly finality.
        gen = room._interval_account('gen_thermal_001', room.physical.rows[0])
        self.assertTrue(gen['recovery_pending'])
        self.assertIsNone(gen['contract_price_yuan_per_kwh'])
        before = deepcopy((room.settlement_adjustments, room.monthly_adjustment_ledger))
        room._finalize_month()
        self.assertEqual(before, (room.settlement_adjustments, room.monthly_adjustment_ledger))
        for correction in room.monthly_adjustment_ledger:
            self.assertAlmostEqual(correction['account_adjustment_yuan'] + correction['clearing_pool_adjustment_yuan'], 0.)

    def test_partial_month_end_is_not_claimed_as_final_monthly_reference(self):
        room = tiny_room(horizon_days=1)  # Oct 28 through Oct 30, not month end.
        room.start()
        while not room.finished:
            room.advance_day()
        self.assertFalse(room.financial_finalized)
        self.assertEqual(room.monthly_adjustment_ledger, [])
        self.assertNotEqual(room.world_snapshot('load_cement_002')['financial_status']['phase'], 'final')

    def test_teacher_json_exports_nonzero_adjustments_and_matches_archive(self):
        room = self.empty_opening_room()
        room.start()
        actor = 'load_cement_002'
        day = room.start_day + timedelta(days=2)
        # Hour8 has already been physically committed before the10am trade.
        # Its later monthly reference produces a nonzero recovery correction.
        room.submit('gen_thermal_001', 'sell', day, 8, .284, .01)
        room.submit(actor, 'buy', day, 8, .284, .01)
        room.advance_day()
        original = deepcopy(room.settlements[actor][0])
        with TemporaryDirectory() as directory, patch.object(server, 'ROOM_DATA', Path(directory)):
            provisional = server.training_export('jsonadjust01', room)
            self.assertFalse(provisional['financial_finalized'])
            self.assertEqual(provisional['financial_status']['phase'], 'pending_reference')
            self.assertEqual(provisional['settlement_adjustments'], {})
            self.assertEqual(provisional['monthly_adjustment_ledger'], [])
            while not room.finished:
                room.advance_day()
            exported = json.loads(json.dumps(server.training_export('jsonadjust01', room), allow_nan=False))
            buffer = BytesIO()
            server.write_training_archive('jsonadjust01', room, buffer)
        self.assertEqual(room.settlements[actor][0], original)
        self.assertTrue(exported['financial_finalized'])
        # Finalizing the calendar cannot resolve generator days without samples.
        self.assertEqual(exported['financial_status']['phase'], 'pending_reference')
        self.assertTrue(exported['financial_status']['known_amount_only'])
        self.assertGreater(exported['financial_status']['pending_reference_account_points'], 0)
        self.assertEqual(exported['financial_versions'], 'immutable_provisional_plus_monthly_adjustment')
        self.assertIn('Immutable original', exported['posthoc_settlements_note'])
        with ZipFile(buffer) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            configuration = json.loads(archive.read('configuration.json'))
            adjustments = [json.loads(line) for line in archive.open('settlement_adjustments.jsonl')]
            originals = [json.loads(line) for line in archive.open('settlements.jsonl')]
            analyses = [json.loads(line) for line in archive.open('subject_analysis.jsonl')]
            pool = [json.loads(line) for line in archive.open('monthly_adjustment_ledger.jsonl')]
        self.assertEqual(exported['initial_contract_manifest'], configuration['initial_contract_manifest'])
        self.assertEqual(exported['financial_schema_version'], manifest['financial_schema_version'])
        self.assertEqual(exported['financial_versions'], manifest['financial_versions'])
        self.assertEqual(exported['financial_finalized'], configuration['financial_finalized'])
        self.assertEqual(exported['reference_policy'], configuration['reference_policy'])
        self.assertEqual(exported['rounding_policy'], configuration['rounding_policy'])
        self.assertEqual(exported['monthly_adjustment_ledger'], pool)
        self.assertEqual(exported['financial_status']['pending_reference_account_points'],
                         sum(row['pending_reference_accounts'] for row in pool))
        self.assertEqual(exported['subject_analysis'], analyses)
        for seat, bills in exported['posthoc_settlements'].items():
            # JSON groups originals by seat; ZIP adds that key to each row.
            self.assertEqual(bills, [{key: value for key, value in row.items() if key != 'seat_id'}
                                     for row in originals if row['seat_id'] == seat])
            changes = exported['settlement_adjustments'].get(seat, [])
            self.assertEqual(changes, [row for row in adjustments if row['actor'] == seat])
            total = sum((Decimal(str(row['total_yuan'])) for row in bills), Decimal(0))
            total += sum((Decimal(str(row['adjustment_yuan'])) for row in changes), Decimal(0))
            analysis = next(row for row in exported['subject_analysis'] if row['seat_id'] == seat)
            self.assertEqual(total, Decimal(str(analysis['simulated_settlement_yuan'])))
        self.assertNotEqual(fsum(row['adjustment_yuan'] for row in exported['settlement_adjustments'][actor]), 0.)
        generator = 'gen_thermal_001'
        pending_point = next(row for row in room.settlements[generator][0].point_rows
                             if row['recovery_pending'])
        final_point = room._interval_account(generator, room.physical.rows[pending_point['step']], final=True)
        self.assertTrue(final_point['recovery_pending'])
        self.assertIsNone(final_point['contract_price_yuan_per_kwh'])
        original_point = exported['posthoc_settlements'][generator][0]['point_rows'][pending_point['point']]
        self.assertTrue(original_point['recovery_pending'])
        self.assertIsNone(original_point['contract_price_yuan_per_kwh'])
        self.assertFalse(any(point['point'] == pending_point['point']
                             for change in exported['settlement_adjustments'].get(generator, [])
                             if change['delivery_day'] == pending_point['day']
                             for point in change['point_rows']))

    def test_production_restart_rebuilds_original_and_adjustment_identically(self):
        room = tiny_room()
        room.start()
        while not room.finished:
            room.advance_day()
        with TemporaryDirectory() as directory, patch.object(server, 'DATA', Path(directory)):
            server.save_room('adjust000001', room)
            restored = server.load_room('adjust000001')
            self.assertEqual(room.interval_ledger, restored.interval_ledger)
            self.assertEqual(room.settlement_adjustments, restored.settlement_adjustments)
            self.assertEqual(room.monthly_adjustment_ledger, restored.monthly_adjustment_ledger)
            self.assertEqual(room.display_settlements('load_cement_002'), restored.display_settlements('load_cement_002'))


if __name__ == '__main__':
    unittest.main()
