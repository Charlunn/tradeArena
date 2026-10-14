"""Read-only fresh-process verification of the frozen full-month archive."""
from pathlib import Path
from hashlib import sha256
import json, time, resource, sys, shutil
from arena.server import load_room
from arena.engine_version import ENGINE_FINGERPRINT
from arena import finished_checkpoint as cp

root = Path('output/npc-recovery/arrival-full-month-final')
expected = json.loads((root / 'result.json').read_text())
assert ENGINE_FINGERPRINT == expected['engine_fingerprint']
mode = sys.argv[1] if len(sys.argv) > 1 else 'cached'
assert mode in ('cached', 'replay')
if mode == 'replay':
    source = root / 'arrivemonth1.json'
    isolated = root / 'fresh-replay-isolated'
    isolated.mkdir(exist_ok=True)
    shutil.copyfile(source, isolated / source.name)
    assert not (isolated / '.finished-cache').exists()
    cp.schedule_finished = lambda *args, **kwargs: False
    load_directory = isolated
else:
    assert cp.cache_path(root, 'arrivemonth1', cp.archive_digest(root / 'arrivemonth1.json')).exists()
    load_directory = root

def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

before = sha256((root / 'arrivemonth1.json').read_bytes()).hexdigest()
start = time.monotonic()
room = load_room('arrivemonth1', directory=load_directory)
assert room.finished and room.physical.step == 2976
assert digest(room.market.events) == expected['events_sha256']
assert digest({actor: state.export() for actor, state in room.npc_states.items()}) == expected['states_sha256']
for actor, statement in expected['statements'].items():
    assert room.statement_totals(actor) == statement
assert sha256((root / 'arrivemonth1.json').read_bytes()).hexdigest() == before
result = dict(status='fresh_process_' + mode + '_passed', engine_fingerprint=ENGINE_FINGERPRINT,
              elapsed_seconds=time.monotonic() - start,
              peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
              orders=len(room.market.orders), trades=len(room.market.trades),
              archive_sha256=before)
if mode == 'cached':
    from collections import Counter
    from arena.npc_schedule import profile_for
    orders = list(room.market.orders.values())
    sizes = sorted(o.quantity_mwh for o in orders)
    prices = sorted(t.price * 1000 for t in room.market.trades)
    def quantiles(values):
        return {str(p): values[min(len(values)-1, int((len(values)-1)*p))] for p in (0,.1,.5,.9,.99,1)} if values else {}
    policies = Counter(profile_for(room.seed, a.id, a.kind).attention
                       for a in room.roster if a.claimable)
    maturity = Counter((o.delivery_day-o.submitted_day).days for o in orders)
    by_actor = Counter(o.agent_id for o in orders)
    quantities = {}
    for order in orders:
        quantities[order.agent_id] = quantities.get(order.agent_id, 0.) + order.quantity_mwh
    executed = sum(t.quantity_mwh for t in room.market.trades)
    diagnostic = {'source':ENGINE_FINGERPRINT, 'synthetic_not_empirically_calibrated':True,
       'registered_subjects':len(room.roster), 'claimable_subjects':sum(policies.values()),
       'attention_distribution':dict(policies), 'actors_with_orders':len(by_actor),
       'order_size_mwh_quantiles':quantiles(sizes),
       'original_orders_below_0_1_mwh':sum(x<.1 for x in sizes),
       'original_orders_at_least_10_mwh':sum(x>=10 for x in sizes),
       'delivery_lead_days':dict(sorted(maturity.items())),
       'trade_price_yuan_per_mwh_quantiles':quantiles(prices),
       'executed_mwh':executed,
       'volume_weighted_trade_price_yuan_per_mwh':sum(t.price*1000*t.quantity_mwh for t in room.market.trades)/executed if executed else None,
       'maximum_monthly_actions':max(room.market._actions.values(), default=0),
       'monthly_action_limit':room.rules.max_monthly_actions,
       'largest_submitted_volume_actors':sorted(quantities.items(),key=lambda x:-x[1])[:10]}
    (root/'market-diagnostic.json').write_text(json.dumps(diagnostic,indent=2))
(root / ('fresh-' + mode + '.json')).write_text(json.dumps(result, indent=2))
print(json.dumps(result), flush=True)

if mode == 'replay':
    cache_started=time.monotonic()
    original_archive=root/'arrivemonth1.json'
    cp.write_finished(room, original_archive)
    cache=cp.cache_path(root,'arrivemonth1',cp.archive_digest(original_archive))
    summary={'status':'cache_written_from_verified_fresh_replay', 'engine_fingerprint':ENGINE_FINGERPRINT,
             'cache_seconds':time.monotonic()-cache_started, 'cache_bytes':cache.stat().st_size,
             'archive_sha256':before}
    (root/'cache-build.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary),flush=True)
