"""Opt-in derived weather identities: equivalence without a new publishing model."""
from copy import deepcopy
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json,os,subprocess,sys,unittest
from arena import server
from arena.room import TrainingRoom
from arena.management import Management
from arena.public_forecast import delivery_forecast
from arena.npc_beliefs import public_beliefs
from arena.npc_controller import _declaration,assess_delivery_plan
from arena.npc_schedule import profile_for_room
from arena.decision_data import DecisionStore
from arena.weather_publication import OPTION,references
from tests.test_period_consistency import room_for
from scripts.hydro_budget_acceptance import HYDRO,RETAILER,RID,START,capture,water_check
from scripts.check_long_enterprise import digest,plain,check_intervals
from scripts.check_retail_adjustments import verify_projection
from collections import Counter


def make_room(mode='cost_plus',protocol=OPTION,native=False):
    old=room_for(mode);options={**old.physical_options,'npc_enabled':native}
    if protocol is not None:options['weather_forecast_protocol']=protocol
    r=TrainingRoom(old.rules,START,old.seed,old.host_digest,old.invite_digest,
        scenario_controls=old.scenario_controls,generation_snapshot=deepcopy(old.generation_snapshot),
        roster_saved=[asdict(p) for p in old.roster],roster_settings=old.roster_settings,
        training_end_day=old.training_end_day,physical_options=options,clock_options={'mode':'manual'})
    r.room_id=RID;r.record_decisions=True
    return r


def economic_state(r):
    # Only the newly introduced envelope is excluded from published DA metadata.
    def numeric(value):
        if isinstance(value,dict):return {k:numeric(v) for k,v in value.items() if k!='publication'}
        if isinstance(value,list):return [numeric(v) for v in value]
        return value
    return {'physics':digest(r.physical.rows),'ledger':digest(r.interval_ledger),
        'orders':digest(r.market.orders.values()),'trades':digest(r.market.trades),'events':digest(r.market.events),
        'contracts':digest([r.contract_book.records,r.contract_book.manifest]),
        'bills':digest([a,b] for a in sorted(r.settlements) for b in r.settlements[a]),
        'adjustments':digest([a,b] for a in sorted(r.settlement_adjustments) for b in r.settlement_adjustments[a]),
        'monthly':digest(r.monthly_adjustment_ledger),
        'inventory':digest([r.physical.generator_state,r.physical.production_state,r.physical.batteries]),
        'published_numeric':digest([numeric(r.day_ahead_results)]),'public_spot':digest(r.public_spot),
        'retail':digest(verify_projection(r))}


