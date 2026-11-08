"""Opt-in, visible-book execution reconstruction, never promised pending fills."""
from copy import deepcopy
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from arena.config import load_rules_for_date
from arena.core import Market, MarketError
from arena.npc_controller import _declaration, _revise_plan
from arena.npc_schedule import EnterpriseProfile, EnterpriseState
from arena.npc_utility import choose_hedge
from arena.spot_rules import load_spot_rules_for_date


class VisibleExecutionTests(unittest.TestCase):
    def fixture(self, side='buy', reference=None, marker=True, **rule_changes):
        today = date(2026, 10, 14)
        day = today + timedelta(days=2)
        actor = 'test_' + side
        rules = replace(load_rules_for_date(today), **rule_changes)
        market = Market(rules, today)
        if reference is None:
            reference = .30 if side == 'buy' else .08
        room = SimpleNamespace(
            seed=73, rules=rules, spot_rules=load_spot_rules_for_date(today),
            physical_options=({'npc_execution_protocol': 'visible-book-v1'} if marker else {}),
            market=market, trading_day=today, start_day=today, month_end=day,
            physical=SimpleNamespace(step=40, events=[], forecast=lambda n: {'issued_step': 40, 'points': []}),
            day_ahead_results={}, current_point=44,
            participants={actor: SimpleNamespace(side=side, kind='industrial' if side == 'buy' else 'generator',
                                                 archetype='cement' if side == 'buy' else 'hydro')},
            contract_book=SimpleNamespace(terms=lambda *args: (0., 0.)),
            planned_meter_hourly=lambda a, d, h: (10. if side == 'buy' else -10.) if h == 0 else 0.,
            _position=lambda a, d, h: market.position_mwh(a, d, h),
            _public_hour_price_reference=lambda h: reference,
            _validate_position=lambda *args: None,
            trace=lambda *args: None,
        )
        profile = EnterpriseProfile('active', .9, 8, 4, 0)
        state = EnterpriseState(actor)
        state.attempted_maturities.add(day.isoformat())
        return room, actor, day, profile, state

    def old_order(self, f, quantity=10., price=None):
        room, actor, day, _, _ = f
        side = room.participants[actor].side
        return room.market.submit(actor, side, day, 0,
                                  price if price is not None else (.10 if side == 'buy' else .28), quantity)

    def liquidity(self, f, quantity=10., price=.20, **kwargs):
        room, actor, day, _, _ = f
        return room.market.submit(kwargs.pop('agent', 'external'),
                                  'sell' if room.participants[actor].side == 'buy' else 'buy',
                                  day, 0, price, quantity, **kwargs)

    def revise(self, f, remaining=100):
        room, actor, day, profile, state = f
        return _revise_plan(room, actor, (day,), profile, state, remaining)

    def test_economic_buy_and_sell_execute_instead_of_imagining_old_fill(self):
        for side in ('buy', 'sell'):
            with self.subTest(side=side):
                f = self.fixture(side)
                old = self.old_order(f)
                external = self.liquidity(f)
                self.assertEqual(self.revise(f), 1)
                room, actor, _, _, state = f
                self.assertEqual(old.status, 'cancelled')
                self.assertEqual(external.status, 'filled')
                self.assertEqual(room.market.trades[-1].price, .20)
                self.assertEqual(room.market.actions_used(actor), 3)
                self.assertEqual(sum(state.revisions.values()), 1)

    def test_unmarked_room_preserves_legacy_pending_hedge_comparison(self):
        f = self.fixture(marker=False)
        old = self.old_order(f)
        self.liquidity(f)
        events = deepcopy(f[0].market.events)
        self.assertEqual(self.revise(f), 0)
        self.assertEqual(old.status, 'open')
        self.assertEqual(f[0].market.events, events)

    def test_uneconomic_visible_buy_and_sell_are_not_forced(self):
        for side, reference, old_price, external_price in (
                ('buy', .08, .08, .28), ('sell', .30, .284, .10)):
            with self.subTest(side=side):
                f = self.fixture(side, reference)
                old = self.old_order(f, price=old_price)
                self.liquidity(f, price=external_price)
                self.revise(f)
                self.assertFalse(f[0].market.trades)
                self.assertNotEqual(old.status, 'filled')

    def test_thin_depth_does_not_discard_larger_useful_pending_plan(self):
        for side in ('buy', 'sell'):
            with self.subTest(side=side):
                f = self.fixture(side)
                old = self.old_order(f, quantity=10.)
                self.liquidity(f, quantity=2.)
                self.assertEqual(self.revise(f), 0)
                self.assertEqual(old.status, 'open')
                self.assertEqual(old.remaining_mwh, 10.)
                self.assertFalse(f[0].market.trades)

    def test_depth_may_cover_old_small_order_without_covering_whole_gap(self):
        f = self.fixture()
        old = self.old_order(f, quantity=2.)
        self.liquidity(f, quantity=2.)
        self.liquidity(f, quantity=8., price=.21)
        self.assertEqual(self.revise(f), 1)
        self.assertEqual(old.status, 'cancelled')
        self.assertEqual(sum(t.quantity_mwh for t in f[0].market.trades), 2.)
        self.assertEqual(list(f[0].market.orders.values())[-1].quantity_mwh, 2.)

    def test_full_remaining_means_all_same_side_orders_not_first_order(self):
        f = self.fixture()
        old = [self.old_order(f, quantity=2.), self.old_order(f, quantity=3.)]
        self.liquidity(f, quantity=4.)
        self.assertEqual(self.revise(f), 0)
        self.assertTrue(all(o.status == 'open' for o in old))

    def test_partial_prior_fill_uses_confirmed_position_and_actual_cash(self):
        f = self.fixture(execution_price='resting')
        old = self.old_order(f)
        self.liquidity(f, quantity=4., price=.10)
        self.liquidity(f, quantity=6., price=.20)
        observed = []
        def capture(obs, rules, **kwargs):
            observed.append(obs)
            return choose_hedge(obs, rules, **kwargs)
        with patch('arena.npc_controller.choose_hedge', side_effect=capture):
            self.assertEqual(self.revise(f), 1)
        self.assertEqual(old.remaining_mwh, 6.)
        executed = [o for o in observed if o.quote_price == .20]
        self.assertTrue(executed)
        self.assertEqual(executed[0].contracts_mwh, (1.,) * 4)
        self.assertEqual(executed[0].contract_values_yuan, (100.,) * 4)
        self.assertEqual(sum(t.quantity_mwh for t in f[0].market.trades), 10.)

    def test_own_opposite_is_neither_liquidity_nor_cancelled(self):
        f = self.fixture(direction_lock='none')
        old = self.old_order(f, quantity=2.)
        opposite = self.liquidity(f, agent=f[1], quantity=2., price=.15)
        self.liquidity(f, quantity=2., price=.20)
        f[0].participants[f[1]].side = 'both'
        self.assertEqual(self.revise(f), 1)
        self.assertEqual(old.status, 'cancelled')
        self.assertEqual(opposite.status, 'open')
        self.assertEqual(f[0].market.trades[-1].seller_id, 'external')
        self.assertEqual(f[0].market.actions_used(f[1]), 4)

    def test_own_and_auction_quotes_are_not_visible_external_execution(self):
        f = self.fixture(direction_lock='none')
        old = self.old_order(f)
        self.liquidity(f, agent=f[1], price=.20)
        self.liquidity(f, price=.20, market_type='auction')
        self.assertEqual(self.revise(f), 0)
        self.assertEqual(old.status, 'open')
        self.assertFalse(f[0].market.trades)

    def test_off_grid_price_uses_nearest_crossing_tick_and_actual_trade_price(self):
        for side in ('buy', 'sell'):
            for mode in ('resting', 'incoming', 'midpoint'):
                with self.subTest(side=side, mode=mode):
                    f = self.fixture(side, execution_price=mode)
                    old = self.old_order(f)
                    self.liquidity(f, price=.20005)
                    crossing = .2001 if side == 'buy' else .20
                    expected = {'resting': .20005, 'incoming': crossing,
                                'midpoint': round((crossing + .20005) / 2, 6)}[mode]
                    observed = []
                    def capture(obs, rules, **kwargs):
                        observed.append(obs)
                        return choose_hedge(obs, rules, **kwargs)
                    with patch('arena.npc_controller.choose_hedge', side_effect=capture):
                        self.assertEqual(self.revise(f), 1)
                    self.assertEqual(old.status, 'cancelled')
                    self.assertEqual(list(f[0].market.orders.values())[-1].price, crossing)
                    self.assertEqual(f[0].market.trades[-1].price, expected)
                    self.assertIn(expected, [o.quote_price for o in observed])

    def test_visible_candidate_respects_both_fusion_boundaries(self):
        for side, price in (('buy', .284), ('sell', .10)):
            with self.subTest(side=side):
                f = self.fixture(side, reference=.65 if side == 'buy' else .08,
                                 fusion_price_min=.08 if side == 'buy' else .10)
                self.old_order(f, price=.10 if side == 'buy' else .284)
                self.liquidity(f, price=price)
                self.assertEqual(self.revise(f), 1)
                self.assertEqual(list(f[0].market.orders.values())[-1].price, price)

    def test_time_priority_with_mixed_crossed_off_grid_levels_is_conservative(self):
        f = self.fixture(matching_priority='time_price')
        old = self.old_order(f)
        self.liquidity(f, price=.20004)
        self.liquidity(f, price=.20001)
        self.assertEqual(self.revise(f), 0)
        self.assertEqual(old.status, 'open')
        self.assertFalse(f[0].market.trades)

    def test_price_priority_only_takes_exact_best_level_depth(self):
        f = self.fixture()
        old = self.old_order(f, quantity=2.)
        self.liquidity(f, quantity=5., price=.20004)
        best = self.liquidity(f, quantity=2., price=.20001)
        self.assertEqual(self.revise(f), 1)
        self.assertEqual(old.status, 'cancelled')
        self.assertEqual(best.status, 'filled')
        self.assertEqual(len(f[0].market.trades), 1)
        self.assertEqual(f[0].market.trades[0].quantity_mwh, 2.)

    def test_no_order_assessed_maturity_can_use_later_visible_opportunity(self):
        f = self.fixture()
        self.liquidity(f, quantity=2.)
        self.assertEqual(self.revise(f), 1)
        latest = list(f[0].market.orders.values())[-1]
        self.assertEqual(latest.quantity_mwh, 2.)
        self.assertEqual(latest.price, .20)
        self.assertEqual(latest.status, 'filled')

    def test_depth_restriction_does_not_remove_legacy_economic_repricing(self):
        f = self.fixture(reference=.18)
        old = self.old_order(f, price=.284)
        self.liquidity(f, quantity=2., price=.28, market_type='auction')
        self.assertEqual(self.revise(f), 1)
        self.assertEqual(old.status, 'cancelled')
        self.assertLess(list(f[0].market.orders.values())[-1].price, .284)

    def test_quota_precheck_and_stale_quota_rollback_preserve_old_order(self):
        for remaining in (1, 2):
            with self.subTest(remaining=remaining):
                f = self.fixture(max_monthly_actions=2)
                old = self.old_order(f)
                self.liquidity(f)
                before = deepcopy(f[0].market.events)
                self.assertEqual(self.revise(f, remaining), 0)
                self.assertEqual(old.status, 'open')
                self.assertEqual(f[0].market.events, before)
                self.assertEqual(f[0].market.actions_used(f[1]), 1)
                self.assertFalse(f[4].revisions)

    def test_position_rejection_rolls_back_cancel_and_preserves_public_book(self):
        f = self.fixture()
        old = self.old_order(f)
        self.liquidity(f)
        before = deepcopy(f[0].market.events)
        f[0]._validate_position = lambda *args: (_ for _ in ()).throw(MarketError('position rejected'))
        self.assertEqual(self.revise(f), 0)
        self.assertEqual(old.status, 'open')
        self.assertEqual(f[0].market.events, before)
        self.assertEqual(f[0].market.actions_used(f[1]), 1)
        self.assertFalse(f[4].revisions)

    def test_existing_attendance_revision_caps_are_unchanged(self):
        for attention, used, expected in (('opening', 0, 0), ('periodic', 1, 0),
                                          ('active', 2, 0), ('periodic', 0, 1),
                                          ('active', 1, 1)):
            with self.subTest(attention=attention, used=used):
                f = self.fixture()
                f = (*f[:3], replace(f[3], attention=attention), f[4])
                self.old_order(f)
                self.liquidity(f)
                f[4].revisions[str(f[2])] = used
                self.assertEqual(self.revise(f), expected)
                self.assertEqual(sum(f[4].revisions.values()), used + expected)

    def test_already_marketable_order_keeps_its_queue_position(self):
        f = self.fixture()
        old = self.old_order(f, price=.21)
        # An adapter may retain a crossed snapshot while matching is deferred.
        with patch.object(f[0].market, '_match'):
            self.liquidity(f, price=.20)
        before = deepcopy(f[0].market.events)
        self.assertEqual(self.revise(f), 0)
        self.assertEqual(old.status, 'open')
        self.assertEqual(f[0].market.events, before)

    def test_same_best_depth_is_aggregated_without_using_more_expensive_levels(self):
        f = self.fixture()
        self.old_order(f, quantity=3.)
        self.liquidity(f, quantity=1.)
        self.liquidity(f, quantity=2.)
        self.liquidity(f, quantity=7., price=.21)
        self.assertEqual(self.revise(f), 1)
        self.assertEqual([t.quantity_mwh for t in f[0].market.trades], [1., 2.])
        self.assertEqual(list(f[0].market.orders.values())[-1].quantity_mwh, 3.)

    def test_time_priority_single_price_level_is_exact_and_usable(self):
        f = self.fixture(matching_priority='time_price')
        self.old_order(f)
        self.liquidity(f, price=.20005)
        self.assertEqual(self.revise(f), 1)
        self.assertEqual(f[0].market.trades[-1].price, .200075)

    def test_position_capacity_caps_visible_quantity_before_submission(self):
        f = self.fixture()
        self.old_order(f, quantity=2.)
        self.liquidity(f)
        f[0]._forecast = lambda *args: 2.  # The real room ceiling is 1.5 times forecast.
        self.assertEqual(self.revise(f), 1)
        self.assertEqual(list(f[0].market.orders.values())[-1].quantity_mwh, 3.)

    def test_existing_opposite_and_auction_orders_reserve_gross_capacity(self):
        f = self.fixture(direction_lock='none')
        old = self.old_order(f, quantity=2.)
        opposite = [self.liquidity(f, agent=f[1], quantity=6., price=.15) for _ in range(2)]
        auction = f[0].market.submit(f[1], 'buy', f[2], 0, .10, 4., market_type='auction')
        self.liquidity(f)
        self.assertEqual(self.revise(f), 1)
        self.assertEqual(old.status, 'cancelled')
        self.assertTrue(all(order.status == 'open' for order in opposite))
        self.assertEqual(auction.status, 'open')
        self.assertEqual(list(f[0].market.orders.values())[-1].quantity_mwh, 4.)

    def test_unknown_protocol_does_not_enable_reconstruction(self):
        f = self.fixture()
        f[0].physical_options['npc_execution_protocol'] = 'unknown-future-version'
        old = self.old_order(f)
        self.liquidity(f)
        self.assertEqual(self.revise(f), 0)
        self.assertEqual(old.status, 'open')

    def test_actual_action_charges_follow_cancel_and_submit_configuration(self):
        for cancel, submit in ((False, True), (True, False), (False, False)):
            with self.subTest(cancel=cancel, submit=submit):
                f = self.fixture(count_cancel=cancel, count_submit=submit)
                self.old_order(f)
                self.liquidity(f)
                before = f[0].market.actions_used(f[1])
                self.assertEqual(self.revise(f), 1)
                self.assertEqual(f[0].market.actions_used(f[1]) - before, int(cancel) + int(submit))

    def test_risk_cancellation_fallback_does_not_require_full_visible_depth(self):
        f = self.fixture()
        old = self.old_order(f)
        self.liquidity(f, quantity=2.)
        f[0].planned_meter_hourly = lambda *args: 0.
        self.assertEqual(self.revise(f), 0)
        self.assertEqual(old.status, 'cancelled')
        self.assertEqual(f[0].market.actions_used(f[1]), 2)
        self.assertEqual(sum(f[4].revisions.values()), 1)

    def test_matching_exception_rolls_back_fills_cash_events_and_all_orders(self):
        f = self.fixture()
        old = self.old_order(f)
        external = self.liquidity(f)
        market = f[0].market
        before = deepcopy(market.events)
        match = market._match
        def fail_after_match(order):
            match(order)
            raise MarketError('synthetic post-fill rejection')
        with patch.object(market, '_match', side_effect=fail_after_match):
            self.assertEqual(self.revise(f), 0)
        self.assertEqual(old.status, 'open')
        self.assertEqual(external.status, 'open')
        self.assertEqual(external.remaining_mwh, 10.)
        self.assertEqual(market.events, before)
        self.assertFalse(market.trades)
        self.assertEqual(market.position_mwh(f[1], f[2], 0), 0.)
        self.assertEqual(market.actions_used(f[1]), 1)
        self.assertFalse(f[4].revisions)
        # A permitted retry uses the same restored IDs and executes only once.
        self.assertEqual(self.revise(f), 1)
        self.assertEqual(len(market.trades), 1)
        self.assertEqual(market.trades[0].id, 1)
        self.assertEqual(list(market.orders)[-1], 3)


