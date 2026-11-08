"""Fresh reconstruction tests for bounded baseline attention, not recovered history."""

from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arena.agents import AdaptiveAgent, OrderIntent
from arena.config import load_rules_for_date
from arena.management import Management
from arena.room import TrainingRoom, _rng, token_hash
from arena.roster import make_roster
from arena.server import load_room, save_room


PROTOCOL = "staggered-baseline-v1"
WINDOWS = ((41, 46), (47, 53), (54, 59))


def make_room(*, marked=True, day=date(2026, 10, 28), seed=73,
              horizon_days=2, physical_options=None, clock_options=None,
              max_actions=None):
    original = {row.id: row for row in make_roster()}
    seats = [original["gen_" + kind + "_001"]
             for kind in ("solar", "wind", "hydro", "thermal")]
    direct = replace(original["load_cement_002"], kind="industrial", side="buy",
                     retailer_id=None, claimable=True)
    customer = replace(original["load_food_processing_010"], kind="retail_customer",
                       side="none", retailer_id="vpp_001", claimable=False)
    seats += [direct, customer,
              replace(original["vpp_001"], client_ids=(customer.id,))]
    options = {"npc_enabled": True}
    if marked:
        options["npc_attention_protocol"] = PROTOCOL
    options.update(physical_options or {})
    rules = load_rules_for_date(day)
    if max_actions is not None:
        rules = replace(rules, max_monthly_actions=max_actions)
    return TrainingRoom(rules, day, seed, token_hash("host"), token_hash("invite"),
                        roster_saved=[asdict(row) for row in seats],
                        roster_settings={"generation_scale": 1,
                                         "industry_base_load_factor": .07},
                        physical_options=options, horizon_days=horizon_days,
                        clock_options=clock_options)


def through(room, point):
    while room.current_point < point:
        room.advance_tick()


def economic_state(room):
    return {
        "events": list(room.market.events),
        "orders": [asdict(order) for order in room.market.orders.values()],
        "trades": [asdict(trade) for trade in room.market.trades],
        "physical_rows": list(room.physical.rows),
        "public_spot": deepcopy(room.public_spot),
        "settlements": {key: list(rows) for key, rows in room.settlements.items()},
        "ai_ordered": set(room.ai_ordered),
        "rounds": room.ai_rounds_today,
        "last_ai_point": room.last_ai_point,
        "cursor": room.clock_cursor(),
    }


