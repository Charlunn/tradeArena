"""Only configurable synthetic temperatures; no fitted industry coefficients."""
from copy import deepcopy
from dataclasses import asdict,replace
from datetime import date,timedelta
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json,os,subprocess,sys,unittest
from arena.config import load_rules_for_date
from arena.room import TrainingRoom,token_hash
from arena.roster import make_roster
from arena import server
from arena.management import Management
from arena.decision_data import DecisionStore
from io import BytesIO
from zipfile import ZipFile
from arena.npc_controller import _declaration
from arena.npc_schedule import profile_for_room
from scripts.check_long_enterprise import digest,audit_fixture
from scripts.check_retail_adjustments import verify_projection
from arena.data_center_cooling import public_options

CLIENT='load_data_center_008';OTHER='load_food_processing_010';OWNER='retailer_033';RID='cooltrain001'
START=date(2026,10,29);END=date(2026,11,1);N=384


def config(predicted=20.,actual=20.):
    return {'enabled':True,'protocol_version':1,'source':'training_assumption','client_id':CLIENT,
        'units':{'temperature':'degC','power':'MW','response':'MW/degC'},
        'reference_celsius':20.,'reference_cooling_mw':.01,'response_mw_per_celsius':.004,'max_cooling_mw':.08,
        'forecast_batches':[{'issued_step':0,'target_start_step':0,'celsius':[predicted]*N}],
        'actual_celsius':[actual]*N}


def room(mode='cost_plus',cooling=None,native=False):
    rows={p.id:p for p in make_roster()};roster=[rows['gen_'+k+'_001'] for k in ('solar','wind','hydro','thermal')]
    roster += [replace(rows[c],kind='retail_customer',side='none',claimable=False,retailer_id=OWNER) for c in (CLIENT,OTHER)]
    roster += [replace(rows[OWNER],client_ids=(CLIENT,OTHER))]
    options={'npc_enabled':native,'npc_arrivals':True,'npc_policy':'enterprise-reconstruction-v1','npc_production_plans':True,
             'retail_contract':{'mode':mode,'rate_yuan_per_mwh':5. if mode=='cost_plus' else 260.}}
    if cooling is not None:options['data_center_cooling']=cooling
    r=TrainingRoom(replace(load_rules_for_date(START),initial_user_contract_ratio=0.),START,73,token_hash('virtual-host'),token_hash('virtual-invite'),
        training_end_day=END,roster_saved=[asdict(p) for p in roster],roster_settings={'generation_scale':1,'industry_base_load_factor':.07},
        clock_options={'mode':'manual'},physical_options=options)
    r.room_id=RID;r.record_decisions=True;return r


def verify_retail(r):
    # Existing independent oracle uses fixture-owner globals; bind them to the
    # actual pre-existing retailer without changing any conservation assertion.
    from scripts import check_retail_adjustments as check,retail_adjustment_fixture as fixture
    with patch.object(check,'RETAILER',OWNER),patch.object(fixture,'RETAILER',OWNER):
        return check.verify_projection(r)


def state(r):
    return {k:digest(v) for k,v in {'commands':r.commands,'orders':r.market.orders.values(),'trades':r.market.trades,
        'physical':r.physical.rows,'ledger':r.interval_ledger,'bills':([a,b] for a,rows in sorted(r.settlements.items()) for b in rows),
        'adjustments':([a,b] for a,rows in sorted(r.settlement_adjustments.items()) for b in rows),'monthly':r.monthly_adjustment_ledger,
        'stocks':[r.physical.production_state,r.physical.generator_state,r.physical.batteries,r.clock_cursor()],
        'npc':[[a,s.export()] for a,s in sorted(r.npc_states.items())],'queue':[r.npc_arrival_queue.export()]}.items()}


