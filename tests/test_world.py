import copy
from dataclasses import replace
import math
from random import Random
import unittest
from unittest.mock import patch

try:
    import scipy
except ImportError:
    scipy = None

from worldpilot.world import DEFAULT_LINES, NODES, World, WorldState, dispatch, settle_interval
from worldpilot.world_training import WorldTrainingSession, demo


@unittest.skipUnless(scipy, "optional world tests require requirements-world.txt")
class WorldTests(unittest.TestCase):
    def test_dc_kirchhoff_and_capacity_randomized(self):
        rng = Random(174)
        costs = dict(solar=0, wind=10, hydro=90, thermal=310, external=450)
        for _ in range(100):
            caps = {k: rng.uniform(0, 100) for k in costs}
            demand = {n: rng.uniform(0, 150) for n in NODES}
            result = dispatch(caps, demand, costs)
            self.assertAlmostEqual(sum(result["generation_mw"].values()) + sum(result["unserved_mw"].values()), sum(demand.values()), places=6)
            for line in DEFAULT_LINES:
                f = result["flows_mw"][line.id]
                self.assertLessEqual(abs(f), line.capacity_mw + 1e-7)
                self.assertAlmostEqual(f, (result["angles_rad"][line.source] - result["angles_rad"][line.target]) * 100 / line.reactance_pu, places=6)

    def test_zero_supply_and_disconnected_grid(self):
        result = dispatch(dict.fromkeys(("solar", "wind", "hydro", "thermal", "external"), 0),
                          dict(west=10, central=20, east=30), dict(solar=0, wind=10, hydro=90, thermal=310, external=450),
                          tuple(replace(l, capacity_mw=0) for l in DEFAULT_LINES))
        self.assertEqual(result["unserved_mw"], dict(west=10, central=20, east=30))

    def test_invalid_inputs_fail(self):
        for value in (True, float("nan"), float("inf"), -1, 85):
            w = World()
            with self.assertRaises(ValueError): w.advance(factory_mw=value)
            self.assertEqual(w.state.step, 0)

    def test_solver_failure_is_atomic(self):
        w = World()
        before = w.observe()
        with patch("worldpilot.world.dispatch", side_effect=RuntimeError("failed")):
            with self.assertRaises(RuntimeError): w.advance()
        self.assertEqual(w.observe(), before)
        self.assertEqual(w.rows, [])

    def test_storage_water_energy_and_task_conservation(self):
        w = World()
        for step in range(100):
            r = w.advance(factory_mw=70, battery_mw=10 if step < 50 else -10)
            b, a = r["before"], r["after"]
            self.assertAlmostEqual(a["reservoir_m3"], b["reservoir_m3"] + r["inflow_m3"] - r["spill_m3"] - r["release_m3"], places=6)
            self.assertAlmostEqual(a["battery_mwh"], b["battery_mwh"] + .9 * r["battery_charge_mwh"] - r["battery_discharge_mwh"] / .9, places=7)
            self.assertGreaterEqual(a["battery_mwh"], -1e-8)
            self.assertLessEqual(a["battery_mwh"], 40 + 1e-8)
            self.assertAlmostEqual(a["produced"] + a["production_remaining"], 1680)
            self.assertAlmostEqual(sum(r["meters_mwh"].values()), 0, places=6)
            self.assertFalse(r["battery_charge_mwh"] > 0 and r["battery_discharge_mwh"] > 0)
        self.assertEqual(w.state.step, 100)  # no midnight reset

    def test_forecast_reads_no_future_and_is_immutable(self):
        a, b = World(), World()
        forecast = a.forecast()
        forecast["points"][0]["solar_mw"] = 99999
        self.assertEqual(a.forecast(), b.forecast())
        for _ in range(10): a.observe(); a.forecast()
        self.assertEqual(a.advance(), b.advance())
        vintage = a.forecast()
        a.advance(solar_multiplier=.1)
        b.advance(solar_multiplier=1.5)
        self.assertEqual(vintage["issued_step"], 1)
        self.assertEqual(vintage, a._forecast_vintages[(1, 96)])

    def test_future_seeds_not_in_participant_observation(self):
        s = WorldTrainingSession()
        observation = s.observe("thermal")
        self.assertNotIn("private_factory", observation["public_world"])
        self.assertNotIn("seed", observation)
        self.assertNotIn("rows", observation)
        self.assertEqual(s.world.state.step, 0)

    def test_market_fills_feed_paired_cash_ledger(self):
        s = WorldTrainingSession()
        s.order("thermal", "sell", 0, .284, 50)
        s.order("factory", "buy", 0, .284, 50)
        self.assertEqual(len(s.market.trades), 1)
        r = s.advance()
        ledger = s.ledger[0]
        self.assertEqual(ledger["accounts"]["factory"]["contract_mwh"], 12.5)
        self.assertEqual(ledger["accounts"]["thermal"]["contract_mwh"], -12.5)
        self.assertAlmostEqual(sum(a["cash_yuan"] for a in ledger["accounts"].values()) + ledger["clearing_pool_cash_yuan"], 0)
        self.assertAlmostEqual(sum(a["contract_cash_yuan"] for a in ledger["accounts"].values()), 0)
        with self.assertRaises(ValueError): settle_interval(r, s.market.trades * 2, s.delivery_day)
        with self.assertRaises(ValueError): s.order("factory", "buy", 0, .2, 1)

    def test_no_contract_is_valid(self):
        s = WorldTrainingSession()
        s.advance()
        for values in s.ledger[0]["accounts"].values():
            self.assertEqual(values["contract_mwh"], 0)

    def test_returned_results_do_not_mutate_history(self):
        s = WorldTrainingSession()
        row = s.advance()
        original = s.export()
        row["prices_yuan_per_mwh"]["east"] = 9999
        self.assertEqual(s.export(), original)

    def test_settlement_failure_does_not_commit_physics(self):
        s = WorldTrainingSession()
        before = s.export()
        with patch("worldpilot.world_training.settle_interval", side_effect=ValueError("bad ledger")):
            with self.assertRaises(ValueError): s.advance()
        self.assertEqual(s.export(), before)

    def test_invalid_restored_state_rejected(self):
        for state in (WorldState(step=-1), WorldState(battery_mwh=41),
                      WorldState(cloud=float("nan")), WorldState(production_remaining=-1)):
            with self.assertRaises(ValueError): World(state=state)

    def test_drain_roundoff_does_not_block_next_interval(self):
        s = WorldTrainingSession()
        s.world = World(state=WorldState(battery_mwh=1.1881479381968787))
        s.advance(battery_mw=-10)
        self.assertEqual(s.world.state.battery_mwh, 0.)
        s.advance()
        self.assertEqual(s.world.state.step, 2)

    def test_meter_mutation_cannot_hide_in_clearing_pool(self):
        s = WorldTrainingSession()
        row = s.advance()
        row["meters_mwh"]["factory"] += 1
        with self.assertRaises(ValueError): settle_interval(row, [], s.delivery_day)

    def test_physical_controls_change_dispatch_not_just_a_price_adder(self):
        state = WorldState(step=48)
        normal = World(state=state).advance()
        cloudy = World(state=state).advance(solar_multiplier=.1)
        reduced_load = World(state=state).advance(factory_mw=30)
        outage = World(state=state).advance(thermal_available=False)
        self.assertLess(cloudy["generation_mw"]["solar"], normal["generation_mw"]["solar"])
        self.assertGreater(cloudy["generation_mw"]["thermal"], normal["generation_mw"]["thermal"])
        self.assertLess(reduced_load["generation_mw"]["thermal"], normal["generation_mw"]["thermal"])
        self.assertGreater(outage["generation_mw"]["external"], normal["generation_mw"]["external"])
        self.assertGreater(outage["prices_yuan_per_mwh"]["east"], normal["prices_yuan_per_mwh"]["east"])

    def test_deterministic_replay_and_tamper_detection(self):
        s = WorldTrainingSession()
        s.order("thermal", "sell", 0, .284, 50)
        s.order("factory", "buy", 0, .284, 50)
        for _ in range(8): s.advance()
        record = s.export()
        self.assertEqual(WorldTrainingSession.replay(record).export(), record)
        broken = copy.deepcopy(record)
        broken["rows"][0]["meters_mwh"]["factory"] += 1
        with self.assertRaises(ValueError): WorldTrainingSession.replay(broken)

    def test_completed_day_and_no_free_shutdown_profit(self):
        productive, stopped = demo(), WorldTrainingSession()
        for _ in range(96): stopped.advance(factory_mw=0)
        self.assertTrue(productive.report()["completed"])
        self.assertGreater(productive.report()["factory_result_yuan"], stopped.report()["factory_result_yuan"])
        self.assertAlmostEqual(productive.report()["cash_balance_yuan"], 0, places=6)
        with self.assertRaises(ValueError): productive.advance()


if __name__ == "__main__": unittest.main()