class StaggeredBaselineScheduleTests(unittest.TestCase):
    def test_sha_schedule_is_stable_bounded_and_one_point_per_round(self):
        from arena.baseline_attention import attention_point
        room = make_room()
        assignments = Counter()
        for actor in sorted(room._active_ai()):
            for logical_round, (first, last) in enumerate(WINDOWS, 1):
                point = attention_point(room.seed, room.trading_day, actor, logical_round)
                key = f"{PROTOCOL}:{room.seed}:{room.trading_day.isoformat()}:{actor}:{logical_round}"
                expected = first + int.from_bytes(sha256(key.encode()).digest()[:8], "big") % (last-first+1)
                self.assertEqual(point, expected)
                self.assertLessEqual(first, point)
                self.assertLessEqual(point, last)
                assignments[point] += 1
                self.assertEqual(point, attention_point(room.seed, room.trading_day,
                                                       actor, logical_round))
        self.assertGreater(len(assignments), 3)
        for bad in (0, 4, True, "1"):
            with self.subTest(round=bad), self.assertRaises(ValueError):
                attention_point(room.seed, room.trading_day, "gen_thermal_001", bad)

    def test_protocol_values_and_incompatible_modes_are_rejected(self):
        invalid = (
            {"npc_attention_protocol": "unknown"},
            {"npc_attention_protocol": True},
            {"npc_attention_protocol": []},
            {"npc_execution_protocol": "unknown"},
            {"npc_execution_protocol": True},
            {"npc_execution_protocol": "visible-book-v1"},
            {"npc_attention_protocol": PROTOCOL,
             "npc_policy": "enterprise-reconstruction-v1"},
        )
        for options in invalid:
            with self.subTest(options=options), self.assertRaises(ValueError):
                make_room(marked=False, physical_options=options)
        enterprise = make_room(marked=False, physical_options={
            "npc_policy": "enterprise-reconstruction-v1",
            "npc_execution_protocol": "visible-book-v1"})
        self.assertFalse(enterprise.uses_staggered_baseline)
        self.assertTrue(make_room().uses_staggered_baseline)
        self.assertFalse(make_room(marked=False).uses_staggered_baseline)

    def test_each_actor_keeps_three_rounds_eight_hours_and_original_maturity_rotation(self):
        from arena.baseline_attention import attention_point
        room = make_room()
        active = room._active_ai()
        room.start()
        self.assertEqual(room.ai_rounds_today, 0)
        self.assertEqual(room.ai_ordered, set())
        self.assertEqual(len(room.market.orders), 0)
        seen = []
        for point in range(41, 61):
            before = set(room.ai_ordered)
            room.advance_tick()
            for actor, day, hour, logical_round in room.ai_ordered-before:
                seen.append((actor, day, hour, logical_round))
                self.assertEqual(point, attention_point(room.seed, room.trading_day,
                                                       actor, logical_round))
        self.assertEqual(len(seen), len(active)*3*8)
        self.assertEqual(Counter((actor, rnd) for actor, _, _, rnd in seen),
                         Counter({(actor, rnd): 8 for actor in active for rnd in (1, 2, 3)}))
        first = room.earliest_delivery
        maturities = [first+timedelta(days=i) for i in range((room.month_end-first).days+1)]
        self.assertGreater(len(maturities), 1)
        for actor, day, hour, logical_round in seen:
            self.assertEqual((hour+_rng(actor, room.trading_day, "hours").randrange(3)) % 3, 0)
            offset = _rng(room.seed, actor, hour, "maturity").randrange(len(maturities))
            self.assertEqual(day, maturities[(offset+logical_round-1) % len(maturities)])
        self.assertEqual(room.ai_rounds_today, 3)
        before = economic_state(room)
        through(room, 64)
        self.assertEqual(before["events"], list(room.market.events))
        self.assertEqual(before["ai_ordered"], room.ai_ordered)
        self.assertEqual(room.ai_rounds_today, 3)

    def test_legacy_unmarked_dispatch_stays_at_41_48_56(self):
        room = make_room(marked=False)
        calls = []
        original = room._legacy_ai_orders
        def capture(logical_round, *args, **kwargs):
            calls.append((room.current_point, logical_round))
            return original(logical_round, *args, **kwargs)
        with patch.object(room, "_legacy_ai_orders", side_effect=capture):
            room.start()
            through(room, 64)
        self.assertEqual(calls, [(41, 1), (48, 2), (56, 3)])
        self.assertNotIn("npc_attention_protocol", room.physical_options)

    def test_repeated_dispatch_and_manual_round_cannot_add_opportunities(self):
        room = make_room()
        room.start()
        for point in range(40, 61):
            before = economic_state(room)
            commands = deepcopy(room.commands)
            with self.assertRaisesRegex(ValueError, "shared training clock"):
                room.ai_round()
            self.assertEqual(before, economic_state(room))
            self.assertEqual(commands, room.commands)
            self.assertEqual(room._dispatch_baseline_attention(), 0)
            self.assertEqual(before, economic_state(room))
            if point < 60:
                room.advance_tick()

    def test_subset_only_narrows_active_pool_and_does_not_change_policy(self):
        actor = "gen_thermal_001"
        narrowed = make_room(marked=False)
        reference = make_room(marked=False)
        for room in (narrowed, reference):
            room.assign_seat("load_cement_002", "Synthetic human", token_hash("member"))
            room.start()
        with patch.object(narrowed, "_active_ai", return_value={actor}), \
                patch.object(reference, "_active_ai", return_value={actor}):
            narrowed._legacy_ai_orders(1, actor_ids={actor, "gen_solar_001", "load_cement_002", "unknown"})
            reference._legacy_ai_orders(1)
        self.assertEqual(economic_state(narrowed), economic_state(reference))
        before = economic_state(narrowed)
        narrowed._legacy_ai_orders(1, actor_ids={actor})
        self.assertEqual(before, economic_state(narrowed))
        self.assertEqual({row[0] for row in narrowed.ai_ordered}, {actor})

    def test_humans_disabled_weekends_and_zero_exposure_get_no_extra_actions(self):
        cases = ("human", "disabled", "weekend", "zero_exposure")
        for kind in cases:
            with self.subTest(case=kind):
                room = make_room(day=date(2026, 10, 24) if kind == "weekend" else date(2026, 10, 28),
                                 physical_options={"npc_enabled": kind != "disabled"})
                if kind == "human":
                    for actor in sorted(room._active_ai()):
                        room.assign_seat(actor, "Synthetic human", token_hash("member:"+actor))
                room.start()
                if kind == "zero_exposure":
                    with patch.object(room, "_forecast", return_value=0.), \
                            patch.object(room, "_position", return_value=0.), \
                            patch.object(room, "_baseline", return_value=0.):
                        through(room, 60)
                else:
                    through(room, 60)
                self.assertEqual(list(room.market.events), [])
                self.assertEqual(len(room.market.orders), 0)
                self.assertTrue(all(room.market.actions_used(actor) == 0 for actor in room.seats))

    def test_action_and_quantity_limits_remain_enforced(self):
        room = make_room(max_actions=2)
        room.start()
        through(room, 60)
        self.assertGreater(len(room.market.orders), 0)
        self.assertTrue(all(room.market.actions_used(actor) <= 2 for actor in room.seats))
        self.assertTrue(all(order.quantity_mwh <= room.rules.max_order_quantity_mwh
                            for order in room.market.orders.values()))
        self.assertEqual(len(room.ai_ordered), len(room._active_ai())*24)

    def test_wider_delivery_horizon_does_not_multiply_observations(self):
        counts = []
        for horizon in (1, 12):
            room = make_room(day=date(2026, 10, 6), horizon_days=horizon)
            room.start()
            observations = []
            def observe(policy, observation):
                observations.append((room.current_point, observation))
                return [OrderIntent(action="wait")]
            with patch.object(AdaptiveAgent, "decide", new=observe):
                through(room, 60)
            expected = len(room._active_ai())*3*8
            self.assertEqual(len(observations), expected)
            self.assertEqual(len(room.ai_ordered), expected)
            self.assertEqual(Counter((actor, hour) for actor, _, hour, _ in room.ai_ordered),
                             Counter({(actor, hour): 3 for actor, _, hour, _ in room.ai_ordered}))
            self.assertEqual(len(room.market.orders), 0)
            for point, observation in observations:
                self.assertEqual(len(observation.public_spot_history), point)
                self.assertEqual(observation.max_order_quantity_mwh,
                                 room.rules.max_order_quantity_mwh)
                self.assertEqual(observation.fusion_price_min, room.rules.fusion_price_min)
                self.assertEqual(observation.fusion_price_max, room.rules.fusion_price_max)
                self.assertEqual(observation.actions_remaining, room.rules.max_monthly_actions)
            counts.append(len(observations))
        self.assertEqual(counts[0], counts[1])

    def test_preparation_has_no_point40_synchronous_batch(self):
        room = make_room(clock_options={"mode": "manual", "preparation_seconds": 60})
        room.start()
        self.assertEqual(room.current_point, 36)
        through(room, 40)
        self.assertEqual(room.ai_ordered, set())
        self.assertEqual(room.ai_rounds_today, 0)
        through(room, 60)
        self.assertEqual(len(room.ai_ordered), len(room._active_ai())*24)
        self.assertEqual(room.ai_rounds_today, 3)


