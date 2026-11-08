"""Regression for deferred dates after a per-attendance quota budget is spent."""
from datetime import date
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch
from arena.room import TrainingRoom, token_hash
from arena.config import load_rules_for_date
from arena import npc_controller
from tests.unified_fixture import WorldAPITestCase

class ArrivalBudgetTests(TestCase):
    def test_unassessed_dates_can_be_queued_on_later_attendance(self):
        day = date(2026, 10, 1)
        rules = replace(load_rules_for_date(day), max_monthly_actions=4)
        room = TrainingRoom(rules, day, 73, token_hash('synthetic-host'),
            token_hash('synthetic-invite'), roster_saved=WorldAPITestCase.small_roster(),
            horizon_days=7, physical_options={'npc_policy':'enterprise-reconstruction-v1',
                                             'npc_arrivals':True})
        actor = 'gen_hydro_001'  # periodic, phase 2 for this seed
        real_declaration = npc_controller._declaration
        def declaration(room, actor_id, delivery, hour, profile, remaining, *, assessment=None):
            # Keep the real assessment schema, but control the one-hour order
            # for this arrival-budget test. It is not an economic-policy test.
            if hour != 12:
                assessment.update(period=hour, reason='fixture_unselected_hour')
                return None
            real_declaration(room, actor_id, delivery, hour, profile, remaining,
                             assessment=assessment)
            self.assertIn('observation', assessment)
            assessment['reason'] = 'proposed_order'
            return {'delivery_day':delivery, 'period':hour, 'side':'sell',
                    'quantity_mwh':.001, 'price':room.rules.fusion_price_max}
        with patch.object(room, '_active_ai', return_value=[actor]), \
             patch('arena.npc_controller._declaration', side_effect=declaration) as declarations, \
             patch('arena.npc_arrival_adapter._revise_plan', return_value=0):
            room.start()
            room.advance_tick()  # opening allowance: three batches, one reserved
            self.assertEqual(room.market.actions_used(actor), 3)
            self.assertEqual(len(room.npc_states[actor].attempted_maturities), 3)
            while room.current_point < 43:
                room.advance_tick()
            self.assertEqual(room.market.actions_used(actor), 4)
            self.assertEqual(len(room.npc_states[actor].attempted_maturities), 4)
            self.assertTrue(all(o.agent_id == actor for o in room.market.orders.values()))
            declarations.assert_called()
            self.assertEqual(declarations.call_count, 4 * 24)
            self.assertTrue(all(o.period == 12 and o.quantity_mwh == .001
                                for o in room.market.orders.values()))