class VisibleExecutionRoomTests(unittest.TestCase):
    def room(self, marker=True):
        from tests.test_shared_physical import tiny_room
        options = {'npc_enabled': True, 'npc_policy': 'enterprise-reconstruction-v1',
                   'npc_arrivals': True}
        if marker:
            options['npc_execution_protocol'] = 'visible-book-v1'
        return tiny_room(horizon_days=1, physical_options=options)

    def test_real_room_only_changes_later_attendance_and_confirmed_fill(self):
        marked, legacy = self.room(), self.room(False)
        marked.start(); legacy.start()
        marked.advance_tick(); legacy.advance_tick()
        self.assertEqual(marked.market.events, legacy.market.events)
        opening_trades = len(marked.market.trades)
        for room in (marked, legacy):
            while room.current_point < 43:
                room.advance_tick()
        self.assertEqual(len(legacy.market.trades), opening_trades)
        self.assertEqual(len(marked.market.trades), opening_trades + 1)
        amendment = list(marked.market.orders.values())[-1]
        self.assertEqual(amendment.agent_id, 'gen_hydro_001')
        self.assertEqual(amendment.status, 'filled')
        self.assertEqual(amendment.quantity_mwh, .066)
        self.assertEqual(marked.market.trades[-1].price, amendment.price)
        self.assertEqual(sum(marked.npc_states[amendment.agent_id].revisions.values()), 1)
        self.assertEqual(marked.market.actions_used(amendment.agent_id), 2)

    def test_midwindow_save_load_replays_marker_state_fill_and_cash_exactly(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from arena.management import Management
        from arena.server import save_room, load_room
        from arena.npc_controller import _trade_cash
        room = self.room()
        room.start(); room.advance_tick(); room.advance_tick()
        with TemporaryDirectory(prefix='visible-execution-') as tmp:
            path = Path(tmp)
            save_room('visible00001', room, directory=path)
            restored = load_room('visible00001', directory=path, management=Management(path / 'management.json'))
            self.assertEqual(restored.physical_options['npc_execution_protocol'], 'visible-book-v1')
            self.assertEqual(room.market.events, restored.market.events)
            self.assertEqual(room.npc_arrival_queue.export(), restored.npc_arrival_queue.export())
            for current in (room, restored):
                current.advance_tick()
            self.assertEqual(room.market.events, restored.market.events)
            self.assertEqual(room.market.trades, restored.market.trades)
            actor = 'gen_hydro_001'
            self.assertEqual(room.npc_states[actor].export(), restored.npc_states[actor].export())
            self.assertEqual(_trade_cash(room, actor, room.earliest_delivery, 13),
                             _trade_cash(restored, actor, restored.earliest_delivery, 13))
            self.assertEqual(room.interval_ledger, restored.interval_ledger)
            events = deepcopy(restored.market.events)
            self.assertEqual(restored.advance_arrivals(restored.npc_arrival_cursor), 0)
            self.assertEqual(restored.market.events, events)
            save_room('visible00001', restored, directory=path)
            again = load_room('visible00001', directory=path, management=Management(path / 'management.json'))
            self.assertEqual(again.market.events, events)
            self.assertEqual(again.npc_states[actor].export(), restored.npc_states[actor].export())

    def test_claimed_human_actor_is_not_taken_over_on_later_attention(self):
        from arena.room import token_hash
        room = self.room()
        actor = 'gen_hydro_001'
        room.assign_seat(actor, 'Synthetic trainee', token_hash('synthetic-trainee'), 'iot')
        room.start()
        for _ in range(14):
            room.advance_tick()
        self.assertNotIn(actor, room._active_ai())
        self.assertNotIn(actor, room.npc_states)
        self.assertFalse(any(order.agent_id == actor for order in room.market.orders.values()))
        self.assertEqual(room.market.actions_used(actor), 0)

    def test_source_fingerprint_boundary_is_not_weakened(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from arena.management import Management
        from arena.server import save_room, load_room
        room = self.room(); room.start(); room.advance_tick()
        with TemporaryDirectory(prefix='visible-fingerprint-') as tmp:
            path = Path(tmp)
            save_room('visible00002', room, directory=path)
            archive = path / 'visible00002.json'
            payload = json.loads(archive.read_text())
            payload['engine_fingerprint'] = 'synthetic-different-source'
            archive.write_text(json.dumps(payload))
            with self.assertRaisesRegex(ValueError, 'engine|fingerprint|引擎|版本'):
                load_room('visible00002', directory=path, management=Management(path / 'management.json'))


if __name__ == '__main__':
    unittest.main()
