"""EXPERIMENT ONLY. Explicit day-start JSON shadow; never imported by arena."""
import json,hashlib,os
from datetime import date,timedelta
from dataclasses import asdict,fields
from copy import deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile
from arena import server
from arena.engine_version import ENGINE_FINGERPRINT,require_compatible
from arena.finished_checkpoint import encode,decode,ROOM_FIELDS,PHYSICAL_FIELDS,JsonCheckpointRecord
from arena.compact_records import CompactSequence,RecordRange,immutable_record
from arena.contract_book import SyntheticContractBook
from arena.core import Market
from arena.npc_arrivals import ArrivalQueue
from arena.npc_schedule import EnterpriseState
from arena.production import Curtailment
from arena.settlement import SettlementResult
from arena.training_clock import TrainingClock
from arena.request_receipts import restore as restore_receipt
from scripts.shadow_experiment.encoded_document import encode_document
from scripts.shadow_experiment.json_budget import BODY_BUDGET,WRAPPER_BUDGET,dumps_document,loads_document,read_document

SCHEMA='day-start-shadow-1'
ROOM_KNOWN=set('market preseason interval_ledger rules spot_rules start_day seed host_digest additional_host_digests invite_digest training_end_day horizon_days managed observed_snapshots last_ai_point scenario_controls roster_settings month_preset roster roster_summary participants physical_options generation_snapshot production generation_plans generation_weights generation_portfolios physical scenario seats opening_contract_counterparty _opening_contract_cache _contract_book _generation_factors_cache _contract_slots _contract_index_revision finalized_months _final_settlements settlement_adjustments monthly_adjustment_ledger settlement_policy settlements public_spot day_ahead_results commands ai_ordered current_point ai_rounds_today npc_arrival_cursor request_receipts started finished room_id record_decisions pending_decisions clock npc_enabled npc_states npc_arrival_queue npc_arrival_budgets _npc_cash _npc_cash_cursor _npc_company_ids _npc_public_belief_cache _npc_public_belief_version _public_delivery_weather _export_record_counts practice parent_room_id practice_room_id'.split())
PHYSICAL_KNOWN=set('seed start_day roster production fleet controls scale options price_bounds quantity_multiplier dt step cloud wind_factor cooling rows events _forecast_vintages _production_cache _hydro_projection_cache _day_rows _daily_tasks assets generator_state production_state batteries battery_plans lines _meter_totals _weather_projection_key _weather_projection_rows'.split())