class WeatherPublicationTests(unittest.TestCase):
    def test_missing_configuration_on_legacy_adapter_stays_disabled(self):
        from types import SimpleNamespace
        from arena.weather_publication import enabled,bind_batch,rolling_diagnostic
        legacy=SimpleNamespace();forecast={'issued_step':0,'kind':'legacy','points':[]}
        self.assertFalse(enabled(legacy))
        self.assertIs(bind_batch(legacy,START,forecast),forecast)
        self.assertIs(rolling_diagnostic(legacy,forecast),forecast)
        with self.assertRaisesRegex(ValueError,'unsupported'):
            enabled(SimpleNamespace(physical_options={'weather_forecast_protocol':'unknown-v9'}))

    def test_opt_in_has_stable_detached_immutable_public_batch_identity(self):
        r=make_room();r.start();day=r.earliest_delivery
        first=delivery_forecast(r,day)
        self.assertEqual(first['publication']['protocol_version'],1)
        self.assertEqual(first['publication']['source'],'simulation')
        self.assertEqual(r.world_snapshot()['forecast']['publication']['status'],'not_applicable')
        self.assertNotIn('publication_id',r.world_snapshot()['forecast']['publication'])
        again=delivery_forecast(r,day);self.assertEqual(first,again)
        delivery_forecast(r,day+timedelta(days=1))
        self.assertEqual(first,delivery_forecast(r,day))
        first['points'][0]['solar_factor']=999;first['publication']['units']['solar_factor']='bad'
        self.assertEqual(again,delivery_forecast(r,day))

    def test_legacy_absence_unknown_version_missing_window_and_baseline_are_explicit(self):
        legacy=make_room(protocol=None);legacy.start()
        self.assertNotIn('publication',delivery_forecast(legacy,legacy.earliest_delivery))
        with self.assertRaisesRegex(ValueError,'unsupported'):make_room(protocol='future-v9')
        r=make_room();r.start();missing=delivery_forecast(r,START+timedelta(days=32))
        self.assertEqual(missing['publication']['status'],'unavailable')
        self.assertEqual(missing['points'],[]);self.assertNotIn('publication_id',missing['publication'])
        current=delivery_forecast(r,r.earliest_delivery);baseline=r.day_ahead_results[str(START)]['weather_reference']
        invalid=deepcopy(baseline);invalid.pop('publication')
        with self.assertRaisesRegex(ValueError,'versioned baseline'):references(current,invalid)
        invalid=deepcopy(baseline);invalid['points'][0]['wind_factor']+=.1
        with self.assertRaisesRegex(ValueError,'identity mismatch'):references(current,invalid)
        invalid=deepcopy(current);invalid['publication'].pop('protocol_version')
        with self.assertRaisesRegex(ValueError,'version'):references(invalid,baseline)

    def test_same_published_batch_different_future_actual_does_not_change_current_choice(self):
        r=make_room();r.start();other=deepcopy(r);other.physical.options['scenario']='cloudy';day=r.earliest_delivery
        proposals=[]
        for room in (r,other):
            with patch.object(room.physical,'_rng',side_effect=AssertionError('future draw')),patch.object(room.physical,'propose',side_effect=AssertionError('future actual')):
                proposals.append((_declaration(room,'vpp_001',day,12,profile_for_room(room,'vpp_001'),100),delivery_forecast(room,day)))
        self.assertEqual(proposals[0],proposals[1])
        r.advance_tick();other.advance_tick()
        self.assertNotEqual(r.physical.rows[-1]['generation_bounds']['gen_solar_001'][1],other.physical.rows[-1]['generation_bounds']['gen_solar_001'][1])

    def test_reads_append_no_commands_evidence_or_archive_and_old_fingerprint_stays_closed(self):
        r=make_room();r.start()
        with TemporaryDirectory() as td:
            p=Path(td);server.save_room(RID,r,directory=p)
            archive=p/(RID+'.json');original=archive.read_bytes();commands=deepcopy(r.commands)
            originals=digest(DecisionStore(p/'decisions.sqlite3').iter_decisions(RID));pending=deepcopy(r.pending_decisions)
            for _ in range(3):delivery_forecast(r,r.earliest_delivery);public_beliefs(r,r.earliest_delivery)
            self.assertEqual(original,archive.read_bytes());self.assertEqual(commands,r.commands);self.assertEqual(pending,r.pending_decisions)
            self.assertEqual(originals,digest(DecisionStore(p/'decisions.sqlite3').iter_decisions(RID)))
            invalid=json.loads(original);invalid['engine_fingerprint']='original-engine-kept-separately';archive.write_text(json.dumps(invalid))
            with self.assertRaisesRegex(ValueError,'different engine'):server.load_room(RID,directory=p,management=Management(p/'management.json'))

    def test_legacy_and_protocol_quotes_trades_delivery_accounts_and_replay_both_contracts(self):
        with TemporaryDirectory() as td:
            root=Path(os.environ.get('WEATHER_PUBLICATION_OUTPUT',td));root.mkdir(parents=True,exist_ok=True);reports=[]
            for mode in ('cost_plus','fixed_price'):
                expected=None
                for protocol in (None,OPTION):
                    out=root/mode/('legacy' if protocol is None else 'v1');data=out/'data';out.mkdir(parents=True,exist_ok=True)
                    r=make_room(mode,protocol,native=True);r.start();day=r.earliest_delivery
                    r.set_battery_plan('vpp_001',-min(1.,r.physical.batteries['vpp_001']['power_mw']))
                    proposal_rows=[]
                    for actor,hour,other in ((HYDRO,0,RETAILER),('vpp_001',12,'gen_thermal_001')):
                        assessment={};proposal=_declaration(r,actor,day,hour,profile_for_room(r,actor),100,assessment=assessment)
                        self.assertIsNotNone(proposal);proposal_rows.append(plain({'proposal':proposal,'observation':assessment['observation'],'choice':assessment['choice']}))
                        assess_delivery_plan(r,actor,day,profile_for_room(r,actor),100)
                        if proposal['side']=='sell':
                            r.submit(actor,'sell',day,hour,proposal['price'],proposal['quantity_mwh']);r.submit(other,'buy',day,hour,proposal['price'],proposal['quantity_mwh'])
                        else:
                            r.submit(other,'sell',day,hour,proposal['price'],proposal['quantity_mwh']);r.submit(actor,'buy',day,hour,proposal['price'],proposal['quantity_mwh'])
                    manual_ids={x['id'] for x in r.pending_decisions if x['kind']=='enterprise_assessment'}
                    self.assertEqual(len(manual_ids),2)
                    current=delivery_forecast(r,day);r.advance_day();server.save_room(RID,r,directory=data)
                    before=capture(r,data);saved=(data/(RID+'.json')).read_bytes()
                    r=server.load_room(RID,directory=data,management=Management(data/'management.json'))
                    self.assertEqual(before,capture(r,data));self.assertEqual(saved,(data/(RID+'.json')).read_bytes())
                    historical=delivery_forecast(r,day)
                    self.assertNotEqual(current['issued_step'],historical['issued_step'])
                    while not r.finished:r.advance_day()
                    check_intervals(r,0,Counter());water_check(r);verify_projection(r)
                    server.save_room(RID,r,directory=data);state=economic_state(r)
                    if expected:self.assertEqual(expected,{'proposals':proposal_rows,'economics':state})
                    else:expected={'proposals':proposal_rows,'economics':state}
                    originals=list(DecisionStore(data/'decisions.sqlite3').iter_decisions(RID))
                    all_history=[x for x in originals if x['kind']=='enterprise_assessment']
                    history=[x for x in all_history if x['id'] in manual_ids]
                    native_history=[x for x in all_history if x['id'] not in manual_ids]
                    self.assertEqual(len(history),2);self.assertTrue(native_history)
                    if protocol:
                        self.assertTrue(all(x['policy']['weather_publications']['forecast_publication_id']==current['publication']['publication_id'] for x in history))
                        self.assertTrue(all('weather_publications' in x['policy'] for x in native_history))
                    else:self.assertTrue(all('weather_publications' not in x['policy'] for x in history))
                    final=capture(r,data);replay=out/'fresh-replay.json'
                    subprocess.run([sys.executable,'scripts/hydro_budget_acceptance.py','--replay',str(data),'--report',str(replay)],check=True)
                    self.assertEqual(final,json.loads(replay.read_text()))
                    from arena.finished_checkpoint import write_finished,read_finished
                    archive=data/(RID+'.json');payload=json.loads(archive.read_text())
                    self.assertTrue(write_finished(r,archive))
                    cached=read_finished(server._room_from_archive(payload),archive,payload)
                    self.assertEqual(r.day_ahead_results,cached.day_ahead_results)
                    self.assertEqual({k:v.export() for k,v in r.npc_states.items()},{k:v.export() for k,v in cached.npc_states.items()})
                    report={'mode':mode,'protocol':protocol,'proposals':proposal_rows,'economics':state,'initial_publication':current.get('publication'),'historical_decisions':history,'native_decisions':native_history,'final':final,'fresh_replay_equal':True,'finished_cache_references_equal':True,'subjects':len(r.roster),'points':r.physical.step}
                    (out/'report.json').write_text(json.dumps(report,indent=2));reports.append({'mode':mode,'protocol':protocol,'fresh_replay_equal':True,'economics':state})
            (root/'summary.json').write_text(json.dumps(reports,indent=2))
