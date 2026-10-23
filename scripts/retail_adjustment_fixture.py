"""Isolated paired retail fixtures and an independent interval-allocation oracle."""
from dataclasses import asdict,replace
from datetime import date
from math import fsum
from arena.config import load_rules_for_date
from arena.roster import make_roster
from arena.room import TrainingRoom,token_hash
from arena.retail_contracts import statement

RETAILER='retailer_001';CLIENTS=('load_cement_002','load_food_processing_010')


def retail_room(mode='cost_plus',rate=None,npc=False,end=date(2026,11,2),start=date(2026,10,28)):
    originals={p.id:p for p in make_roster()};rows=[originals['gen_'+k+'_001'] for k in ('solar','wind','hydro','thermal')]
    rows += [replace(originals[c],kind='retail_customer',side='none',claimable=False,retailer_id=RETAILER) for c in CLIENTS]
    rows += [replace(originals[RETAILER],client_ids=CLIENTS)]
    return TrainingRoom(replace(load_rules_for_date(start),initial_user_contract_ratio=0.),start,73,token_hash('virtual-host'),token_hash('virtual-invite'),training_end_day=end,roster_saved=[asdict(p) for p in rows],roster_settings={'generation_scale':1,'industry_base_load_factor':.07},clock_options={'mode':'manual'},physical_options={'npc_enabled':npc,'npc_arrivals':npc,'npc_policy':'enterprise-reconstruction-v1','npc_production_plans':True,'retail_contract':{'mode':mode,'rate_yuan_per_mwh':rate if rate is not None else 5. if mode=='cost_plus' else 260.}})


def accounts(room):return [room._interval_account(RETAILER,row) for row in room.physical.settlement_rows()]
def retail(room):return statement(room,RETAILER,accounts(room))
def sample(room):
    room.submit('gen_thermal_001','sell',date(2026,10,30),8,.284,.01)
    room.submit(RETAILER,'buy',date(2026,10,30),8,.284,.01)
    assert len(room.market.trades)==1


def oracle(room,rows):
    clients=tuple(room.participants[RETAILER].client_ids)
    raw={c:[] for c in clients};original={c:[] for c in clients};adjustment={c:[] for c in clients};meters={c:[] for c in clients}
    for physical,bill in zip(room.physical.settlement_rows(),rows):
        total=fsum(max(0.,physical['meters_mwh'][c]) for c in clients)
        for c in clients:
            meter=max(0.,physical['meters_mwh'][c]);meters[c].append(meter)
            if total:
                share=meter/total;raw[c].append(bill['cash_yuan']*share);original[c].append(bill['original_cash_yuan']*share);adjustment[c].append(bill['settlement_adjustment_yuan']*share)
    return {'meters':{c:fsum(v) for c,v in meters.items()},'cost':{c:fsum(v) for c,v in raw.items()},'original':{c:fsum(v) for c,v in original.items()},'adjustment':{c:fsum(v) for c,v in adjustment.items()}}