def digest(value):return hashlib.sha256(json.dumps(encode(value),sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def config_digest(payload):return digest({k:v for k,v in payload.items() if k not in {'commands','day_ahead_results','clock','clock_cursor','pending_decisions'}})
MARKET_KNOWN=set('rules trading_day orders trades events _ids _trade_ids _sequence _actions _directions _orders_by_slot _positions _indexed_trades'.split())
MODEL_KNOWN=set('profile profile_id seed load_factor points_per_hour telemetry_mode plans recovery_targets curtailments'.split())
CLOCK_KNOWN=set('mode trading_seconds delivery_seconds_per_step preparation_seconds auto_continue phase trade_step remaining_seconds error running _anchor'.split())
def boundary(r):
 if (r.finished or not r.started or r.current_point!=40 or not r.uses_enterprise_arrivals or r.clock.mode!='manual' or r.clock.preparation_seconds or r.preseason['enabled'] or r.npc_arrival_cursor!=0 or r.npc_arrival_budgets):raise ValueError('unsupported shadow boundary')
 if set(vars(r.market))-MARKET_KNOWN or set(vars(r.clock))-CLOCK_KNOWN or any(set(vars(m))-MODEL_KNOWN for m in r.production.values()):raise ValueError('unclassified child state')
 q=r.npc_arrival_queue.export()
 if q['cursor']!=0 or q['sealed_through']!=-1 or q['last_key'] is not None or any(x['kind']!='attention' for x in q['pending']):raise ValueError('noninitial queue')
 if set(vars(r))-ROOM_KNOWN or set(vars(r.physical))-PHYSICAL_KNOWN:raise ValueError('unclassified state: '+str((set(vars(r))-ROOM_KNOWN,set(vars(r.physical))-PHYSICAL_KNOWN)))

def manifest(data):
 return {'npc_actors':sorted(data['npc']),'production_actors':sorted(data['production']),'bill_actors':sorted(data['bills']),'physical_rows':len(data['physical_rows']),'interval_rows':len(data['interval']),'events':len(data['market_events']),'bills':{k:len(v) for k,v in data['bills'].items()},'queue_pending':len(data['queue']['pending'])}

def write(r,archive,path):
 target=Path(path);authority=Path(archive)
 if target.resolve()==authority.resolve() or (target.exists() and target.samefile(authority)):raise ValueError('checkpoint target aliases authoritative archive')
 boundary(r);raw=read_document(archive,BODY_BUDGET);require_compatible(raw)
 if raw['commands']!=r.commands or raw['clock_cursor']!=r.clock_cursor():raise ValueError('not committed boundary')
 data={'room':{k:getattr(r,k) for k in ROOM_FIELDS},'physical':{k:getattr(r.physical,k) for k in PHYSICAL_FIELDS},
 'static_physical':digest([r.physical.assets,r.physical.lines,r.physical.fleet]),'queue':r.npc_arrival_queue.export(),
 'npc':{k:v.export() for k,v in r.npc_states.items()},'production':{k:{'plans':m.plans,'targets':m.recovery_targets,'curtailments':[asdict(x) for x in m.curtailments]} for k,m in r.production.items()},
 'opening_meta':r.contract_book.checkpoint_metadata(),'opening':list(r.contract_book.records),'market_events':r.market.events,
 'physical_rows':list(r.physical.rows),'interval':list(r.interval_ledger),'monthly':r.monthly_adjustment_ledger,
 'bills':{k:[asdict(x) for x in v] for k,v in r.settlements.items()},'adjustments':{k:list(v) for k,v in r.settlement_adjustments.items()},
 'final_bills':[[k,day,cutoff,asdict(packed.unpack())] for (k,day),(cutoff,packed) in r._final_settlements.items()],
 'clock':r.clock.export(),'spot':r.public_spot,'day_ahead':r.day_ahead_results}
 body={'schema':SCHEMA,'engine':ENGINE_FINGERPRINT,'prefix_count':len(raw['commands']),'prefix_hash':digest(raw['commands']),'config_hash':config_digest(raw),'cursor':r.clock_cursor(),'manifest':manifest(data),'prefix_outbox_ids':[x['id'] for x in raw['pending_decisions']],'data':data}
 encoded=encode_document(body,BODY_BUDGET)
 serialized=dumps_document({'sha256':hashlib.sha256(encoded).hexdigest(),'body':encoded.decode()},WRAPPER_BUDGET)
 # Each publication owns its temporary inode. A fixed .tmp name can alias the
 # destination/authority or collide with another writer before atomic replace.
 temporary=None
 try:
  with NamedTemporaryFile(mode='wb',dir=target.parent,prefix=target.name+'.',suffix='.tmp',delete=False) as stream:
   temporary=Path(stream.name)
   stream.write(serialized);stream.flush();os.fsync(stream.fileno())
  temporary.replace(target)
 finally:
  if temporary is not None:temporary.unlink(missing_ok=True)
 return body

def tail(r,c):
 k=c['type']
 if k=='tick':r.advance_tick()
 elif k=='advance':r.advance_day()
 elif k=='battery_plan':r.set_battery_plan(c['seat_id'],c['power_mw'])
 elif k=='generation_plan':r.set_generation_plan(c['seat_id'],date.fromisoformat(c['delivery_day']),c['available_fraction'])
 elif k=='production_plan':r.set_production_plan(c['seat_id'],date.fromisoformat(c['delivery_day']),c['mode'])
 elif k=='submit':r.submit(c['seat_id'],c['side'],date.fromisoformat(c['delivery_day']),c['period'],c['price'],c['quantity_mwh'])
 elif k=='request_receipt':restore_receipt(r,c)
 elif k=='arrivals':r.advance_arrivals(c['target'],c.get('before_tie'))
 else:raise ValueError('unsupported experimental tail command:'+k)

EXPECTED=set('room physical static_physical queue npc production opening_meta opening market_events physical_rows interval monthly bills adjustments final_bills spot day_ahead clock'.split())
def read(archive,checkpoint,directory,prefix_check=None):
 wrapper=read_document(checkpoint,WRAPPER_BUDGET)
 if not isinstance(wrapper,dict) or set(wrapper)!={'sha256','body'}:raise ValueError('unknown wrapper fields')
 if (type(wrapper['body']) is not str or type(wrapper['sha256']) is not str or len(wrapper['sha256'])!=64 or any(c not in '0123456789abcdef' for c in wrapper['sha256'])):raise ValueError('invalid wrapper field types')
 wire=wrapper['body'].encode()
 if hashlib.sha256(wire).hexdigest()!=wrapper['sha256']:raise ValueError('checkpoint checksum')
 body=decode(loads_document(wire,BODY_BUDGET))
 if not isinstance(body,dict) or set(body)!={'schema','engine','prefix_count','prefix_hash','config_hash','cursor','manifest','prefix_outbox_ids','data'}:raise ValueError('unknown header fields')
 k=body['prefix_count'];data=body['data']
 if not isinstance(data,dict):raise ValueError('invalid checkpoint data object')
 raw=read_document(archive,BODY_BUDGET);require_compatible(raw)
 if body['schema']!=SCHEMA or body['engine']!=ENGINE_FINGERPRINT or type(k)is not int or not 0<k<=len(raw['commands']) or body['prefix_hash']!=digest(raw['commands'][:k]) or body['config_hash']!=config_digest(raw) or set(data)!=EXPECTED:raise ValueError('checkpoint binding/state mismatch')
 if manifest(data)!=body['manifest']:raise ValueError('missing state population')
 r=server._room_from_archive(raw)
 r.managed=raw['managed'];r.room_id=Path(archive).stem;r.additional_host_digests=set(raw['additional_host_digests'])
 # Permission/receipt state NEVER comes from cache; only authoritative prefix.
 for c in raw['commands'][:k]:
  if c['type']=='join':r.assign_seat(c['seat_id'],c['name'],c['token_digest'],c['telemetry_mode'])
 if set(data['room'])!=set(ROOM_FIELDS) or set(data['physical'])!=set(PHYSICAL_FIELDS):raise ValueError('missing whitelist fields')
 for group in ('generator_state','production_state','batteries'):
  initial=getattr(r.physical,group);saved=data['physical'][group]
  if set(initial)!=set(saved) or any(set(initial[a])!=set(saved[a]) for a in initial):raise ValueError('missing stock state fields:'+group)
 for key in ROOM_FIELDS:setattr(r,key,data['room'][key])
 for key in PHYSICAL_FIELDS:setattr(r.physical,key,data['physical'][key])
 if digest([r.physical.assets,r.physical.lines,r.physical.fleet])!=data['static_physical']:raise ValueError('static assets differ')
 if set(data['production'])!=set(r.production):raise ValueError('missing production actor')
 for actor,d in data['production'].items():
  if set(d)!={'plans','targets','curtailments'}:raise ValueError('production schema mismatch')
  m=r.production[actor];m.plans=d['plans'];m.recovery_targets=d['targets'];m.curtailments=[Curtailment(**x) for x in d['curtailments']]
 r.npc_states={}
 for actor,d in data['npc'].items():
  if set(d)!={x.name for x in fields(EnterpriseState)}:raise ValueError('missing NPC state fields')
  if actor not in r.participants or d['actor_id']!=actor:raise ValueError('NPC actor mismatch')
  d['attempted_maturities']=set(d['attempted_maturities']);d['accepted_intents']={k:tuple(v) for k,v in d['accepted_intents'].items()};r.npc_states[actor]=EnterpriseState(**d)
 r.market=Market.replay(r.rules,r.start_day,data['market_events'])
 qdata=data['queue'];q=ArrivalQueue(r.seed,r.trading_day)
 for x in qdata['pending']:
  if x['actor_id'] not in r.participants:raise ValueError('queue actor mismatch')
  q.push(x['at'],x['event_id'],x['actor_id'],x['kind'],x['payload'])
 if q.export()!=qdata:raise ValueError('queue index/tie/seal mismatch')
 r.npc_arrival_queue=q;r.npc_arrival_budgets={}
 r._contract_book=SyntheticContractBook.from_opening_records(r.roster,data['opening_meta'],data['opening'])
 r.physical.rows=CompactSequence(cache_size=96);r.physical._day_rows={}
 for row in data['physical_rows']:
  step=len(r.physical.rows)
  if row['step']!=step or row['point']!=step%96 or row['day']!=(r.start_day+timedelta(days=step//96)).isoformat():raise ValueError('physical row sequence')
  r.physical.rows.append(JsonCheckpointRecord(row))
  if row['day'] not in r.physical._day_rows:r.physical._day_rows[row['day']]=RecordRange(r.physical.rows,step,step)
  r.physical._day_rows[row['day']].stop+=1
 r.interval_ledger=[immutable_record(row) for row in data['interval']]
 r.monthly_adjustment_ledger=[immutable_record(row) for row in data['monthly']]
 r.public_spot=data['spot'];r.day_ahead_results=data['day_ahead']
 r.settlements={}
 for actor,bills in data['bills'].items():
  if actor not in r.seats:raise ValueError('bill actor mismatch')
  seq=CompactSequence()
  for b in bills:
   if b['agent_id']!=actor:raise ValueError('bill owner mismatch')
   seq.append(JsonCheckpointRecord(SettlementResult(**b)))
  r.settlements[actor]=seq
 if set(r.settlements)!=set(r.seats):raise ValueError('missing bills actor')
 r.settlement_adjustments={}
 for actor,rows in data['adjustments'].items():
  seq=CompactSequence()
  for row in rows:seq.append_packed(row)
  r.settlement_adjustments[actor]=seq
 r._final_settlements={(actor,day):(cutoff,JsonCheckpointRecord(SettlementResult(**bill))) for actor,day,cutoff,bill in data['final_bills']}
 # These histories are already immutable: physical/bill JSON records and
 # adjustment PackedValues freeze on decode; plain ledgers were frozen above.
 # Derive local append-only watermarks, never trust serialized counters. Without
 # them the first tail export decodes and repacks the entire committed prefix.
 r._export_record_counts={'physical':len(r.physical.rows),'interval':len(r.interval_ledger),
  'monthly':len(r.monthly_adjustment_ledger),
  **{'settlements:'+actor:len(rows) for actor,rows in r.settlements.items()},
  **{'adjustments:'+actor:len(rows) for actor,rows in r.settlement_adjustments.items()}}
 if r.clock_cursor()!=body['cursor'] or r.physical.step!=len(r.physical.rows) or len(r.interval_ledger)!=r.physical.step:raise ValueError('economic cursor mismatch')
 r.sync_clock();expected=(r.clock.phase,r.clock.trade_step);r.clock=TrainingClock.restore(data['clock'])
 if (r.clock.phase,r.clock.trade_step)!=expected:raise ValueError('prefix clock mismatch')
 boundary(r);r.commands=deepcopy(raw['commands'][:k]);r.request_receipts={}
 for c in r.commands:
  if c['type']=='request_receipt':restore_receipt(r,c,historical=True)
 if prefix_check is not None:prefix_check(r)
 for c in raw['commands'][k:]:tail(r,c);server._prepare_export_records(r)
 if r.commands!=raw['commands'] or r.clock_cursor()!=raw['clock_cursor'] or r.day_ahead_results!=raw['day_ahead_results']:raise ValueError('tail differs')
 r.sync_clock();expected=(r.clock.phase,r.clock.trade_step);r.clock=TrainingClock.restore(raw['clock'])
 if (r.clock.phase,r.clock.trade_step)!=expected:raise ValueError('clock mismatch')
 r.pending_decisions=deepcopy(raw['pending_decisions']);r.room_id=Path(archive).stem;r.managed=raw['managed'];r.additional_host_digests=set(raw['additional_host_digests'])
 server._index_room_decisions(r.room_id,r,Path(directory))
 # Match normal load_room's post-replay service contract.  The archive, not
 # the derived checkpoint, remains authoritative for practice relationships.
 r.practice=raw.get('practice',False)
 r.parent_room_id=raw.get('parent_room_id')
 r.practice_room_id=raw.get('practice_room_id')
 r.record_decisions=True
 return r