class DataCenterCoolingTests(unittest.TestCase):
    def test_disabled_default_is_exact_and_raw_input_is_detached(self):
        a=room();b=room(cooling={'enabled':False});a.start();b.start()
        for _ in range(3):a.advance_tick();b.advance_tick()
        self.assertEqual(state(a),state(b));self.assertNotIn('data_center_cooling',a.physical.rows[-1])
        raw=config();r=room(cooling=raw);raw['forecast_batches'][0]['celsius'][0]=99.
        self.assertEqual(r.physical.cooling.forecast(0)['temperature_celsius'],20.)

    def test_missing_invalid_units_scope_and_nonfinite_are_rejected(self):
        for mutate in [lambda c:c.pop('actual_celsius'),lambda c:c['actual_celsius'].pop(),lambda c:c['forecast_batches'].clear(),
            lambda c:c['forecast_batches'][0].update(issued_step=1),lambda c:c.update(client_id=OTHER),
            lambda c:c.update(source='measured'),lambda c:c.update(protocol_version=True),lambda c:c.update(enabled=0),lambda c:c['units'].update(power='kW'),
            lambda c:c.update(response_mw_per_celsius=-1.),lambda c:c.update(max_cooling_mw=float('nan')),
            lambda c:c.update(reference_cooling_mw=1.),lambda c:c['actual_celsius'].__setitem__(20,None)]:
            c=config();mutate(c)
            with self.subTest(config=c.keys()),self.assertRaises(ValueError):room(cooling=c)

    def test_publication_time_boundary_caps_and_future_actual_isolation(self):
        c=config();c['forecast_batches'].append({'issued_step':41,'target_start_step':192,'celsius':[40.]*96})
        a=room(cooling=c);other=deepcopy(c);other['actual_celsius'][192:]=[55.]*(N-192);other['forecast_batches'][1]['issued_step']=80;b=room(cooling=other)
        for r in (a,b):r.start()
        target=START+timedelta(days=2)
        def quote(r):
            assessment={}
            with patch.object(r.physical.cooling,'actual',side_effect=AssertionError('future temperature')):
                proposal=_declaration(r,OWNER,target,12,profile_for_room(r,OWNER),100,assessment=assessment)
            return proposal,assessment
        self.assertEqual(quote(a),quote(b));old=a.physical.forecast_factory_points(CLIENT,target,12)
        a.advance_tick();b.advance_tick();self.assertEqual(digest(a.physical.rows),digest(b.physical.rows))
        new=a.physical.forecast_factory_points(CLIENT,target,12)
        self.assertGreater(quote(a)[0]['quantity_mwh'],quote(b)[0]['quantity_mwh'])
        self.assertLess(fsum(x['grid_mwh'] for x in old),fsum(x['grid_mwh'] for x in new))
        self.assertEqual(a.physical.cooling.power(-100.),0.);self.assertEqual(a.physical.cooling.power(100.),.08)
        public=public_options(a.physical_options,41)['data_center_cooling']
        self.assertNotIn('actual_celsius',public);self.assertEqual(len(public['forecast_batches']),2)
        self.assertEqual(len(public_options(a.physical_options,40)['data_center_cooling']['forecast_batches']),1)

    def test_temperature_changes_proxy_procurement_not_it_or_other_client(self):
        results=[]
        for temp in (20.,35.):
            r=room(cooling=config(predicted=temp));r.start();target=r.earliest_delivery;assessment={}
            before=digest(r.physical.rows)
            proposal=_declaration(r,OWNER,target,12,profile_for_room(r,OWNER),100,assessment=assessment)
            self.assertIsNotNone(proposal);self.assertEqual(before,digest(r.physical.rows))
            points=r.physical.forecast_factory_points(CLIENT,target,12)
            results.append((proposal,points,r.physical.forecast_factory_points(OTHER,target,12)))
            r.submit('gen_thermal_001','sell',target,12,proposal['price'],proposal['quantity_mwh'])
            r.submit(OWNER,'buy',target,12,proposal['price'],proposal['quantity_mwh'])
            self.assertGreater(len(r.market.trades),0)
        self.assertGreater(results[1][0]['quantity_mwh'],results[0][0]['quantity_mwh'])
        self.assertEqual([p['it_mwh'] for p in results[0][1]],[p['it_mwh'] for p in results[1][1]])
        self.assertEqual(results[0][2],results[1][2])

    def test_actual_components_do_not_create_work_and_metered_once(self):
        r=room(cooling=config(actual=35.));r.start()
        for row in r.physical.rows:
            c=row['data_center_cooling'][CLIENT]
            self.assertEqual(c['temperature_celsius'],35.)
            self.assertAlmostEqual(c['served_total_mwh'],c['it_served_mwh']+c['cooling_served_mwh'],places=12)
            self.assertLessEqual(row['produced_units'][CLIENT],c['it_served_mwh']+1e-12)
            self.assertAlmostEqual(sum(row['meters_mwh'].values()),0.,places=7)
            self.assertEqual(r.physical.account_meter(row,r.participants[OWNER]),sum(row['meters_mwh'][x] for x in (CLIENT,OTHER)))
            self.assertNotIn('cooling:'+CLIENT,row['meters_mwh'])
        m=r.production[CLIENT];self.assertEqual(m.hourly_parts(START,'normal'),m.hourly_parts(START,'avoid_peak'))
        self.assertAlmostEqual(r.physical.production_state[CLIENT]['task_units'],24*(m.profile['rated_mw']*m.load_factor-.01))

    def test_zero_auxiliary_degenerates_and_configuration_is_immutable(self):
        c=config();c.update(reference_cooling_mw=0.,response_mw_per_celsius=0.,max_cooling_mw=0.)
        a=room();b=room(cooling=c)
        for r in (a,b):r.start()
        self.assertEqual(state(a),state(b))
        with self.assertRaises(TypeError):b.physical_options['data_center_cooling']['actual_celsius'][0]=99.
        self.assertEqual(a._forecast(OWNER,a.earliest_delivery,12),b._forecast(OWNER,b.earliest_delivery,12))

    def test_private_archive_keeps_inputs_but_exports_hide_future_and_preserve_audit_refs(self):
        c=config();c['forecast_batches'].append({'issued_step':80,'target_start_step':192,'celsius':[40.]*96})
        r=room(cooling=c,native=True);r.start()
        with TemporaryDirectory() as td:
            path=Path(td);server.save_room(RID,r,directory=path)
            archive=json.loads((path/(RID+'.json')).read_text())
            self.assertEqual(len(archive['physical_options']['data_center_cooling']['actual_celsius']),N)
            visible=r.export('virtual-host')['physical_options']['data_center_cooling']
            self.assertNotIn('actual_celsius',visible);self.assertEqual(len(visible['forecast_batches']),1)
            with patch.object(server,'ROOM_DATA',path):
                output=BytesIO();server.write_training_archive(RID,r,output)
            with ZipFile(BytesIO(output.getvalue())) as z:
                published=json.loads(z.read('configuration.json'))['physical_options']['data_center_cooling']
                self.assertNotIn('actual_celsius',published);self.assertEqual(len(published['forecast_batches']),1)
            from arena.npc_controller import assess_delivery_plan
            assess_delivery_plan(r,OWNER,r.earliest_delivery,profile_for_room(r,OWNER),100)
            record=r.pending_decisions[-1];self.assertIn('temperature_cooling',record['policy'])
            self.assertNotIn('actual_celsius',json.dumps(record));self.assertEqual(record['policy']['temperature_cooling']['publication_ids'],r.physical.cooling.references(r.earliest_delivery)['publication_ids'])

    def test_shortage_and_telemetry_keep_cooling_separate_from_output(self):
        r=room(cooling=config(actual=35.));r.start();r.production[CLIENT].telemetry_mode='iot'
        t=r._telemetry(CLIENT);rows=r.physical.day_rows(r.trading_day)
        self.assertEqual(t['observed_gross_mwh'],round(fsum(p['data_center_cooling'][CLIENT]['served_total_mwh'] for p in rows),3))
        self.assertEqual(t['observed_cooling_mwh'],round(fsum(p['data_center_cooling'][CLIENT]['cooling_served_mwh'] for p in rows),3))
        for a in r.physical.assets.values():
            if a['kind'] in {'thermal','hydro','solar','wind','external'}:a['capacity_mw']=0.
        before=deepcopy(r.physical.production_state)
        row,proposed=r.physical.propose(r.trading_day,r.current_point,r.generation_plans)
        c=row['data_center_cooling'][CLIENT]
        self.assertGreater(c['unserved_total_mwh'],0.);self.assertGreater(c['cooling_shed_mwh'],0.)
        self.assertEqual(before,r.physical.production_state)
        self.assertAlmostEqual(proposed['production'][CLIENT]['task_units'],proposed['production'][CLIENT]['produced_units']+proposed['production'][CLIENT]['remaining_units'],places=10)
        self.assertAlmostEqual(sum(row['meters_mwh'].values()),0.,places=7)

    def test_existing_admin_http_route_keeps_permissions_and_hides_future(self):
        from http.server import ThreadingHTTPServer
        from threading import Thread
        from urllib.request import Request,urlopen
        from urllib.error import HTTPError
        with TemporaryDirectory() as td:
            path=Path(td)
            with patch.object(server,'MANAGEMENT',Management(path/'management.json')),patch.object(server,'ROOM_DATA',path/'rooms'),patch.object(server,'ROOMS',{}):
                http=ThreadingHTTPServer(('127.0.0.1',0),server.ArenaHandler);thread=Thread(target=http.serve_forever,daemon=True);thread.start()
                def request(url,body=None,token=None):
                    req=Request('http://127.0.0.1:'+str(http.server_port)+url,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
                    try:
                        with urlopen(req,timeout=60) as response:return response.status,json.load(response)
                    except HTTPError as response:return response.code,json.load(response)
                try:
                    status,created=request('/api/manage/bootstrap',{'username':'teacher','password':'Synthetic-Only-2026','name':'Teacher'});self.assertEqual(status,201);token=created['token']
                    status,_=request('/api/manage/member',{'username':'member','password':'Synthetic-Only-2026','name':'Member'},token);self.assertEqual(status,201)
                    _,member=request('/api/manage/login',{'username':'member','password':'Synthetic-Only-2026'})
                    body={'start_day':START.isoformat(),'training_end_day':END.isoformat(),'seed':73,'clock':{'mode':'manual'},'physical_options':{'npc_enabled':False,'data_center_cooling':config()}}
                    self.assertEqual(request('/api/manage/room',body,member['token'])[0],403);self.assertEqual(server.ROOMS,{})
                    bad=deepcopy(body);bad['physical_options']['data_center_cooling']['actual_celsius'].pop()
                    self.assertEqual(request('/api/manage/room',bad,token)[0],400);self.assertEqual(server.ROOMS,{})
                    status,data=request('/api/manage/room',body,token);self.assertEqual(status,201,data)
                    rid=data['room']['id'];self.assertIsNotNone(server.ROOMS[rid].physical.cooling)
                    status,view=request('/api/world/rooms/'+rid+'?view=organizer',token=token);self.assertEqual(status,200,view);self.assertNotIn('actual_celsius',json.dumps(view))
                finally:http.shutdown();http.server_close();thread.join()

    def test_corrupt_missing_actual_fails_before_physical_commit(self):
        r=room(cooling=config());r.start();before=state(r);r.physical.cooling._actual=r.physical.cooling._actual[:r.physical.step]
        with self.assertRaisesRegex(ValueError,'missing'):r.physical.propose(r.trading_day,r.current_point,r.generation_plans)
        self.assertEqual(before,state(r))

    def test_http_private_candidate_failure_and_committed_temperature_sequence(self):
        from http.server import ThreadingHTTPServer
        from threading import Thread
        from urllib.request import Request,urlopen
        from urllib.error import HTTPError
        with TemporaryDirectory() as td:
            path=Path(td);manager=Management(path/'management.json');data=manager.read();data['room_id']=RID
            for user,role in [('teacher','super_admin'),('member','member')]:manager.create_account(data,user,'Synthetic-Only-2026',user,role,'assigned')
            data['accounts']['member'].update(room_id=RID,seat_id=OWNER);manager.save(data)
            c=config();c['actual_celsius'][41]=35.;r=room(cooling=c);r.managed=True
            r.host_digest=token_hash(manager.room_token(data,RID,'teacher'))
            r.assign_seat(OWNER,'member',token_hash(manager.room_token(data,RID,'member')));r.start()
            with patch.object(server,'MANAGEMENT',manager),patch.object(server,'ROOM_DATA',path/'rooms'),patch.object(server,'ROOMS',{RID:r}):
                server.save_room(RID,r);http=ThreadingHTTPServer(('127.0.0.1',0),server.ArenaHandler);thread=Thread(target=http.serve_forever,daemon=True);thread.start()
                def request(url,body=None,token=None):
                    req=Request('http://127.0.0.1:'+str(http.server_port)+url,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
                    try:
                        with urlopen(req,timeout=30) as response:return response.status,json.load(response)
                    except HTTPError as response:return response.code,json.load(response)
                try:
                    _,teacher=request('/api/manage/login',{'username':'teacher','password':'Synthetic-Only-2026'})
                    _,member=request('/api/manage/login',{'username':'member','password':'Synthetic-Only-2026'})
                    endpoint='/api/world/rooms/'+RID
                    status,view=request(endpoint+'?view=enterprise',token=member['token']);self.assertEqual(status,200,view);self.assertNotIn('actual_celsius',json.dumps(view))
                    self.assertEqual(view['own']['resources']['temperature_cooling']['last_committed']['temperature_celsius'],20.)
                    body={'steps':1,'revision':view['room']['revision'],'expected_cursor':view['room']['clock_cursor']};before=state(r)
                    with patch.object(server,'save_room',side_effect=OSError('isolated cooling prepublication failure')):
                        self.assertEqual(request(endpoint+'/advance?view=organizer',body,teacher['token'])[0],503)
                    self.assertEqual(state(server.ROOMS[RID]),before)
                    for expected in (20.,35.):
                        status,view=request(endpoint+'/advance?view=organizer',body,teacher['token']);self.assertEqual(status,200,view)
                        current=server.ROOMS[RID];self.assertIs(current.physical.cooling.world,current.physical)
                        self.assertEqual(current.physical.rows[-1]['data_center_cooling'][CLIENT]['temperature_celsius'],expected)
                        body={'steps':1,'revision':view['room']['revision'],'expected_cursor':view['room']['clock_cursor']}
                finally:http.shutdown();http.server_close();thread.join()

    def test_both_contracts_forecast_error_restore_and_fresh_replay(self):
        with TemporaryDirectory() as td:
            root=Path(os.environ.get('COOLING_OUTPUT',td));root.mkdir(parents=True,exist_ok=True)
            for mode in ('cost_plus','fixed_price'):
                data=root/mode;data.mkdir();r=room(mode,config(predicted=35.,actual=20.),native=True);r.start()
                while r.physical.step<136:r.advance_tick()
                server.save_room(RID,r,directory=data);before=state(r);audit_before=list(DecisionStore(data/'decisions.sqlite3').iter_decisions(RID));bills={a:list(v) for a,v in r.settlements.items()};raw=(data/(RID+'.json')).read_bytes()
                r=server.load_room(RID,directory=data,management=Management(data/'management.json'))
                self.assertEqual(before,state(r));self.assertEqual(audit_before,list(DecisionStore(data/'decisions.sqlite3').iter_decisions(RID)));self.assertEqual(raw,(data/(RID+'.json')).read_bytes())
                while not r.finished:r.advance_tick()
                self.assertTrue(r.market.trades);bridge=verify_retail(r)
                for row in r.interval_ledger:self.assertAlmostEqual(row['account_cash_yuan']+row['clearing_pool_cash_yuan'],0.,places=6)
                self.assertEqual(len(r.physical.rows),N)
                self.assertTrue(all(p['data_center_cooling'][CLIENT]['temperature_celsius']==20. for p in r.physical.rows))
                self.assertGreater(r.physical.forecast_factory_points(CLIENT,START+timedelta(days=2),12)[0]['cooling_mwh'],r.physical.rows[240]['data_center_cooling'][CLIENT]['cooling_demand_mwh'])
                server.save_room(RID,r,directory=data)
                expected=state(r);final_audit=list(DecisionStore(data/'decisions.sqlite3').iter_decisions(RID));self.assertEqual(audit_before,final_audit[:len(audit_before)]);
                for actor,prefix in bills.items():self.assertEqual(prefix,list(r.settlements[actor])[:len(prefix)])
                (data/'expected.json').write_text(json.dumps(expected));(data/'expected-audit.json').write_text(json.dumps(final_audit))
                code="from tests.test_data_center_cooling import *;p=Path(sys.argv[1]);r=server.load_room(RID,directory=p,management=Management(p/'management.json'));assert state(r)==json.loads((p/'expected.json').read_text());assert list(DecisionStore(p/'decisions.sqlite3').iter_decisions(RID))==json.loads((p/'expected-audit.json').read_text())"
                subprocess.run([sys.executable,'-c',code,str(data)],check=True)
                (data/'report.json').write_text(json.dumps({'mode':mode,'final':expected,'orders':len(r.market.orders),'trades':len(r.market.trades),'points':N,'audit_originals':len(final_audit),'retail_bridge':bridge,'independent_replay_equal':True,'scope':'native NPCs; separate unit fill supplies explicit synthetic liquidity at the actual policy price, not a model price rule'},indent=2))


if __name__=='__main__':unittest.main()