class StaggeredBaselineReplayTests(unittest.TestCase):
    def test_midwindow_save_load_and_replay_with_interleaved_human(self):
        room = make_room()
        room.assign_seat("load_cement_002", "Synthetic human", token_hash("member"))
        room.start()
        through(room, 44)
        room.submit("load_cement_002", "buy", room.earliest_delivery, 18, .08, .001)
        through(room, 50)
        with TemporaryDirectory() as folder:
            data = Path(folder)
            save_room("baseline0001", room, directory=data)
            payload = json.loads((data / "baseline0001.json").read_text())
            self.assertEqual(payload["physical_options"]["npc_attention_protocol"], PROTOCOL)
            self.assertNotIn("baseline_attention_queue", payload)
            restored = load_room("baseline0001", directory=data,
                                 management=Management(data / "management.json"))
            self.assertEqual(economic_state(room), economic_state(restored))
            self.assertEqual(room.commands, restored.commands)
            for candidate in (room, restored):
                candidate.submit("load_cement_002", "buy", candidate.earliest_delivery, 21, .08, .001)
                through(candidate, 60)
            self.assertEqual(economic_state(room), economic_state(restored))
            self.assertEqual(room.commands, restored.commands)
            self.assertNotIn("load_cement_002", {row[0] for row in restored.ai_ordered})
            self.assertEqual(restored.market.actions_used("load_cement_002"), 2)

    def test_bulk_day_matches_ticks_and_replays(self):
        bulk, ticks = make_room(), make_room()
        bulk.start()
        ticks.start()
        bulk.advance_day()
        while ticks.trading_day == ticks.start_day:
            ticks.advance_tick()
        self.assertEqual(economic_state(bulk), economic_state(ticks))
        self.assertEqual(bulk.current_point, 40)
        self.assertEqual(bulk.ai_rounds_today, 0)
        self.assertEqual(bulk.ai_ordered, set())
        with TemporaryDirectory() as folder:
            data = Path(folder)
            save_room("baseline0002", bulk, directory=data)
            restored = load_room("baseline0002", directory=data,
                                 management=Management(data / "management.json"))
            self.assertEqual(economic_state(bulk), economic_state(restored))
            self.assertEqual(bulk.commands, restored.commands)

    def test_unmarked_archive_replay_keeps_legacy_schedule_and_manual_rounds(self):
        room = make_room(marked=False)
        room.start()
        room.ai_round()
        through(room, 50)
        with TemporaryDirectory() as folder:
            data = Path(folder)
            save_room("baseline0003", room, directory=data)
            restored = load_room("baseline0003", directory=data,
                                 management=Management(data / "management.json"))
            self.assertEqual(economic_state(room), economic_state(restored))
            self.assertNotIn("npc_attention_protocol", restored.physical_options)
            self.assertFalse(restored.uses_staggered_baseline)
            self.assertEqual(room.ai_rounds_today, 3)


if __name__ == "__main__":
    unittest.main()
