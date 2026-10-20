"""Economic consequences, evidence boundaries and company identity."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
import unittest

from arena.npc_utility import HedgeObservation, PriceLoadScenario, choose_hedge, score_hedge
from arena.npc_schedule import policy_identity, profile_for_room
from arena.npc_controller import assess_delivery_plan, run_enterprise_actor
from tests import test_npc_amendment_utility as amendment_fixture


class EnterpriseDecisionTests(unittest.TestCase):
    def observation(self):
        return HedgeObservation(
            "buy", "user", (0.,) * 4, (0.,) * 4,
            (PriceLoadScenario(.8, (25.,) * 4, (.08,) * 4),
             PriceLoadScenario(.2, (25.,) * 4, (.65,) * 4)),
            .20, 100., risk_aversion=1.,
            retail_rate_yuan_per_mwh=250.)

    def test_retail_risk_changes_hedge_without_changing_physics(self):
        obs = self.observation()
        fixed = choose_hedge(replace(obs, retail_mode="fixed_price"), None, actions_remaining=10)
        passed = choose_hedge(replace(obs, retail_mode="cost_plus"), None, actions_remaining=10)
        # Expected spot 194 < contract 200. A fixed-price seller insures its
        # margin tail, while a cost-plus agent minimizes expected customer cost.
        self.assertEqual(fixed.quantity_mwh, 100.)
        self.assertEqual(passed.quantity_mwh, 0.)
        self.assertAlmostEqual(passed.expected_cost_yuan, 19400.)

    def test_pass_through_still_chooses_cheaper_procurement(self):
        obs = replace(self.observation(), retail_mode="cost_plus", quote_price=.10)
        self.assertEqual(choose_hedge(obs, None, actions_remaining=1).quantity_mwh, 100.)

    def test_zero_meter_cost_is_not_passed_to_nonexistent_load(self):
        obs = replace(self.observation(), retail_mode="cost_plus",
                      contracts_mwh=(25.,) * 4, contract_values_yuan=(5000.,) * 4,
                      scenarios=(PriceLoadScenario(.8, (0.,)*4, (.08,)*4),
                                 PriceLoadScenario(.2, (0.,)*4, (.01,)*4)))
        scored = score_hedge(obs, 0., None)
        self.assertGreater(scored.objective_yuan, scored.expected_cost_yuan)

    def test_nonretail_unchanged_and_invalid_retail_rejected(self):
        obs = self.observation()
        generic = score_hedge(replace(obs, retail_rate_yuan_per_mwh=0.), 0., None)
        self.assertAlmostEqual(generic.objective_yuan, generic.tail_cost_yuan)
        with self.assertRaises(ValueError):
            score_hedge(replace(obs, retail_mode="made_up"), 0., None)

    def test_company_preferences_shared_but_identity_not_global(self):
        room = SimpleNamespace(seed=42,
            generation_portfolios={"p": SimpleNamespace(id="portfolio:p", unit_ids=("s", "w"))},
            participants={x: SimpleNamespace(kind="generator") for x in ("s", "w", "other")})
        self.assertEqual(profile_for_room(room, "s"), profile_for_room(room, "w"))
        self.assertEqual(policy_identity(room, "s"), "portfolio:p")
        self.assertEqual(policy_identity(room, "other"), "other")
        self.assertEqual(room._npc_company_ids, {"s": "portfolio:p", "w": "portfolio:p"})

    def test_empty_plan_has_explicit_reasons_and_no_orders(self):
        room, actor, day, profile, _ = amendment_fixture.AmendmentUtilityTests().fixture({})
        room.current_point = 40
        traces = []
        room.trace = lambda *args: traces.append(args)
        before = room.market.actions_used(actor)
        self.assertEqual(assess_delivery_plan(room, actor, day, profile, 10), [])
        self.assertEqual(traces[0][2], "enterprise_assessment")
        self.assertEqual(traces[0][5]["reason_counts"], {"no_uncovered_exposure": 24})
        self.assertFalse(traces[0][5]["execution_confirmed"])
        self.assertEqual(room.market.actions_used(actor), before)
        self.assertEqual(len(room.market.orders), 0)

    def test_working_orders_not_reported_as_spot_speculation(self):
        room, actor, day, profile, _ = amendment_fixture.AmendmentUtilityTests().fixture({0: .3})
        room.current_point = 40
        room.market.submit(actor, "buy", day, 0, .1, 10.)
        traces = []
        room.trace = lambda *args: traces.append(args)
        self.assertEqual(assess_delivery_plan(room, actor, day, profile, 10), [])
        self.assertEqual(traces[0][5]["reason_counts"],
                         {"covered_by_working_orders": 1, "no_uncovered_exposure": 23})

    def test_real_dispatch_exhaustion_has_skip_evidence_not_fake_assessment(self):
        room, actor, day, _, _ = amendment_fixture.AmendmentUtilityTests().fixture({0: .3}, max_actions=1)
        room.current_point = 40
        room.npc_states = {}
        room.market.submit(actor, "buy", day, 0, .1, 1.)
        traces = []
        room.trace = lambda *args: traces.append(args)
        self.assertEqual(run_enterprise_actor(room, actor, (day,)), 0)
        self.assertEqual(traces[0][2], "enterprise_plan_blocked")
        self.assertEqual(traces[0][5]["reason_code"], "quota_exhausted")
        self.assertEqual(traces[0][5]["assessed_periods"], 0)
        self.assertEqual(room.market.actions_used(actor), 1)

    def test_last_action_consumed_is_exhaustion_not_reserved_capacity(self):
        room, actor, day, _, _ = amendment_fixture.AmendmentUtilityTests().fixture({0: .3}, max_actions=1)
        room.current_point = 40
        room.npc_states = {}
        traces = []
        room.trace = lambda *args: traces.append(args)
        self.assertEqual(run_enterprise_actor(room, actor, (day, day + timedelta(days=1))), 1)
        blocked = [row for row in traces if row[2] == "enterprise_plan_blocked"]
        self.assertEqual(blocked[0][3]["actions_remaining"], 0)
        self.assertEqual(blocked[0][5]["reason_code"], "quota_exhausted")


if __name__ == "__main__":
    unittest.main()
