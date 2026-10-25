// Entire production pages with isolated synthetic DTOs. Never scores human UI/UX.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const {boot}=require('./page_boot_smoke.cjs');
function bundle(route,filename,payload){
  const html=fs.readFileSync('static/'+filename,'utf8');
  const scripts=Object.fromEntries([...html.matchAll(/<script\b[^>]*src="([^"]+)"[^>]*>/g)].map(([,path])=>[path,fs.readFileSync('.'+path,'utf8')]));
  return {route,html,scripts,worldPayload:payload};
}
function completeRoom(){return {id:'synthetic-room',start_day:'2026-10-12',training_end_day:'2026-10-14',delivery_day:'2026-10-14',trading_day:'2026-10-14',started:true,completed:true,closed:true,steps:96,horizon_steps:288,total_physical_steps:288,committed_physical_steps:288,market_state:'completed',clock:{mode:'manual',phase:'review',point:96,trade_step:20}};}
function member(){
  const ledger=Array.from({length:288},(_x,i)=>({day:`2026-10-${12+Math.floor(i/96)}`,point:i%96,meter_mwh:1,contract_mwh:.1,reference_price_yuan_per_mwh:200,contract_price_yuan_per_kwh:.2,contract_price_source:'initial_contract',contract_cash_yuan:20,spot_cash_yuan:180,recovery_charge_yuan:0,original_cash_yuan:200.000001+i,cash_yuan:200.000001+i,settlement_adjustment_yuan:0,settlement_status:'provisional'}));
  const own={actor:'synthetic-generator',name:'合成发电企业',kind:'generator',side:'sell',hourly:[],ledger,production:{},plan:{},initial_contracts:[{delivery_day:'2026-10-14',quantity_mwh:Array(24).fill(.01),price_yuan_per_kwh:Array(24).fill(.2)}],settlement_adjustments:[],totals:{pending_reference_points:0},financial_status:{calendar_month_finalized:false,months:[{month:'2026-10',calendar_month_finalized:false}]},statement_totals:{months:[{month:'2026-10',phase:'provisional',calendar_month_finalized:false,cumulative_known_yuan:123.45}],cumulative_known_yuan:123.45,display_components_yuan:{}}};
  return {room:completeRoom(),account:{username:'synthetic-user',role:'member'},viewer:{name:'合成发电企业'},own,actors:[{id:own.actor,name:own.name,kind:own.kind}],public_world:{step:288},review:{contract_impacts:[{trade_id:'synthetic-fill',delivery_day:'2026-10-14',hour:0,side:'sell',quantity_mwh:.1,price_yuan_per_mwh:200,effect_yuan:-5.75,cash_without_this_contract_yuan:129.20}],events:[],retry:{state:'unavailable'}}};
}
test('completed enterprise puts summary before long details, retains all 288 rows and exports provisional values',async()=>{
  const payload=member(),before=JSON.stringify(payload.own),page=bundle('/enterprise','world-enterprise.html',payload),env=await boot(page);
  assert.ok(page.html.indexOf('id="world-total"')<page.html.indexOf('id="world-exposure"'));
  assert.match(env.ids.get('world-total').textContent,/123\.45/);
  assert.match(env.ids.get('world-month-status').textContent,/暂计/);
  assert.match(env.ids.get('world-bill-state').textContent,/训练与逐日交割已完成/);
  assert.match(env.ids.get('world-bill-state').textContent,/所示金额为暂计，不表示日账缺失/);
  assert.equal(env.ids.get('world-ledger-detail').open,false);assert.equal(env.ids.get('world-exposure-detail').open,false);
  assert.match(env.ids.get('world-ledger-count').textContent,/288/);
  assert.equal((env.ids.get('world-ledger').innerHTML.match(/<tr>/g)||[]).length,288);
  assert.match(env.ids.get('world-impact-rows').innerHTML,/该笔净付款变化 -5\.750000 元/);
  assert.equal(env.ids.get('world-initial-contract-detail').open,false);
  assert.equal(JSON.stringify(payload.own),before);
  await env.ids.get('world-download').handlers.get('click')();
  assert.equal(env.blobs.length,1);const lines=(await env.blobs[0].text()).trim().split('\r\n');assert.equal(lines.length,289);
  const cells=line=>[...line.matchAll(/"([^"]*)"/g)].map(m=>m[1]),headers=cells(lines[0]);
  const final=headers.indexOf('最终金额元'),original=headers.indexOf('原账元');assert.ok(final>=0&&original>=0);
  lines.slice(1).forEach((line,i)=>{const row=cells(line);assert.equal(row[final],'');assert.equal(Number(row[original]),payload.own.ledger[i].original_cash_yuan);});
});
test('organizer readable records preserve raw data and completion does not reopen room creation',async()=>{
  const payload={room:completeRoom(),account:{username:'synthetic-user',role:'admin'},viewer:{organizer:true},actors:[{id:'synthetic-generator',name:'合成发电企业',kind:'generator'}],public_world:{step:288},organizer:{claims:{'synthetic-member':'synthetic-generator'},config:{seed:73},row_count:288,ledger_count:288,ledger:[{day:'2026-10-14',point:95,account_cash_yuan:-1.125,clearing_pool_cash_yuan:1.125,cash_balance_yuan:0}],audit:[{id:'original-record',recorded_at:'2026-10-11T23:00:00Z',controller:'human',seat_id:'synthetic-generator',kind:'orders',trading_day:'2026-10-12',point:40,intent:{side:'sell',price:.2,quantity_mwh:.1,order_id:17},outcome:{accepted:true}}],audit_total:2,audit_shown:1,audit_omitted:1,retry:{state:'available'}}};
  const before=JSON.stringify(payload.organizer),env=await boot(bundle('/manage/world','world-organizer.html',payload));
  assert.equal(env.ids.get('world-teacher').open,false);
  assert.match(env.ids.get('world-clearing-rows').innerHTML,/-1\.125000/);
  assert.match(env.ids.get('world-audit-rows').innerHTML,/original-record/);assert.match(env.ids.get('world-audit-rows').innerHTML,/已执行/);
  assert.match(env.ids.get('world-audit-scope').textContent,/最近 1 \/ 2/);
  assert.match(env.ids.get('world-organizer-audit').textContent,/original-record/);
  assert.equal(JSON.stringify(payload.organizer),before);
  env.ids.get('world-teacher').open=true;
  await env.ids.get('world-refresh').handlers.get('click')();
  assert.equal(env.ids.get('world-teacher').open,true,'explicitly opened settings survive same-state refresh');
});
test('completed observer page says no personal bill instead of missing room bills or an unknown personal finality',async()=>{
  const payload={room:completeRoom(),account:{username:'synthetic-user',role:'admin'},viewer:{organizer:true},actors:[],public_world:{step:288}};
  const env=await boot(bundle('/enterprise','world-enterprise.html',payload));
  assert.match(env.ids.get('world-ledger-scope').textContent,/观察身份，没有个人交割账单/);
  assert.match(env.ids.get('world-ledger-scope').textContent,/已实现 288 点/);
  assert.doesNotMatch(env.ids.get('world-ledger-scope').textContent,/本房尚无/);
  assert.match(env.ids.get('world-result-text').innerHTML,/不适用个人净付款或个人结算状态/);
  assert.doesNotMatch(env.ids.get('world-result-text').innerHTML,/状态待核实/);
  assert.equal(env.ids.get('world-download').hidden,true);assert.equal(env.ids.get('world-ledger-detail').hidden,true);
});
test('management retains one assignment form per member and every field has its mobile row label',async()=>{
  const page=bundle('/manage','manage.html');
  page.managePayload={account:{username:'synthetic-user',name:'合成教师',role:'super_admin'},administrators:[],members:[{username:'member-one',name:'成员一',mode:'assigned',room_id:'synthetic-room'},{username:'member-two',name:'成员二',mode:'self',room_id:'synthetic-room'},{username:'member-three',name:'成员三',mode:'assigned',seat_id:'synthetic-generator',room_id:'synthetic-room'}],seats:[{id:'synthetic-generator',name:'合成发电企业',kind:'generator',side:'sell',available:true}],room:{id:'synthetic-room',started:false,finished:false,start_day:'2026-10-12',training_end_day:'2026-10-14',trading_day:'2026-10-12',earliest_delivery:'2026-10-14',month_end:'2026-10-31'},room_session:{id:'synthetic-room',token:'synthetic-room-token'}};
  const before=JSON.stringify(page.managePayload),env=await boot(page),body=env.ids.get('members-body');
  assert.equal(body.querySelectorAll('.assignment-controls').length,2);assert.equal(body.querySelectorAll('.assign-kind').length,2);
  assert.equal((body.innerHTML.match(/data-label=/g)||[]).length,21);
  assert.match(body.innerHTML,/data-label="成员账号">member-one/);
  assert.equal(JSON.stringify(page.managePayload),before);
});
test('production management automatically confirms an old first read with one POST, restores controls and clears stale guidance',async()=>{
  const room={...completeRoom(),started:false,completed:false,finished:false,trading_day:'2026-10-12',current_point:0,clock:{mode:'manual',phase:'waiting',running:false,trade_step:0},clock_cursor:{trading_day:'2026-10-12',is_trading_day:true,current_point:0,started:false,finished:false},month_end:'2026-10-31'};
  const members=Array.from({length:6},(_x,i)=>({username:'synthetic-member-'+i,name:'成员'+i,room_id:room.id,mode:'assigned',seat_id:i<3?'synthetic-'+i:null}));
  const payload={room,account:{username:'synthetic-user',name:'合成教师',role:'super_admin'},members,administrators:[],seats:[],room_session:{id:room.id,token:'synthetic-room-token'}};
  const page=bundle('/manage','manage.html');page.managePayload=payload;const old=JSON.parse(JSON.stringify(payload)),env=await boot(page);let posts=0,reads=0;
  assert.match(env.ids.get('training-next').textContent,/已认领主体 3 人/);assert.match(env.ids.get('training-next').textContent,/另有 3 人尚未安排/);assert.match(env.ids.get('training-next').textContent,/不阻止/);
  env.ctx.fetch=async(_path,options={})=>{
    if(options.method==='POST'){posts++;room.started=true;room.current_point=40;room.clock.phase='trading';room.clock_cursor={...room.clock_cursor,current_point:40,started:true};return {ok:true,status:200,json:async()=>({started:true})};}
    reads++;return {ok:true,status:200,json:async()=>reads===1?old:payload};
  };
  await env.ids.get('start-room').onclick();const key='arena-training-operation-v1:synthetic-user:synthetic-room';assert.ok(env.ctx.localStorage.getItem(key));
  await env.tick(1000);assert.equal(env.ctx.localStorage.getItem(key),null);assert.equal(posts,1);assert.equal(reads,2);
  assert.equal(env.ids.get('clock-step').disabled,false);assert.equal(env.ids.get('message').textContent,'最新房间进度已同步。');
  room.trading_day='2026-10-14';room.current_point=60;room.clock.phase='delivery';room.clock.simulated_trading_time='15:00';
  await env.ids.get('restore-check').onclick();assert.equal(env.ids.get('manage-day').textContent,'完成最后交割并结束本局');
  assert.match(env.ids.get('manage-clock-status').textContent,/交割进度/);assert.doesNotMatch(env.ids.get('manage-clock-status').textContent,/15:00/);
});
test('production organizer stops all automatic polling after confirmed action plus forbidden read, preserving the pending owner record',async()=>{
  const room={...completeRoom(),completed:false,started:true,closed:false,trading_day:'2026-10-12',steps:40,market_state:'open',clock:{mode:'manual',phase:'trading',running:false,trade_step:0},clock_cursor:{trading_day:'2026-10-12',is_trading_day:true,current_point:40,started:true,finished:false},revision:1};
  const payload={room,account:{username:'synthetic-user',role:'admin'},viewer:{organizer:true},actors:[{id:'synthetic-generator',claimed:true}],public_world:{step:40},organizer:{claims:{},retry:{state:'unavailable'}}};
  const env=await boot(bundle('/manage/world','world-organizer.html',payload));let posts=0,reads=0;
  env.ctx.fetch=async(_path,options={})=>{if(options.method==='POST'){posts++;return {ok:true,status:200,json:async()=>({clock_cursor:{...room.clock_cursor,current_point:41}})};}reads++;return {ok:false,status:403,json:async()=>({error:'synthetic read denied'})};};
  await env.ids.get('world-step').handlers.get('click')();
  assert.equal(posts,1);assert.equal(reads,1);await env.tick(10000);await env.tick(100000);assert.equal(reads,1);
  const p=JSON.parse(env.ctx.localStorage.getItem('arena-training-operation-v1:synthetic-user:synthetic-room'));assert.equal(p.acknowledged,true);assert.equal(p.cursor.current_point,40);
  assert.match(env.ids.get('world-message').textContent,/HTTP 403/);assert.match(env.ids.get('world-message').textContent,/自动核查已停止/);
});
test('statement point labels retain native negative examples, every field, all 96 rows and original exports',async()=>{
  const points=Array.from({length:96},(_x,point)=>({point,settlement_status:'provisional',meter_mwh:-1,spot_price_yuan_per_kwh:.2,net_contract_mwh:0,contract_price_yuan_per_kwh:.2,contract_price_source:'initial_contract',spot_energy_yuan:0,contract_adjustment_yuan:0,recovery_charge_yuan:0,original_cash_yuan:point===0?-37.8913:point===3?-106.2693:0,settlement_adjustment_yuan:0}));
  const statement={delivery_day:'2026-10-14',settlement_status:'provisional',pending_reference_points:0,original_total_yuan:-144.1606,monthly_adjustment_yuan:0,recovery_charge_yuan:0,point_rows:points};
  const room={id:'synthetic-room',own:{seat_id:'synthetic-generator',kind:'generator'},seats:[{id:'synthetic-generator',name:'合成发电企业'}],query_data:{settlements:[statement]}};
  const before=JSON.stringify(room),env=await boot(bundle('/room','room.html'));
  env.ctx.syntheticRoom=room;
  vm.runInContext("state.session={id:'synthetic-room'};state.room=syntheticRoom;state.selectedDay='2026-10-14';state.username='synthetic-user';state.syncUnavailable=false;",env.ctx);
  const nav=env.ctx.document.querySelector('.system-sidebar nav'),link=nav.querySelector('[data-page="settlement"]');
  nav.handlers.get('click')({target:link,preventDefault(){}});
  const host=env.ids.get('query-screen'),button=host.querySelector('[data-statement="0"]');assert.ok(button);
  await host.handlers.get('click')({target:button});
  const content=env.ids.get('fusion-room-modal-content');
  assert.equal(content.querySelectorAll('.point-value').length,96*13);
  assert.ok(content.innerHTML.includes('data-label="00:00 · 原账（元）"><span class="point-value">-37.8913</span>'));
  assert.ok(content.innerHTML.includes('data-label="00:45 · 原账（元）"><span class="point-value">-106.2693</span>'));
  env.ids.get('statement-export').onclick();env.ids.get('statement-json').onclick();
  assert.equal(env.blobs.length,2);
  const csv=(await env.blobs[0].text()).trim().split('\r\n');assert.equal(csv.length,97);
  const rows=line=>[...line.matchAll(/"([^"]*)"/g)].map(m=>m[1]),headers=rows(csv[0]);
  const original=headers.indexOf('原账元'),final=headers.indexOf('最终金额元');assert.ok(original>=0&&final>=0);
  csv.slice(1).forEach((line,i)=>{const row=rows(line);assert.equal(Number(row[original]),points[i].original_cash_yuan);assert.equal(row[final],'');});
  const exported=JSON.parse(await env.blobs[1].text());assert.equal(exported.point_rows.length,96);assert.equal(exported.final_total_yuan,null);
  assert.deepEqual(exported.point_rows.map(r=>r.original_cash_yuan),points.map(r=>r.original_cash_yuan));
  assert.equal(JSON.stringify(room),before);
});
test('calendar close with missing references never labels a month finally settled',async()=>{
  const payload=member();payload.room.training_end_day='2026-11-01';
  const months=[{month:'2026-10',calendar_month_finalized:true,phase:'pending_reference',pending_reference_points:120,known_amount_only:true},{month:'2026-11',calendar_month_finalized:false,phase:'provisional',pending_reference_points:0}];
  payload.own.financial_status={months,phase:'pending_reference',known_amount_only:true};
  payload.own.totals.pending_reference_points=120;
  Object.assign(payload.own.statement_totals,{phase:'pending_reference',pending_reference_points:120,months});
  const env=await boot(bundle('/enterprise','world-enterprise.html',payload));
  assert.doesNotMatch(env.ids.get('world-ledger-scope').textContent,/已最终结算月份/);
  assert.match(env.ids.get('world-ledger-scope').textContent,/日历已关账/);
  assert.match(env.ids.get('world-bill-state').textContent,/120 点待参考价确认/);
  assert.match(env.ids.get('world-total').textContent,/累计已知账单净付款/);
  assert.match(env.ids.get('world-month-status').textContent,/待参考价结算/);
});
test('management analysis labels known closed-day totals without implying a full invoice',async()=>{
  const page=bundle('/manage','manage.html');page.managePayload={account:{username:'synthetic-user',role:'super_admin'},members:[],administrators:[],seats:[]};
  const env=await boot(page);env.ids.get('decision-room').value='synthetic-room';env.ids.get('decision-seat').value='';
  env.ctx.fetch=async()=>({ok:true,status:200,json:async()=>({summary:{total:0,by_controller:{},expert_annotations:0},subjects:[{seat_id:'retailer-virtual',name:'合成售电',controller:'ai',decision_records:0,orders:0,trades:0,traded_mwh:0,simulated_settlement_yuan:123.45,settlement_financial_status:{phase:'pending_reference',pending_reference_points:120}},{seat_id:'old-response',name:'旧响应',controller:'ai',decision_records:0,orders:0,trades:0,traded_mwh:0,simulated_settlement_yuan:0}],recent:[]})});
  await env.ids.get('load-decisions').onclick();
  const text=env.ids.get('subject-analysis').innerHTML;
  assert.match(text,/123\.45/);assert.match(text,/已出日账累计/);assert.match(text,/待参考费用可能未计齐/);assert.match(text,/120点待参考/);assert.match(text,/状态未知/);assert.match(text,/费用部分覆盖/);assert.match(text,/不代表全口径结清或企业净利润/);
});
