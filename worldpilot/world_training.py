"""CLI adapter to the same TrainingRoom authority used by all room pages.

The old eight-asset economic loop has been retired. Research World/DC helpers
remain independently testable; they are not an alternative room or CLI ledger.
"""
import argparse
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import platform

from arena.config import MarketRules, load_rules_for_date
from arena.room import TrainingRoom, token_hash
from arena.roster import roster_snapshot
from arena.physical_world import VERSION
from arena.compact_records import plain_records


def runtime_manifest():
    import scipy
    import numpy
    root=Path(__file__).resolve().parent.parent
    names=('arena/core.py','arena/config.py','arena/room.py','arena/physical_world.py',
           'arena/production.py','arena/solar_geometry.py','arena/generation.py','arena/settlement.py','arena/contract_book.py',
           'arena/compact_records.py','worldpilot/world_training.py')
    return {'python':platform.python_version(),'scipy':scipy.__version__,'numpy':numpy.__version__,
            'solver':'scipy.optimize.linprog/highs',
            'sources':{name:sha256((root/name).read_bytes()).hexdigest() for name in names}}


def _digest(room):
    data={'events':room.market.events,'rows':list(room.physical.rows),'ledger':room.interval_ledger,
          'monthly_adjustment_ledger':room.monthly_adjustment_ledger,
          'settlement_adjustments':plain_records(room.settlement_adjustments),
          'state':room.world_snapshot(organizer=True)['physical_state']}
    return sha256(json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


class WorldTrainingSession:
    """Small command-line facade; every economic command delegates to TrainingRoom."""
    def __init__(self, seed=42, delivery_day=date(2026,10,3), factory_task_units=None,
                 *, scenario='normal', room=None, initial_contract_ratio=.8):
        if room is None:
            start=delivery_day-timedelta(days=2)
            rules=load_rules_for_date(start)
            rules=replace(rules,initial_user_contract_ratio=initial_contract_ratio)
            controls={}
            if factory_task_units is not None:
                if type(factory_task_units) not in (int,float) or not 0<factory_task_units<=2016:
                    raise ValueError('invalid synthetic workload scale')
                controls['load_factor']=factory_task_units/1680
            room=TrainingRoom(rules,start,seed,token_hash('world-cli-organizer'),token_hash('world-cli-invite'),
                              scenario_controls=controls,horizon_days=1,
                              physical_options={'scenario':scenario,'npc_enabled':False})
        self.room=room; self.delivery_day=room.training_end_day
        self.aliases={}
        for kind in ('solar','wind','hydro','thermal'):
            actor=next((p.id for p in room.roster if p.kind=='generator' and p.archetype==kind),None)
            if actor:self.aliases[kind]=actor
        actor=next((p.id for p in room.roster if p.kind=='industrial' and p.claimable),None)
        if actor:self.aliases['factory']=actor
        actor=next(iter(room.physical.batteries),None)
        if actor:self.aliases['battery']=actor

    @property
    def world(self):return self.room.physical
    @property
    def market(self):return self.room.market
    @property
    def rules(self):return self.room.rules
    @property
    def commands(self):return self.room.commands
    @property
    def ledger(self):return self.room.interval_ledger
    @property
    def closed(self):return self.room.finished

    def _actor(self, actor):
        actor=self.aliases.get(actor,actor)
        if actor not in self.room.participants:raise ValueError('unknown registered participant')
        return actor

    def _start(self):
        if not self.room.started:self.room.start()

    def observe(self, actor='factory'):
        actor=self._actor(actor)
        world=self.room.world_snapshot(actor)
        return {'actor':actor,'public_world':{'step':world['step'],'time':world['time'],
                 'weather':world['weather'],'public_notices':world['public_notices']},
                'forecast':world['forecast'],'resources':world['resources'],
                'own_ledger':world['own_ledger'],'own_totals':world['own_totals']}

    def order(self, actor, side, hour, price, quantity):
        self._start()
        return self.room.submit(self._actor(actor),side,self.delivery_day,hour,price,quantity)

    def cancel(self, actor, order_id):
        self.room.cancel(self._actor(actor),order_id)

    def advance(self, **controls):
        if set(controls)-{'battery_mw','production_mode'}:
            raise ValueError('instructor scenario is fixed at creation; use registered production/storage controls')
        self._start()
        if 'battery_mw' in controls:
            self.room.set_battery_plan(self._actor('battery'),controls['battery_mw'])
        if 'production_mode' in controls:
            self.room.set_production_plan(self._actor('factory'),self.delivery_day,controls['production_mode'])
        self.room.advance_tick()
        return deepcopy(self.room.physical.rows[-1])

    def report(self):
        factory=self.aliases.get('factory'); own=self.room.world_snapshot(factory)
        return {'version':VERSION,'authority':'TrainingRoom','completed':self.room.finished,
                'delivery_day':self.delivery_day.isoformat(),'physical_steps':self.world.step,
                'target_delivery_points':len(self.world.day_rows(self.delivery_day)),
                'roster_count':len(self.room.roster),'cash_balance_yuan':sum(r['cash_balance_yuan'] for r in self.ledger),
                'clearing_pool_cash_yuan':sum(r['clearing_pool_cash_yuan'] for r in self.ledger),
                'factory_subject':factory,'factory_totals':own['own_totals'],'factory_production':own['production'],
                'unserved_mwh':sum(sum(r['unserved_mw'].values())*.25 for r in self.world.rows),
                'state':self.room.world_snapshot(organizer=True)['physical_state'],
                'note':'Synthetic DC dispatch and V6 volume difference with configured training price limits; D+2 requires chronological lead-in days.'}

    def export(self):
        room=self.room
        config={'rules':asdict(room.rules),'start_day':room.start_day.isoformat(),'seed':room.seed,
                'scenario_controls':dict(room.scenario_controls),
                'profile_snapshots':{key:dict(m.profile) for key,m in room.production.items()},
                'generation_snapshot':deepcopy(room.generation_snapshot),'roster_saved':roster_snapshot(room.roster),
                'roster_settings':deepcopy(room.roster_settings),'month_preset_snapshot':deepcopy(room.month_preset),
                'spot_rules_snapshot':deepcopy(room.spot_rules),'training_end_day':room.training_end_day.isoformat(),
                'horizon_days':room.horizon_days,'physical_options':dict(room.physical_options)}
        result = {'version':VERSION,'authority':'TrainingRoom','runtime_manifest':runtime_manifest(),'config':config,
                'commands':deepcopy(room.commands),'rows':plain_records(self.world.rows),'ledger':deepcopy(self.ledger),
                'digest':_digest(room),'summary':self.report()}
        return json.loads(json.dumps(result,allow_nan=False))

    @classmethod
    def replay(cls, record):
        if record.get('version')!=VERSION or record.get('authority')!='TrainingRoom' or record.get('runtime_manifest')!=runtime_manifest():
            raise ValueError('shared world replay requires the same engine and runtime')
        config=deepcopy(record['config']);config['rules']=MarketRules.from_dict(config['rules'])
        config['start_day']=date.fromisoformat(config['start_day']);config['training_end_day']=date.fromisoformat(config['training_end_day'])
        room=TrainingRoom(host_digest=token_hash('world-cli-organizer'),invite_digest=token_hash('world-cli-invite'),**config)
        session=cls(room=room)
        for c in record['commands']:
            kind=c['type']; day=date.fromisoformat(c['delivery_day']) if 'delivery_day' in c else None
            if kind=='start':room.start()
            elif kind=='join':room.assign_seat(c['seat_id'],c['name'],c['token_digest'],c['telemetry_mode'])
            elif kind=='submit':room.submit(c['seat_id'],c['side'],day,c['period'],c['price'],c['quantity_mwh'])
            elif kind=='cancel':room.cancel(c['seat_id'],c['order_id'])
            elif kind=='submit_batch':room.submit_batch(c['seat_id'],c['orders'])
            elif kind=='auction_submit':room.auction_submit(c['seat_id'],c['orders'])
            elif kind=='auction_cancel':room.auction_cancel(c['seat_id'],c['order_ids'])
            elif kind=='auction_clear':room.auction_clear(day)
            elif kind=='cancel_period':room.cancel_period(c['seat_id'],c['order_ids'])
            elif kind=='tick':room.advance_tick()
            elif kind=='advance':room.advance_day()
            elif kind=='ai_round':room.ai_round()
            elif kind=='production_plan':room.set_production_plan(c['seat_id'],day,c['mode'])
            elif kind=='generation_plan':room.set_generation_plan(c['seat_id'],day,c['available_fraction'])
            elif kind=='curtail':room.curtail(c['seat_id'],c['duration_points'],c['fraction'])
            elif kind=='battery_plan':room.set_battery_plan(c['seat_id'],c['power_mw'])
            else:raise ValueError('unknown shared-room command')
        if session.export()!=record:raise ValueError('shared world replay does not match recorded physics and cash')
        return session


def demo(seed=42, hedge_ratio=.8, scenario='normal'):
    if type(hedge_ratio) not in (int,float) or not 0<=hedge_ratio<=1:raise ValueError('invalid hedge ratio')
    session=WorldTrainingSession(seed,scenario=scenario,initial_contract_ratio=hedge_ratio)
    session._start()
    while not session.room.finished:session.room.advance_day()
    return session


def main():
    parser=argparse.ArgumentParser(description='Run the shared 1350-subject room authority offline')
    parser.add_argument('--seed',type=int,default=42)
    parser.add_argument('--scenario',choices=('normal','cloudy','outage','congested','tight','light_load'),default='normal')
    parser.add_argument('--hedge-ratio',type=float,default=.8)
    parser.add_argument('--output');parser.add_argument('--replay')
    args=parser.parse_args()
    if args.replay:
        session=WorldTrainingSession.replay(json.loads(Path(args.replay).read_text(encoding='utf-8')))
    else:session=demo(args.seed,args.hedge_ratio,args.scenario)
    record=session.export()
    if args.output:Path(args.output).write_text(json.dumps(record,ensure_ascii=False,allow_nan=False),encoding='utf-8')
    print(json.dumps(record['summary'],ensure_ascii=False,indent=2))

if __name__=='__main__':main()
