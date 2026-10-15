// Regression for reusing the authoritative POST response; not browser acceptance.
const {test}=require('node:test'), assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('static/room.js','utf8');
const action=source.slice(source.indexOf('async function act('),source.indexOf('function download('));
function env(){
 const state={session:{id:'room'},room:{own:{seat_id:'member'}},username:'fixture',selectedDay:'2026-10-03'};
 const snapshot=day=>({viewer:{seat_id:'member'},own:{seat_id:'member'},selected_delivery_day:day});
 let gets=0,renders=0,cleared=0,post=()=>snapshot('2026-10-03'),get=day=>snapshot(day);
 const ctx={state,crypto:require('node:crypto').webcrypto,isLeaving:()=>false,restorePending(){},openPendingAttempt(){},persistPending:()=>true,clearPending:()=>{cleared++;state.pendingAttempt=null;return true;},operationFeedback(){},document:{querySelectorAll:()=>[]},updateCancelSelection(){},refreshQuickTradeContext(){},api:async()=>post(),fetchRoom:async day=>{gets++;return get(day);},render:s=>{renders++;state.room=s;}};
 vm.createContext(ctx);vm.runInContext(action,ctx);
 return {state,ctx,snapshot,stats:()=>({gets,renders,cleared}),post:fn=>post=fn,get:fn=>get=fn};
}
test('matching member/day snapshot avoids a redundant GET and clears confirmed receipt',async()=>{
 const e=env();assert.equal(await e.ctx.act('orders',{}),true);assert.deepEqual(e.stats(),{gets:0,renders:1,cleared:1});
});
test('far-date response fetches the selected date instead of jumping to D+2',async()=>{
 const e=env();e.state.selectedDay='2026-10-31';await e.ctx.act('cancel',{});assert.equal(e.state.room.selected_delivery_day,'2026-10-31');assert.equal(e.stats().gets,1);
});
test('delivery-date change during fallback read cannot repaint old date',async()=>{
 const e=env();e.state.selectedDay='2026-10-30';e.get(day=>{if(day==='2026-10-30')e.state.selectedDay='2026-10-31';return e.snapshot(day);});await e.ctx.act('orders',{});assert.equal(e.state.room.selected_delivery_day,'2026-10-31');assert.equal(e.stats().gets,2);
});
test('account change during request does not render the old member response',async()=>{
 const e=env();e.post(()=>{e.state.username='other';return e.snapshot('2026-10-03');});await e.ctx.act('orders',{});assert.equal(e.stats().renders,0);
});
test('wrong member response is not reused',async()=>{
 const e=env();e.post(()=>({...e.snapshot('2026-10-03'),viewer:{seat_id:'other'}}));await e.ctx.act('orders',{});assert.equal(e.stats().gets,1);
});
