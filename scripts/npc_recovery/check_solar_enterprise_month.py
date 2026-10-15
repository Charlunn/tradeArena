"""Bounded synthetic full-month run and separate-process authoritative replay.

Use run then replay from this repository with the same engine fingerprint.
This never overwrites an existing run, requests real data, or creates a cache.
"""
import argparse
from collections import Counter
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import resource
import time

from arena.config import load_rules_for_date
from arena.engine_version import ENGINE_FINGERPRINT
from arena.room import TrainingRoom, token_hash
from arena.server import load_room, save_room

ROOT = Path('output/npc-recovery/solar-enterprise-full-month')
ROOM = 'solarent0001'
ACTORS = ('load_cement_002', 'gen_hydro_001')


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def rss_kib():
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith('VmRSS:'):
            return int(line.split()[1])


def inventory(room):
    assessments = [record for state in room.npc_states.values()
                   for record in state.production_assessments.values()]
    return {
        'participants': len(room.roster), 'points': room.physical.step,
        'orders': len(room.market.orders), 'trades': len(room.market.trades),
        'events_sha256': digest(room.market.events),
        'states_sha256': digest({key: state.export() for key, state in room.npc_states.items()}),
        'plans_sha256': digest({key: {day.isoformat(): mode for day, mode in model.plans.items()}
                                for key, model in room.production.items()}),
        'statements': {actor: room.statement_totals(actor) for actor in ACTORS},
        'production_decisions': dict(Counter(x.get('mode') for x in assessments if x.get('applied'))),
        'production_reasons': dict(Counter(x.get('reason') for x in assessments)),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('run', 'replay'))
    parser.add_argument('--output', type=Path, default=ROOT)
    parser.add_argument('--room-id', default=ROOM)
    args = parser.parse_args()
    global_root, global_room = args.output, args.room_id
    if len(global_room) != 12 or not global_room.isalnum():
        raise ValueError('room-id must be 12 alphanumeric characters')
    global_root.mkdir(parents=True, exist_ok=True)
    archive = global_root / (global_room + '.json')
    result_path = global_root / 'result.json'
    started = time.monotonic()
    if args.mode == 'run':
        if archive.exists() or result_path.exists():
            raise RuntimeError('existing full-month evidence retained; use replay or a separate directory')
        day = date(2026, 10, 1)
        room = TrainingRoom(load_rules_for_date(day), day, 42,
                            token_hash('synthetic-factory-month-host'),
                            token_hash('synthetic-factory-month-invite'),
                            roster_settings={'physical_quantity_multiplier': 30},
                            physical_options={'npc_policy': 'enterprise-reconstruction-v1',
                                              'npc_arrivals': True, 'npc_production_plans': True})
        room.start()
        print('engine', ENGINE_FINGERPRINT, flush=True)
        while not room.finished:
            room.advance_day()
            save_room(global_room, room, directory=global_root)
            print(json.dumps({'day': room.trading_day.isoformat(), 'finished': room.finished,
                              'orders': len(room.market.orders), 'rss_kib': rss_kib(),
                              'elapsed': round(time.monotonic()-started, 3)}), flush=True)
            if rss_kib() > 4096 * 1024:
                raise RuntimeError('memory guard; latest daily archive preserved')
        result = {'engine_fingerprint': ENGINE_FINGERPRINT,
                  'synthetic_fixture': True, 'quantity_multiplier': 30,
                  'status': 'run_complete_replay_pending', **inventory(room),
                  'run_save_seconds': time.monotonic()-started,
                  'run_end_rss_kib': rss_kib(),
                  'run_peak_rss_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  'archive_sha256': sha256(archive.read_bytes()).hexdigest()}
        quantities=sorted(order.quantity_mwh for order in room.market.orders.values())
        actor_counts=Counter(order.agent_id for order in room.market.orders.values())
        from arena.npc_schedule import profile_for
        behavior={'synthetic_not_empirical':True,
            'attention_profiles':dict(Counter(profile_for(room.seed,k,p.kind).attention for k,p in room.participants.items())),
            'tradeable_subjects':sum(p.claimable for p in room.participants.values()),
            'tradeable_attention_profiles':dict(Counter(profile_for(room.seed,k,p.kind).attention for k,p in room.participants.items() if p.claimable)),
            'actors_with_orders':len(actor_counts),
            'order_mwh_quantiles':{str(q):quantities[min(len(quantities)-1,int((len(quantities)-1)*q))] for q in (0,.1,.5,.9,.99,1)},
            'orders_below_1_mwh':sum(q<1 for q in quantities),
            'delivery_dates':dict(sorted(Counter(str(o.delivery_day) for o in room.market.orders.values()).items())),
            'lead_days':dict(sorted(Counter((o.delivery_day-o.submitted_day).days for o in room.market.orders.values()).items())),
            'hourly':[]}
        for hour in range(24):
            rt=[p*1000 for values in room.public_spot.values() for p in values[hour*4:hour*4+4]]
            da=[p*1000 for values in room.day_ahead_results.values() for p in values['prices'][hour*4:hour*4+4]]
            trades=[t for t in room.market.trades if t.period==hour];q=sum(t.quantity_mwh for t in trades)
            behavior['hourly'].append({'hour':hour,'rt_mean':sum(rt)/len(rt),'rt_floor80_fraction':sum(abs(p-80)<.001 for p in rt)/len(rt),'da_mean':sum(da)/len(da),'fusion_mwh':q,'fusion_vwap':sum(t.price*1000*t.quantity_mwh for t in trades)/q if q else None})
        (global_root/'behavior.json').write_text(json.dumps(behavior,indent=2)+'\n')
        result_path.write_text(json.dumps(result, indent=2)+'\n')
    else:
        result = json.loads(result_path.read_text())
        assert result['engine_fingerprint'] == ENGINE_FINGERPRINT, 'different engine; do not reinterpret archive'
        before = sha256(archive.read_bytes()).hexdigest()
        assert before == result['archive_sha256']
        from scripts.npc_recovery.market_behavior_audit import install_submit_observer
        finish_observation = install_submit_observer()
        room = load_room(global_room, directory=global_root)
        behavior_audit = finish_observation(room)
        actual = inventory(room)
        for key, value in actual.items():
            assert value == result[key], f'authoritative replay mismatch: {key}'
        assert sha256(archive.read_bytes()).hexdigest() == before
        # Read-only economic acceptance evidence from the already replayed room.
        # Include historical month keys: the terminal day can belong to next month.
        used = list(room.market._actions.values())
        over_budget = [key for key, count in room.market._actions.items()
                       if not 0 <= count <= room.rules.max_monthly_actions]
        invalid_orders = [o.id for o in room.market.orders.values()
                          if not 0 < o.quantity_mwh <= room.rules.max_order_quantity_mwh
                          or not room.rules.fusion_price_min <= o.price <= room.rules.fusion_price_max]
        assert not over_budget, 'monthly declaration budget exceeded'
        assert not invalid_orders, 'order economic bounds violated'
        audit = {'engine_fingerprint': ENGINE_FINGERPRINT,
                 'scope': 'synthetic exact replay; historical monthly action keys',
                 'monthly_action_limit': room.rules.max_monthly_actions,
                 'maximum_actions_used': max(used, default=0),
                 'actor_months_with_actions': len(used),
                 'actor_months_at_limit': sum(n == room.rules.max_monthly_actions for n in used),
                 'over_budget_actor_months': len(over_budget),
                 'invalid_order_quantity_or_price': len(invalid_orders),
                 'maximum_order_quantity_mwh': room.rules.max_order_quantity_mwh}
        (global_root / 'economic-audit.json').write_text(json.dumps(audit, indent=2)+'\n')
        (global_root / 'behavior-audit.json').write_text(json.dumps(behavior_audit, indent=2)+'\n')
        result.update(status='full_month_authoritative_replay_passed',
                      replay_seconds=time.monotonic()-started,
                      replay_end_rss_kib=rss_kib(),
                      replay_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        (global_root / 'replay-result.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
