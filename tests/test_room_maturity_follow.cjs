// Production room/management functions with bounded DOM and transport adapters.
// These are state-machine regressions, not browser or visual acceptance.
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(process.env.ROOM_MATURITY_SOURCE||'static/room.js','utf8');
const setup=source.slice(source.indexOf('const $ ='),source.indexOf('let noticeTimer;'));
const render=source.slice(source.indexOf('function render(room)'),source.indexOf('function renderDeliveryTabs('));
const reads=source.slice(source.indexOf('async function fetchRoom('),source.indexOf('function operationFeedback('));
const quick=source.slice(source.indexOf('function refreshQuickTradeContext('),source.indexOf('function ownModalScope('));
const A='2026-10-12',B='2026-10-13',F='2026-10-20';
function deferred(){let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};}
function environment(search=''){
  const nodes=new Map(),requests=[],paints=[],messages=[],routes=[];let leaving=false,transport;
  function node(id){if(!nodes.has(id))nodes.set(id,{id,hidden:false,value:'',textContent:'',innerHTML:'',disabled:false,dataset:{},classList:{add(){},remove(){},toggle(){}},setAttribute(){},removeAttribute(){},setCustomValidity(){},querySelector(){return null;}});return nodes.get(id);}
  for(const [,id] of fs.readFileSync('static/room.html','utf8').matchAll(/\bid="([^"]+)"/g))node(id);
  node('fusion-room-modal').hidden=true;
  const ctx={URL,URLSearchParams,Date,location:{href:'http://synthetic.test/room'+search,search},history:{replaceState:(_a,_b,url)=>routes.push(String(url))},
    document:{getElementById:id=>nodes.get(id)||null,querySelectorAll:()=>[],querySelector:()=>null},
    window:{TrainingOperation:{isLeaving:()=>leaving},ArenaUnit:{addTo:x=>x},TrainingStatus:{render(){}},renderRoomPage(){}},
    restorePending(){},renderSourceDepth(){},renderRoster(){},renderDeliveryTabs(){},renderBook(){},renderOwn(){},renderOrderModal(){},refreshOrderModal(){},
    renderFusionRoom:room=>paints.push({day:room.selected_delivery_day,capacity:room.own?.available_buy_mwh[12],sync:ctx.state.syncUnavailable}),
    quickTradeSnapshot:()=>({availableBuy:ctx.state.room.own.available_buy_mwh[12],availableSell:2,priceMin:100,priceMax:500,contextCell:()=>'',bookRows:''}),
    notice:(text,error)=>messages.push({text,error}),
    api:async path=>{const day=new URL(path,'http://synthetic.test').searchParams.get('delivery_day');requests.push(day);return transport(day,requests.length);}};
  vm.createContext(ctx);vm.runInContext(setup+render+reads+quick+'\nglobalThis.state=state;globalThis.isTradeOpen=isTradeOpen;globalThis.canPrepareOrder=canPrepareOrder;',ctx);
  ctx.state.session={id:'synthetic-room',token:'synthetic-token'};ctx.state.username='synthetic-member';
  const snapshot=(day=A,earliest=A,extra={})=>({selected_delivery_day:day,selected_day_tradable:day>=earliest,earliest_delivery:earliest,month_end:'2026-10-31',start_day:'2026-10-01',trading_day:'2026-10-10',started:true,finished:false,is_trading_day:true,clock:{phase:'trading'},
    own:{seat_id:'synthetic-seat',forecast_mwh:Array(24).fill(1),available_buy_mwh:Array(24).fill(day===A?11:22)},seats:[],...extra});
  transport=day=>snapshot(day||A);
  return {ctx,state:ctx.state,nodes,node,requests,paints,messages,routes,snapshot,transport:fn=>transport=fn,leave:()=>{leaving=true;},initial:()=>ctx.refresh()};
}
test('default earliest follows expiry only after the new full snapshot is read',async()=>{
  const e=environment();await e.initial();e.paints.length=0;
  e.transport(day=>e.snapshot(day,B));await e.ctx.refresh();
  assert.equal(e.state.selectedDay,B);assert.equal(e.state.followMaturity,true);
  assert.deepEqual(e.requests,[null,A,B]);assert.deepEqual(e.paints,[{day:B,capacity:22,sync:false}]);
});
test('manual future/history stay pinned, and choosing current earliest reenables following',async()=>{
  for(const day of [F,'2026-10-08']){const e=environment();await e.initial();await e.ctx.selectDeliveryDay(day);e.transport(d=>e.snapshot(d,B));await e.ctx.refresh();assert.equal(e.state.selectedDay,day);assert.equal(e.state.followMaturity,false);}
  const e=environment();await e.initial();await e.ctx.selectDeliveryDay(F);await e.ctx.selectDeliveryDay(A);e.transport(d=>e.snapshot(d,B));await e.ctx.refresh();assert.equal(e.state.selectedDay,B);assert.equal(e.state.followMaturity,true);
});
test('an explicit URL date follows only when it is the current earliest',async()=>{
  for(const day of [A,F,'2026-10-08']){const e=environment('?delivery_day='+day);await e.initial();e.transport(d=>e.snapshot(d,B));await e.ctx.refresh();assert.equal(e.state.selectedDay,day===A?B:day);}
});
test('quick, bulk, auction, and other open modals keep the date and draft fields',async()=>{
  for(const kind of ['room-quick-form','room-bulk-form','auction-form','modal']){
    const e=environment();await e.initial();let submit;
    if(kind==='modal')e.node('fusion-room-modal').hidden=false;
    else {const form=e.node(kind);form.dataset={day:A,hour:'12',buyCap:11};submit={disabled:false};form.querySelector=selector=>selector.includes('submit')?submit:{value:'buy'};
      if(kind==='room-quick-form')for(const id of ['room-quick-price','room-quick-qty','room-quick-total','room-quick-context','room-quick-book','room-quick-snapshot','room-quick-window'])e.node(id);
      if(kind==='room-bulk-form')e.node('bulk-feedback');}
    e.node('room-price').value='.27';e.node('room-quantity').value='1.3';if(kind==='room-quick-form'){e.node('room-quick-price').value='270';e.node('room-quick-qty').value='1.3';}
    e.transport(day=>e.snapshot(day,B));await e.ctx.refresh();
    assert.equal(e.state.selectedDay,A,kind);assert.equal(e.node('room-price').value,'.27');assert.equal(e.node('room-quantity').value,'1.3');assert.equal(e.ctx.isTradeOpen(e.state.room),false);assert.match(e.node('room-status').textContent,/不可申报/);
    if(kind==='room-quick-form'){assert.equal(e.node('room-quick-price').value,'270');assert.equal(e.node('room-quick-qty').value,'1.3');assert.equal(submit.disabled,true);}
    if(kind==='room-bulk-form'){assert.equal(submit.disabled,true);assert.match(e.node('bulk-feedback').textContent,/草稿保留/);}
    e.nodes.delete(kind);e.node('fusion-room-modal').hidden=true;await e.ctx.refresh();assert.equal(e.state.selectedDay,B,kind+' resumes after close');
  }
});
test('pending attempts and busy submissions never move maturity',async()=>{
  const e=environment();await e.initial();e.transport(day=>e.snapshot(day,B));e.state.pendingAttempt={status:'unknown'};await e.ctx.refresh();assert.equal(e.state.selectedDay,A);
  e.state.pendingAttempt=null;e.state.busy=true;const count=e.requests.length;assert.equal(await e.ctx.refresh(),false);assert.equal(e.requests.length,count);assert.equal(e.state.selectedDay,A);
  e.state.busy=false;await e.ctx.refresh();assert.equal(e.state.selectedDay,B);
});
test('member tradable=false is authoritative; fallback validates calendar and room phase',async()=>{
  const e=environment();await e.initial();
  assert.equal(e.ctx.isTradeOpen(e.snapshot(A,A,{selected_day_tradable:false})),false);
  assert.equal(e.ctx.canPrepareOrder(e.snapshot(A,A,{selected_day_tradable:false,clock:{phase:'preparation'}})),false);
  assert.equal(e.ctx.isTradeOpen(e.snapshot(A,A,{selected_day_tradable:undefined})),true);
  assert.equal(e.ctx.isTradeOpen(e.snapshot(A,A,{selected_day_tradable:undefined,own:null})),true);
  for(const phase of ['preparation','delivery','review'])assert.equal(e.ctx.isTradeOpen(e.snapshot(A,A,{clock:{phase}})),false);
  assert.equal(e.ctx.isTradeOpen(e.snapshot(A,A,{finished:true})),false);
  e.state.selectedDay='2026-02-30';assert.equal(e.ctx.isTradeOpen(e.snapshot('2026-02-30','2026-02-01',{selected_day_tradable:undefined,month_end:'2026-03-31'})),false);
});
test('delayed A read cannot repaint B, including A→B→A selection revisions',async()=>{
  for(const aba of [false,true]){const e=environment();await e.initial();e.paints.length=0;const slow=deferred();let first=true;e.transport(day=>{if(first){first=false;return slow.promise;}return e.snapshot(day);});const read=e.ctx.refresh();const change=e.ctx.selectDeliveryDay(B);if(aba)e.ctx.selectDeliveryDay(A);slow.resolve(e.snapshot(A,A,{own:{seat_id:'synthetic-seat',available_buy_mwh:Array(24).fill(999)}}));await read;await change;
    assert.equal(e.state.selectedDay,aba?A:B);assert.equal(e.paints.length,1);assert.notEqual(e.paints[0].capacity,999);assert.equal(e.requests.length,3);}
});
test('new-date read failure retains synchronization lock and never paints old capacity under new date',async()=>{
  const e=environment();await e.initial();e.paints.length=0;e.transport(day=>{if(day===B)throw Error('synthetic target read failed');return e.snapshot(day,B);});
  assert.equal(await e.ctx.refresh(),false);assert.equal(e.state.selectedDay,B);assert.equal(e.state.syncUnavailable,true);assert.deepEqual(e.paints,[]);assert.equal(e.ctx.isTradeOpen(e.state.room),false);
  // A local period change may ask render() to draw the last snapshot while a
  // target-day read is unavailable. It must not move the date back or paint it.
  e.ctx.render(e.state.room);assert.equal(e.state.selectedDay,B);assert.deepEqual(e.paints,[]);
  e.transport(day=>e.snapshot(day,B));assert.equal(await e.ctx.refresh(),true);assert.equal(e.state.syncUnavailable,false);assert.equal(e.paints[0].day,B);
});
test('a mismatched target snapshot is rejected and an in-flight read cannot render during submit',async()=>{
  const e=environment();await e.initial();e.transport(()=>e.snapshot(F));await e.ctx.selectDeliveryDay(B);assert.equal(e.state.selectedDay,B);assert.equal(e.state.room.selected_delivery_day,A);assert.equal(e.state.syncUnavailable,true);
  const busy=environment();await busy.initial();busy.paints.length=0;const slow=deferred();busy.transport(()=>slow.promise);const read=busy.ctx.refresh();busy.state.busy=true;slow.resolve(busy.snapshot(A,B));assert.equal(await read,false);assert.deepEqual(busy.paints,[]);assert.equal(busy.state.selectedDay,A);
});
test('a render failure after accepting the first actor still locks trading',async()=>{
  const e=environment();e.ctx.renderFusionRoom=()=>{throw Error('synthetic render failure');};assert.equal(await e.initial(),false);assert.equal(e.state.syncUnavailable,true);assert.equal(e.messages.length,1);
});
test('obsolete selection failure retries the current selection without painting an error',async()=>{
  const e=environment();await e.initial();const slow=deferred();let first=true;e.transport(day=>{if(first){first=false;return slow.promise;}return e.snapshot(day);});const read=e.ctx.refresh();e.ctx.selectDeliveryDay(B);slow.reject(Error('old date failed'));await read;assert.equal(e.state.room.selected_delivery_day,B);assert.equal(e.state.syncUnavailable,false);assert.equal(e.messages.length,0);
});
test('finished rooms never roll to a new date',async()=>{
  const e=environment();await e.initial();e.transport(day=>e.snapshot(day,B,{finished:true}));await e.ctx.refresh();assert.equal(e.state.selectedDay,A);assert.equal(e.ctx.isTradeOpen(e.state.room),false);
});
test('logout, room switches, account changes and action revisions discard delayed reads',async()=>{
  for(const change of [e=>e.leave(),e=>{e.state.session={id:'other-room',token:'other-token'};},e=>{e.state.username='other-member';},e=>{e.state.revision=(e.state.revision||0)+1;}]){
    const e=environment();await e.initial();e.paints.length=0;const slow=deferred();e.transport(()=>slow.promise);const read=e.ctx.refresh();change(e);slow.resolve(e.snapshot(A,B));assert.equal(await read,false);assert.deepEqual(e.paints,[]);assert.equal(e.state.selectedDay,A);
  }
});
test('staggered baseline management hides manual AI and preserves enterprise and legacy guidance',()=>{
  const text=fs.readFileSync(process.env.MANAGE_MATURITY_SOURCE||'static/manage.js','utf8'),fn=text.slice(text.indexOf('  function renderClock('),text.indexOf('  const memberFeedback'));
  const nodes=new Map(),ctx={$:id=>{if(!nodes.has(id))nodes.set(id,{});return nodes.get(id);},isLeaving:()=>false,clockButtons:['manage-ai'],trainingBusy:false,trainingOperation:{read:()=>null,draw(){}},phaseText:x=>x,secondsText:x=>x};vm.createContext(ctx);vm.runInContext(fn,ctx);
  for(const [extra,hidden,hint] of [[{npc_attention_protocol:'staggered-baseline-v1'},true,/共享.*时钟/],[{npc_mode:'enterprise'},true,/企业 NPC/],[{},false,/^$/]]){
    ctx.renderClock({started:true,clock:{mode:'manual',phase:'trading'},...extra});assert.equal(ctx.$('manage-ai').hidden,hidden);assert.equal(ctx.$('npc-clock-hint').hidden,!hidden);assert.match(ctx.$('npc-clock-hint').textContent,hint);
  }
});
test('management refuses manual AI transport for scheduled protocols but retains legacy action',async()=>{
  const text=fs.readFileSync(process.env.MANAGE_MATURITY_SOURCE||'static/manage.js','utf8'),fn=text.slice(text.indexOf('  async function roomAction('),text.indexOf('  async function runTrainingAction('));
  let sent=0;const ctx={isLeaving:()=>false,overview:{room:{},room_session:{id:'synthetic-room',token:'synthetic-token'}},window:{TrainingOperation:{actions:new Set()},ArenaUnit:{headers:()=>({})}},fetch:async()=>{sent++;return {ok:true,json:async()=>({ok:true})};}};vm.createContext(ctx);vm.runInContext(fn,ctx);
  for(const room of [{npc_attention_protocol:'staggered-baseline-v1'},{npc_mode:'enterprise'}]){ctx.overview.room=room;await assert.rejects(ctx.roomAction('ai-round',{}),/共享时钟/);assert.equal(sent,0);}
  ctx.overview.room={};assert.equal((await ctx.roomAction('ai-round',{})).ok,true);assert.equal(sent,1);
});
