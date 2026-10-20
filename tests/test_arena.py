import dataclasses
from copy import deepcopy
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from arena.config import load_rules, load_rules_for_date
from arena.core import Market, MarketError
from arena.demo import run_demo
from arena.settlement import IllustrativeTwoSettlement
from arena.game import GameSession
from arena.runner import run_policy_match
from arena.agents import ThresholdAgent
from arena.monthly import simulate_month
import arena.server as arena_server


RULES = load_rules("config/qinghai-draft-v0.3.json")


class MarketTests(unittest.TestCase):
    def setUp(self):
        self.market = Market(RULES, date(2026, 9, 1))
        self.delivery = date(2026, 9, 3)

    def test_delivery_window_and_hourly_direction(self):
        with self.assertRaises(MarketError):
            self.market.submit("buyer", "buy", date(2026, 9, 2), 0, 0.2, 1)
        self.market.submit("buyer", "buy", self.delivery, 0, 0.2, 1)
        self.market.submit("buyer", "sell", self.delivery, 1, 0.2, 1)
        with self.assertRaises(MarketError):
            self.market.submit("buyer", "sell", self.delivery, 0, 0.2, 1)
        with self.assertRaises(MarketError):
            self.market.submit("buyer", "buy", date(2026, 10, 1), 0, 0.2, 1)
        self.assertEqual(self.market.actions_used("buyer"), 2)

    def test_direction_resets_on_next_trading_day_for_same_delivery_hour(self):
        delivery = date(2026, 9, 4)
        self.market.submit("buyer", "buy", delivery, 0, 0.2, 1)
        self.market.advance_to(date(2026, 9, 2))
        self.market.submit("buyer", "sell", delivery, 0, 0.2, 1)
        self.assertEqual(self.market.actions_used("buyer"), 2)

    def test_user_contract_position_is_tied_to_forecast_load(self):
        match = GameSession(RULES, date(2026, 9, 1), 42)
        delivery = date(2026, 9, 3)
        baseline = 5.8 * RULES.initial_user_contract_ratio
        self.assertAlmostEqual(match.snapshot()["positions_by_day"]["2026-09-03"][0], baseline)
        with self.assertRaisesRegex(MarketError, "owned contracts"):
            match.submit_human("sell", delivery, 0, 0.18, baseline + 0.01)
        with self.assertRaisesRegex(MarketError, "forecast load ceiling"):
            match.submit_human("buy", delivery, 0, 0.18, 4.1)
        match.submit_human("sell", delivery, 0, 0.18, 1)

    def test_invalid_custom_rules_are_rejected(self):
        rules = dataclasses.asdict(RULES)
        rules["max_order_quantity_mwh"] = float("nan")
        with self.assertRaisesRegex(ValueError, "finite"):
            type(RULES).from_dict(rules)

    def test_price_time_priority_partial_fill_and_midpoint(self):
        expensive = self.market.submit("s1", "sell", self.delivery, 0, 0.17, 4)
        cheap_first = self.market.submit("s2", "sell", self.delivery, 0, 0.15, 2)
        cheap_second = self.market.submit("s3", "sell", self.delivery, 0, 0.15, 3)
        buyer = self.market.submit("b", "buy", self.delivery, 0, 0.19, 6)
        self.assertEqual([t.seller_id for t in self.market.trades], ["s2", "s3", "s1"])
        self.assertEqual([t.quantity_mwh for t in self.market.trades], [2, 3, 1])
        self.assertEqual([t.price for t in self.market.trades], [0.17, 0.17, 0.18])
        self.assertEqual(expensive.remaining_mwh, 3)
        self.assertEqual(cheap_first.status, "filled")
        self.assertEqual(cheap_second.status, "filled")
        self.assertEqual(buyer.status, "filled")

    def test_action_limit_counts_cancel_and_does_not_count_rejected_action(self):
        rules = dataclasses.replace(RULES, max_monthly_actions=2)
        market = Market(rules, date(2026, 9, 1))
        order = market.submit("b", "buy", self.delivery, 0, 0.2, 1)
        market.cancel("b", order.id)
        with self.assertRaises(MarketError):
            market.submit("b", "buy", self.delivery, 1, 0.2, 1)
        self.assertEqual(market.actions_used("b"), 2)
        self.assertEqual(order.status, "cancelled")

    def test_action_charges_can_be_disabled_by_rules(self):
        rules = dataclasses.replace(RULES, max_monthly_actions=0,
                                    count_submit=False, count_cancel=False)
        market = Market(rules, date(2026, 9, 1))
        order = market.submit("b", "buy", self.delivery, 0, 0.2, 1)
        market.cancel("b", order.id)
        self.assertEqual(market.actions_used("b"), 0)

    def test_rule_swap_changes_mechanism_without_editing_engine(self):
        rules = dataclasses.replace(RULES, direction_lock="none", execution_price="resting")
        market = Market(rules, date(2026, 9, 1))
        market.submit("s", "sell", self.delivery, 0, 0.15, 1)
        market.submit("b", "buy", self.delivery, 0, 0.2, 1)
        market.submit("b", "sell", self.delivery, 0, 0.2, 1)
        self.assertEqual(market.trades[0].price, 0.15)

    def test_expiry_and_event_replay(self):
        self.market.submit("s", "sell", self.delivery, 0, 0.14, 2)
        self.market.submit("b", "buy", self.delivery, 0, 0.18, 1)
        self.market.advance_to(date(2026, 9, 2))
        replayed = Market.replay(RULES, date(2026, 9, 1), self.market.events)
        self.assertEqual(replayed.events, self.market.events)
        self.assertEqual(replayed.orders[1].status, "expired")
        corrupt = [dict(event) for event in self.market.events]
        next(event for event in corrupt if event["type"] == "trade")["price"] = 0.99
        with self.assertRaises(MarketError):
            Market.replay(RULES, date(2026, 9, 1), corrupt)

    def test_persistent_order_expires_before_delivery(self):
        rules = dataclasses.replace(RULES, order_lifetime="until_cancelled")
        market = Market(rules, date(2026, 9, 1))
        order = market.submit("b", "buy", date(2026, 9, 3), 0, 0.18, 1)
        market.advance_to(date(2026, 9, 2))
        self.assertEqual(order.status, "open")
        market.advance_to(date(2026, 9, 3))
        self.assertEqual(order.status, "expired")

    def test_weekend_and_configurable_volume_limits(self):
        market = Market(RULES, date(2026, 9, 26))  # Saturday
        with self.assertRaisesRegex(MarketError, "closed"):
            market.submit("b", "buy", date(2026, 9, 28), 0, 0.2, 1)
        market.advance_to(date(2026, 9, 28))
        rules = dataclasses.replace(RULES, max_order_quantity_mwh=1,
                                    max_hourly_gross_mwh=2)
        limited = Market(rules, date(2026, 9, 28))
        delivery = date(2026, 9, 30)
        with self.assertRaisesRegex(MarketError, "order quantity"):
            limited.submit("b", "buy", delivery, 0, 0.2, 1.1)
        limited.submit("b", "buy", delivery, 0, 0.2, 1)
        limited.submit("b", "buy", delivery, 0, 0.2, 1)
        with self.assertRaisesRegex(MarketError, "hourly gross"):
            limited.submit("b", "buy", delivery, 0, 0.2, 0.1)
        self.assertEqual(limited.actions_used("b"), 2)

    def test_match_persists_by_command_replay_and_settles(self):
        match = GameSession(RULES, date(2026, 9, 28), 17)
        delivery = date(2026, 9, 30)
        match.submit_human("buy", delivery, 12, 0.20, 1)
        match.ai_round()
        match.advance()
        match.advance()
        match.advance()
        self.assertTrue(match.finished)
        self.assertIn(delivery.isoformat(), match.public_spot)
        self.assertEqual(len(match.public_spot[delivery.isoformat()]), 96)
        with TemporaryDirectory() as folder:
            old_data = arena_server.DATA
            try:
                arena_server.DATA = Path(folder)
                arena_server.save_match("testmatch123", match)
                restored = arena_server.load_match("testmatch123")
            finally:
                arena_server.DATA = old_data
        self.assertEqual(restored.snapshot(), match.snapshot())
        self.assertEqual(restored.market.events, match.market.events)

    def test_spot_disclosure_is_incremental(self):
        match = GameSession(RULES, date(2026, 9, 28), 4)
        self.assertEqual(match.public_spot, {})
        match.advance_tick()
        self.assertEqual(len(match.public_spot["2026-09-28"]), 1)
        self.assertEqual(match.settlements, [])
        match.advance()
        self.assertEqual(match.trading_day, date(2026, 9, 29))
        self.assertEqual(len(match.public_spot["2026-09-28"]), 96)
        self.assertNotIn("2026-09-29", match.public_spot)
        self.assertEqual(len(match.settlements), 1)

    def test_offline_policy_uses_same_match(self):
        policy = ThresholdAgent("buy", margin=0)
        first = run_policy_match(policy, RULES, date(2026, 9, 28), 7)
        second = run_policy_match(policy, RULES, date(2026, 9, 28), 7)
        self.assertEqual(first, second)
        self.assertEqual(first["settled_days"], 3)
        dry = run_policy_match(policy, RULES, date(2026, 9, 28), 7,
                               scenario_controls={"hydro_inflow": 0.5})
        self.assertNotEqual(first["score"], dry["score"])

    def test_illustrative_settlement_reconciles_one_contract(self):
        self.market.submit("s", "sell", self.delivery, 0, 0.14, 4)
        self.market.submit("b", "buy", self.delivery, 0, 0.18, 4)
        prices = [0.20] * 96
        consumption = [1.0] * 96
        result = IllustrativeTwoSettlement().settle(
            self.market, "b", self.delivery, prices, consumption,
        )
        self.assertEqual(result.spot_energy_yuan, 19200)
        self.assertEqual(result.contract_adjustment_yuan, -160)
        self.assertEqual(result.total_yuan, 19040)

    def test_demo_produces_reproducible_event_log(self):
        first = run_demo("config/qinghai-draft-v0.3.json")
        second = run_demo("config/qinghai-draft-v0.3.json")
        self.assertEqual(first, second)
        self.assertGreater(first["trades"], 0)
        self.assertEqual(first["rule_version"], RULES.version)

    def test_monthly_scenario_rebalances_imports_and_keeps_recovery_separate(self):
        base = simulate_month("2026-09")
        dry = simulate_month("2026-09", {"hydro_inflow": 0.5})
        self.assertGreater(dry["balance"]["imports_gwh"], base["balance"]["imports_gwh"])
        self.assertEqual(base["user"]["over_contract_exposure_gwh"], 0)
        over = simulate_month("2026-09", {"user_load_error": -0.25,
                                           "meter_delta_gwh": 1})
        self.assertGreater(over["user"]["over_contract_exposure_gwh"], 0)
        self.assertGreater(over["meter_reconciliation"]["illustrative_adjustment_million_yuan"], 0)

    def test_october_parameter_change_is_date_versioned(self):
        september = load_rules_for_date(date(2026, 9, 30))
        october = load_rules_for_date(date(2026, 10, 1))
        self.assertEqual(september.recovery_threshold, 0.05)
        self.assertEqual(october.recovery_threshold, 0.20)
        self.assertEqual(october.recovery_price_coefficient, 0.8)
        self.assertEqual(simulate_month("2026-10")["controls"]["user_recovery_band"], 0.20)

    def test_october_thermal_startup_schedule_is_exact(self):
        result = simulate_month("2026-10", {"thermal_startup_events": [
            {"capacity_mw": 300, "state": "cold", "count": 2},
            {"capacity_mw": "660及以上", "state": "hot", "count": 1},
        ]})
        self.assertAlmostEqual(result["thermal_startup_reference_cost_million_yuan"], 2.523)
        with self.assertRaisesRegex(ValueError, "unsupported thermal capacity"):
            simulate_month("2026-10", {"thermal_startup_events": [
                {"capacity_mw": 500, "state": "cold", "count": 1},
            ]})

    def test_live_match_uses_environment_controls_and_legacy_roster(self):
        start = date(2026, 9, 1)
        normal = GameSession(RULES, start, 42)
        dry = GameSession(RULES, start, 42, scenario_controls={"hydro_inflow": 0.5})
        self.assertEqual(dry.scenario.prices(start), [])
        self.assertLess(dry.physical.forecast_hourly(dry._training_room.participants["hydro"],start,12),
                        normal.physical.forecast_hourly(normal._training_room.participants["hydro"],start,12))
        normal.advance();dry.advance()
        self.assertLess(dry.physical.generator_state["hydro"]["reservoir_m3"],
                        normal.physical.generator_state["hydro"]["reservoir_m3"])
        self.assertEqual(len(dry.scenario.prices(start)),96)
        self.assertFalse(any(order.agent_id == "external" for order in normal.market.orders.values()))
        old = GameSession(RULES, start, 42, legacy_external_bot=True)
        self.assertTrue(any(order.agent_id == "external" for order in old.market.orders.values()))
        with TemporaryDirectory() as folder:
            old_data = arena_server.DATA
            try:
                arena_server.DATA = Path(folder)
                arena_server.save_match("legacy123456", old)
                restored = arena_server.load_match("legacy123456")
            finally:
                arena_server.DATA = old_data
        self.assertEqual(restored.snapshot(), old.snapshot())

    def test_factory_schedule_changes_delivery_load_without_rewriting_old_contract(self):
        rules = load_rules_for_date(date(2026, 10, 1))
        match = GameSession(rules, date(2026, 10, 1), 13,
                            production_profile="cement", telemetry_mode="iot",
                            network_enabled=True)
        delivery = date(2026, 10, 3)
        before = match.snapshot()
        old_contract = before["base_contract_by_day"][delivery.isoformat()][20]
        old_load = before["forecast_hourly_load_by_day"][delivery.isoformat()][20]
        match.set_production_plan(delivery, "avoid_peak")
        after = match.snapshot()
        self.assertLess(after["forecast_hourly_load_by_day"][delivery.isoformat()][20], old_load)
        self.assertEqual(after["base_contract_by_day"][delivery.isoformat()][20], old_contract)
        self.assertEqual(after["base_contract_by_day"][delivery.isoformat()],
                         before["base_contract_by_day"][delivery.isoformat()])
        self.assertEqual(before["production_by_day"][delivery.isoformat()]["forecast_energy_mwh"],
                         after["production_by_day"][delivery.isoformat()]["forecast_energy_mwh"])

    def test_iot_curtailment_and_grid_capacity_change_realized_market(self):
        rules = load_rules_for_date(date(2026, 10, 1))
        day = date(2026, 10, 1)
        limited = GameSession(rules, day, 7, production_profile="cement",
                              telemetry_mode="iot", network_enabled=True,
                              scenario_controls={"east_central_capacity_mw": 0.5})
        open_grid = GameSession(rules, day, 7, production_profile="cement",
                                telemetry_mode="iot", network_enabled=True,
                                scenario_controls={"east_central_capacity_mw": 20})
        self.assertEqual(limited.scenario.prices(day),[])
        comparison=deepcopy(limited)
        limited.advance();open_grid.advance()
        # DC redispatch can move shedding between nodes. A tighter line does
        # not imply monotone shedding or factory consumption at one node.
        self.assertTrue(any(abs(r["flows_mw"]["central-east"]) > .5 + 1e-8
                            for r in open_grid.physical.rows))
        self.assertNotEqual([r["unserved_mw"] for r in limited.physical.rows],
                            [r["unserved_mw"] for r in open_grid.physical.rows])
        self.assertNotEqual(limited.scenario.actual_consumption("industrial_user",day),
                            open_grid.scenario.actual_consumption("industrial_user",day))
        for match in (limited, open_grid):
            for row in match.physical.rows:
                self.assertLess(row["max_residual_mw"], 1e-7)
                self.assertAlmostEqual(sum(row["meters_mwh"].values()), 0., places=7)
                for line in row["lines"]:
                    self.assertLessEqual(abs(row["flows_mw"][line["id"]]),
                                         line["capacity_mw"] + 1e-8)
                for node, demand in row["requested_mw"].items():
                    self.assertGreaterEqual(row["unserved_mw"][node], -1e-8)
                    self.assertLessEqual(row["unserved_mw"][node], demand + 1e-8)
        limited=comparison
        with self.assertRaisesRegex(ValueError, "process capability"):
            limited.curtail_production(4, 1.0)
        for _ in range(14 * 4):
            limited.advance_tick()
        prior_load = limited.scenario.actual_consumption("industrial_user", day)
        limited.curtail_production(4, 0.5)
        self.assertEqual(limited.scenario.actual_consumption("industrial_user",day),prior_load)
        comparison=deepcopy(limited)
        # Remove only the just-requested future control from the comparison.
        comparison.production.curtailments.pop()
        for _ in range(4):limited.advance_tick();comparison.advance_tick()
        later_load=limited.scenario.actual_consumption("industrial_user",day)
        self.assertLess(sum(later_load[56:60]),sum(comparison.scenario.actual_consumption("industrial_user",day)[56:60]))
        self.assertEqual(limited.snapshot()["production_telemetry"]["visible_points"],60)
        with TemporaryDirectory() as folder:
            old_data = arena_server.DATA
            try:
                arena_server.DATA = Path(folder)
                arena_server.save_match("factory12345", limited)
                restored = arena_server.load_match("factory12345")
            finally:
                arena_server.DATA = old_data
        self.assertEqual(restored.snapshot(), limited.snapshot())
        limited.advance()
        self.assertGreater(limited.snapshot()["score"]["lost_output_value_yuan"], 0)
        self.assertGreater(limited.snapshot()["score"]["energy_plus_output_loss_yuan"],
                           limited.snapshot()["score"]["arena_cost_yuan"])

    def test_statement_reconciles_and_supports_review_status(self):
        rules = load_rules_for_date(date(2026, 10, 1))
        match = GameSession(rules, date(2026, 10, 29), 31,
                            production_profile="special_steel", network_enabled=True)
        self.assertEqual(match.snapshot()["statement"]["status"], "unavailable")
        while not match.finished:
            match.advance()
        statement = match.snapshot()["statement"]
        self.assertEqual(statement["status"], "draft")
        self.assertTrue(statement["reconciles"])
        self.assertFalse(statement["official_bill"])
        match.query_statement("meter", "核对10月30日表计")
        self.assertEqual(match.snapshot()["statement"]["status"], "queried")
        with self.assertRaisesRegex(ValueError, "not ready"):
            match.confirm_statement()

    def test_onsite_generation_reduces_grid_purchase_and_reconciles_meter(self):
        day = date(2026, 10, 29)
        rules = load_rules_for_date(day)
        onsite = GameSession(rules, day, 19, production_profile="cement",
                             network_enabled=True,
                             scenario_controls={"onsite_pv_capacity_mw": 1.2,
                                                "waste_heat_capacity_mw": 0.7})
        no_onsite = GameSession(rules, day, 19, production_profile="cement",
                                network_enabled=True,
                                scenario_controls={"onsite_pv_capacity_mw": 0,
                                                   "waste_heat_capacity_mw": 0})
        assert onsite.production is not None
        self.assertEqual(onsite.scenario.actual_consumption("industrial_user",day),[])
        onsite.advance();no_onsite.advance()
        self.assertLess(sum(onsite.production.actual_points(day)),sum(no_onsite.production.actual_points(day)))
        # Local generation may permit more actual output during a shortage;
        # compare grid energy per delivered production unit as well as the request.
        grid=sum(onsite.scenario.actual_consumption("industrial_user",day))
        gross=sum(row["produced_units"]["you"] for row in onsite.physical.day_rows(day))
        no_grid=sum(no_onsite.scenario.actual_consumption("industrial_user",day))
        no_gross=sum(row["produced_units"]["you"] for row in no_onsite.physical.day_rows(day))
        self.assertLess(grid/gross,no_grid/no_gross)
        self.assertEqual(onsite.snapshot()["production"]["onsite_pv_capacity_mw"], 1.2)
        onsite.advance()
        balance = onsite.snapshot()["statement"]["factory_energy_balance"]
        self.assertAlmostEqual(balance["gross_mwh"],
                               balance["onsite_pv_mwh"] + balance["waste_heat_mwh"] +
                               balance["grid_purchase_mwh"], places=2)
        self.assertAlmostEqual(balance["grid_purchase_mwh"],
                               onsite.snapshot()["statement"]["actual_load_mwh"], places=2)

    def test_line_shortage_creates_production_backlog_and_catchup_load(self):
        start = date(2026, 10, 1)
        rules = load_rules_for_date(start)
        match = GameSession(rules, start, 23, production_profile="cement",
                            network_enabled=True, scenario_controls={
                                "east_central_capacity_mw": 0.5})
        match.advance()
        before = match.snapshot()
        self.assertGreater(before["production_backlog_mwh"], 0)
        self.assertGreater(before["onsite_daily_rows"][0]["unserved_grid_mwh"], 0)
        delivery = date(2026, 10, 4)
        base_contract = before["base_contract_by_day"][delivery.isoformat()]
        ordinary_load = sum(before["forecast_hourly_load_by_day"][delivery.isoformat()])
        match.set_production_plan(delivery, "catch_up")
        planned = match.snapshot()
        self.assertGreater(sum(planned["forecast_hourly_load_by_day"][delivery.isoformat()]),
                           ordinary_load)
        self.assertEqual(planned["base_contract_by_day"][delivery.isoformat()], base_contract)
        with TemporaryDirectory() as folder:
            old_data = arena_server.DATA
            try:
                arena_server.DATA = Path(folder)
                arena_server.save_match("catchup12345", match)
                restored = arena_server.load_match("catchup12345")
            finally:
                arena_server.DATA = old_data
        self.assertEqual(restored.snapshot(), planned)
        while match.trading_day <= delivery and not match.finished:
            match.advance()
        self.assertGreater(match.snapshot()["onsite_daily_rows"][-1]["recovered_work_mwh"], 0)

    def test_statement_exposes_96_reconcilable_meter_and_contract_points(self):
        day = date(2026, 10, 29)
        match = GameSession(load_rules_for_date(day), day, 41,
                            production_profile="polysilicon", network_enabled=True)
        match.advance()
        sheet = match.snapshot()["statement"]
        rows = sheet["daily_rows"][0]["point_rows"]
        self.assertEqual(len(rows), 96)
        self.assertTrue(sheet["reconciliation_checks"]["point_to_day"])
        self.assertTrue(sheet["reconciliation_checks"]["factory_energy_balance"])
        self.assertAlmostEqual(sum(row["meter_mwh"] for row in rows),
                               sheet["daily_rows"][0]["actual_load_mwh"], places=2)

    def test_iot_price_response_uses_prior_published_point_and_replays(self):
        day = date(2026, 10, 29)
        rules = load_rules_for_date(day)
        match = GameSession(rules, day, 17, production_profile="cement",
                            telemetry_mode="iot", network_enabled=True)
        match.set_price_response(rules.spot_price_min, 0.5)
        for _ in range(61):
            match.advance_tick()
        self.assertGreater(match.snapshot()["automatic_curtailments"], 0)
        self.assertGreater(match.snapshot()["production_telemetry"]["visible_points"], 0)
        with TemporaryDirectory() as folder:
            old_data = arena_server.DATA
            try:
                arena_server.DATA = Path(folder)
                arena_server.save_match("response1234", match)
                restored = arena_server.load_match("response1234")
            finally:
                arena_server.DATA = old_data
        self.assertEqual(restored.snapshot(), match.snapshot())
        manual = GameSession(rules, day, 17, production_profile="cement",
                             telemetry_mode="delayed", network_enabled=True)
        with self.assertRaisesRegex(ValueError, "IoT factory"):
            manual.set_price_response(rules.spot_price_min, 0.5)


if __name__ == "__main__":
    unittest.main()
