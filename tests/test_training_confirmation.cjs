// Real confirmation helper with controlled clock/reads. No automatic business request.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('static/training-operation.js','utf8');
function fixture(check){
  let now=1000,busy=false,reads=0,retries=0,confirmed=0;const timers=[],map=new Map();
  class Element{constructor(){this.children=[];}setAttribute(){}replaceChildren(...v){this.children=v;}}
  class Clock extends Date{static now(){return now;}}
  const storage={getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)};
  const ctx={window:{addEventListener(){}},document:{hidden:false,createElement:()=>new Element()},localStorage:storage,sessionStorage:storage,Date:Clock,setInterval:fn=>{timers.push(fn);return timers.length;},clearInterval(){}};
  vm.runInNewContext(source,ctx);
  const room={id:'synthetic-room',clock_cursor:{trading_day:'2026-10-14',is_trading_day:true,current_point:60,started:true,finished:false},training_end_day:'2026-10-14'};
  const node=new Element();let operation;
  operation=ctx.window.TrainingOperation.mount(node,()=>({username:'synthetic-teacher',room}),{busy:()=>busy,check:async()=>{reads++;return check?.({room,operation});},retry:()=>retries++,confirmed:()=>confirmed++});
  return {room,node,operation,map,reads:()=>reads,retries:()=>retries,confirmed:()=>confirmed,busy:v=>{busy=v;},tick:async ms=>{now+=ms;timers.forEach(fn=>fn());await new Promise(setImmediate);}};
}
test('accepted routine advance completes after automatic authoritative read, without retry',async()=>{
  const f=fixture(({room,operation})=>{room.clock_cursor={...room.clock_cursor,current_point:96,finished:true};operation.reconcile(room.clock_cursor);});
  const p=f.operation.begin('advance');assert.equal(p.display_label,'完成最后交割并结束本局');f.operation.acknowledge(p);
  await f.tick(1000);assert.equal(f.reads(),1);assert.equal(f.retries(),0);assert.equal(f.confirmed(),1);assert.equal(f.operation.read(),null);
});
test('automatic reads serialize, stop at four unchanged replies and retain acknowledged record',async()=>{
  let resolve;const f=fixture(()=>new Promise(yes=>{resolve=yes;}));const p=f.operation.begin('tick');f.operation.acknowledge(p);
  await f.tick(1000);await f.tick(10000);assert.equal(f.reads(),1);resolve();await new Promise(setImmediate);
  for(let i=0;i<3;i++){await f.tick(10000);resolve();await new Promise(setImmediate);}
  await f.tick(100000);assert.equal(f.reads(),4);assert.equal(f.operation.read().acknowledged,true);assert.equal(f.retries(),0);assert.match(f.node.children[0].textContent,/自动核查4次/);
});
test('terminal read error stops automatic checks, explains permissions and preserves original record',async()=>{
  const f=fixture(()=>{throw Object.assign(Error('synthetic denied'),{status:403});});const p=f.operation.begin('tick');f.operation.acknowledge(p);
  await f.tick(1000);await f.tick(100000);assert.equal(f.reads(),1);assert.equal(f.retries(),0);assert.equal(f.operation.read().started_at,p.started_at);assert.match(f.node.children[0].textContent,/HTTP 403/);assert.match(f.node.children[0].textContent,/自动核查已停止/);
});
test('a late automatic read cannot settle another page newer pending operation',async()=>{
  let finishRead;const f=fixture(({operation})=>new Promise(yes=>{finishRead=()=>{operation.reconcile({...f.room.clock_cursor,current_point:62});yes();};}));
  const old=f.operation.begin('tick');f.operation.acknowledge(old);await f.tick(1000);
  f.operation.finish('synthetic other page check',old);await f.tick(1);f.room.clock_cursor={...f.room.clock_cursor,current_point:61};const next=f.operation.begin('tick');
  finishRead();await new Promise(setImmediate);assert.equal(f.operation.read().started_at,next.started_at);assert.equal(f.confirmed(),0);assert.equal(f.retries(),0);
});
test('busy mutation cannot overlap an automatic GET',async()=>{
  const f=fixture();const p=f.operation.begin('tick');f.operation.acknowledge(p);f.busy(true);await f.tick(10000);assert.equal(f.reads(),0);
  f.busy(false);await f.tick(1000);assert.equal(f.reads(),1);assert.equal(f.retries(),0);
});
test('same-time acknowledgement from a different room cannot confirm the current room operation',()=>{
  const f=fixture();const original=f.operation.begin('tick');f.room.id='other-synthetic-room';const next=f.operation.begin('tick');
  assert.equal(original.started_at,next.started_at);assert.equal(f.operation.acknowledge(original),false);assert.equal(f.operation.read().acknowledged,undefined);
});
