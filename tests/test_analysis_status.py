from copy import deepcopy
from datetime import date
import unittest
from arena import server
from scripts.retail_adjustment_fixture import retail_room,sample,RETAILER
class AnalysisStatusTests(unittest.TestCase):
 def status(self,r):return next(x for x in server.subject_analysis(r,{}) if x['seat_id']==RETAILER)
 def test_cross_month_corrections_keep_amount_scope_and_pending_explicit(self):
  r=retail_room();r.start();sample(r);r.advance_day()
  original=deepcopy(list(r.settlements[RETAILER]));before=self.status(r)
  self.assertEqual(before['settlement_financial_status']['phase'],'pending_reference')
  self.assertFalse(before['settlement_financial_status']['calendar_months_closed'])
  while r.trading_day<date(2026,11,1):r.advance_day()
  after=self.status(r);s=after['settlement_financial_status']
  self.assertEqual(after['simulated_settlement_yuan'],r.statement_totals(RETAILER)['closed_day_statement_yuan'])
  self.assertEqual(list(r.settlements[RETAILER])[:len(original)],original)
  self.assertTrue(s['calendar_months_closed'])
  self.assertEqual(s['coverage'],'partial');self.assertFalse(s['full_costs_final'])
  self.assertIn(s['phase'],('pending_reference','provisional','final_modeled'))
  expected=sum(r._interval_account(RETAILER,p)['recovery_pending'] for p in r.physical.settlement_rows() if p['day'] in {b.delivery_day.isoformat() for b in r.settlements[RETAILER].iter_summaries()})
  self.assertEqual(s['pending_reference_points'],expected)
 def test_no_bills_and_missing_original_point_status_are_not_final(self):
  r=retail_room();r.start();s=self.status(r)['settlement_financial_status']
  self.assertEqual(s['phase'],'not_billed');self.assertFalse(s['full_costs_final'])
 def test_unknown_correction_metadata_is_not_assumed_settled(self):
  r=retail_room();r.start();r.advance_day()
  r.settlement_adjustments[RETAILER]=[{'delivery_day':r.start_day.isoformat(),'adjustment_yuan':0.,'point_rows':[{'point':0,'settlement_status':'missing_legacy_status'}]}]
  s=self.status(r)['settlement_financial_status'];self.assertEqual(s['phase'],'unknown');self.assertIsNone(s['pending_reference_points']);self.assertIsNone(s['known_amount_only'])
 def test_real_http_admin_report_export_archive_and_member_denial(self):
  import json
  from pathlib import Path
  from tempfile import TemporaryDirectory
  from unittest.mock import patch
  from threading import Thread
  from http.server import ThreadingHTTPServer
  from urllib.request import Request,urlopen
  from urllib.error import HTTPError
  from io import BytesIO
  from zipfile import ZipFile
  from arena.management import Management
  with TemporaryDirectory() as td:
   root=Path(td);manager=Management(root/'management.json');d=manager.read();rid='retailstat01';d['room_id']=rid
   for u,role in [('teacher','super_admin'),('member','member')]:manager.create_account(d,u,'Synthetic-Only-2026',u,role,'assigned')
   manager.save(d);r=retail_room();r.room_id=rid;r.start();r.advance_day()
   with patch.object(server,'MANAGEMENT',manager),patch.object(server,'ROOM_DATA',root/'rooms'),patch.object(server,'ROOMS',{rid:r}):
    server.save_room(rid,r);http=ThreadingHTTPServer(('127.0.0.1',0),server.ArenaHandler);thread=Thread(target=http.serve_forever,daemon=True);thread.start()
    def req(path,token=None,body=None):
     q=Request('http://127.0.0.1:'+str(http.server_port)+path,data=json.dumps(body).encode() if body else None,headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
     with urlopen(q,timeout=60) as v:return v.read()
    try:
     admin=json.loads(req('/api/manage/login',body={'username':'teacher','password':'Synthetic-Only-2026'}))['token'];member=json.loads(req('/api/manage/login',body={'username':'member','password':'Synthetic-Only-2026'}))['token']
     for route in ('decision-report','decision-export','decision-archive'):
      with self.assertRaises(HTTPError) as denied:req('/api/manage/'+route+'?room_id='+rid,member)
      self.assertEqual(denied.exception.code,403);denied.exception.close()
     report=json.loads(req('/api/manage/decision-report?room_id='+rid,admin));export=json.loads(req('/api/manage/decision-export?room_id='+rid,admin))
     with ZipFile(BytesIO(req('/api/manage/decision-archive?room_id='+rid,admin))) as archive:rows=[json.loads(x) for x in archive.open('subject_analysis.jsonl')]
     self.assertEqual(report['subjects'],export['subject_analysis']);self.assertEqual(rows,report['subjects'])
     for row in rows:self.assertIn('simulated_settlement_yuan',row);self.assertFalse(row['settlement_financial_status']['full_costs_final'])
    finally:http.shutdown();http.server_close();thread.join()
 def test_modeled_final_and_legacy_missing_summary_never_imply_full_cost_final(self):
  from types import SimpleNamespace
  from arena.analysis_financial import closed_statement_status
  from datetime import date
  bill=SimpleNamespace(delivery_day=date(2026,10,31),pending_reference_points=0)
  r=SimpleNamespace(settlements={'x':[bill]},settlement_adjustments={},finalized_months={'2026-10':{}})
  s=closed_statement_status(r,'x',{'2026-10-31'})
  self.assertEqual(s['phase'],'final_modeled');self.assertFalse(s['full_costs_final']);self.assertEqual(s['coverage'],'partial')
  del bill.pending_reference_points
  s=closed_statement_status(r,'x',{'2026-10-31'})
  self.assertEqual(s['phase'],'unknown');self.assertIsNone(s['pending_reference_points'])
