"""Synthetic all-market opening-coverage sensitivity, not parameter calibration.

The cap scales opening portfolios for both buyers and sellers, including VPPs.
It is not a buyer-only intervention. Equal physical hashes show unchanged physical
trajectories, not isolated buyer causality: seller exposure and contract reference
samples can change too. ``opening_buyers`` includes buy-capable bidirectional
actors; ``permitted_side`` describes eligibility, not a particular hourly decision.
"""
from collections import Counter
from dataclasses import asdict, replace
from datetime import date, timedelta
from pathlib import Path
import argparse
import json
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import check_multiday_market as fixture
fixture.configure(Path(__file__).resolve().parents[1])
from arena.room import TrainingRoom, token_hash
from arena.config import load_rules_for_date


def build(seed, cap, extra_buyer=False):
    args=argparse.Namespace(start=date(2026,11,9),days=5,seed=seed,scenario='normal',policy='baseline',protocol='candidate')
    template=fixture.make_room(args)
    roster=list(template.roster)
    if extra_buyer:
        original={p.id:p for p in fixture.make_roster()}
        roster.append(replace(original['load_cement_003'],kind='industrial',side='buy',retailer_id=None,claimable=True))
    return TrainingRoom(replace(load_rules_for_date(args.start),initial_user_contract_ratio=cap),args.start,seed,
        token_hash('synthetic-host'),token_hash('synthetic-invite'),training_end_day=args.start+timedelta(days=4),
        roster_saved=[asdict(p) for p in roster],roster_settings=template.roster_settings,
        clock_options={'mode':'manual'},physical_options=template.physical_options)


def run(seed, cap, extra_buyer=False):
    room=build(seed,cap,extra_buyer)
    room.start()
    target=room.earliest_delivery
    opening=[]
    for p in room.roster:
        if p.side in {'buy','both'}:
            forecast=sum(room._forecast(p.id,target,h) for h in range(24))
            position=sum(room._position(p.id,target,h) for h in range(24))
            opening.append({'actor':p.id,'kind':p.kind,'permitted_side':p.side,
                            'role':'bidirectional_buyer_seller' if p.side=='both' else 'buyer',
                            'forecast_mwh':forecast,'initial_mwh':position,
                            'initial_coverage':position/forecast if forecast else None})
    while room.current_point<60:
        room.advance_tick()
    fixture.check_invariants(room)
    assert all(t.buyer_id!=t.seller_id for t in room.market.trades)
    assert all(room.market.actions_used(p.id)<=24 for p in room.roster)
    return {'seed':seed,'coverage_cap':cap,'extra_buyer':extra_buyer,'opening_buyers':opening,
            'coverage_intervention_scope':'all_opening_buyers_and_sellers',
            'physical_hash_scope':'Physical trajectories excluding settlement references; equality does not isolate buyer causality.',
            'orders_by_side':dict(Counter(o.side for o in room.market.orders.values())),
            'trades':len(room.market.trades),'traded_mwh':sum(t.quantity_mwh for t in room.market.trades),
            'physical_hash':fixture.digest([{k:v for k,v in r.items() if k!='settlement_references'} for r in room.physical.rows]),
            'invariants':'passed'}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    if args.output.exists():raise ValueError('Use a new output; preserve prior evidence')
    rows=[]
    for seed in (42,73):
        for extra in (False,True):
            for cap in (0.,.4,.8):
                row=run(seed,cap,extra);rows.append(row);print(json.dumps(row),flush=True)
    for seed in (42,73):
        for extra in (False,True):
            assert len({r['physical_hash'] for r in rows if r['seed']==seed and r['extra_buyer']==extra})==1
    args.output.write_text(json.dumps({'scope':'Synthetic first trading window only; not full-day settlement or real calibration','cases':rows},indent=2)+'\n')
