// Non-rendered state/transport checks. These do not score UI/UX.
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('static/training-operation.js','utf8');
const cursor={trading_day:'2026-10-12',is_trading_day:true,current_point:60,started:true,finished:false};
class Element {
  constructor(){this.children=[];this.hidden=false;this.disabled=false;this.textContent='';}
  setAttribute(){}
  replaceChildren(...children){this.children=children;}
}
function storage(map=new Map()){return {getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)};}
function environment(shared={},fetch=()=>{throw Error('unexpected request');}) {
  const local=shared.local||storage(),session=shared.session||storage();
  const context={window:{addEventListener(){}},document:{createElement:()=>new Element()},
    localStorage:local,sessionStorage:session,Date,JSON,Object,Set,Number,String,Error,AbortController,
    setInterval:()=>1,clearInterval(){},setTimeout,clearTimeout,fetch};
  vm.runInNewContext(source,context);
  return {api:context.window.TrainingOperation,local,session};
}
function mount(env,ctx,busy=()=>false) {
  const node=new Element();
  const operation=env.api.mount(node,ctx,{busy,check:async()=>{},retry:()=>{}});
  return {operation,node};
}
test('cross-page retry keeps the original tick or day meaning in either API',()=>{
  const {api}=environment();
  const cases=[
    [{action:'advance',body:{steps:1}},'room',{action:'tick',body:{}}],
    [{action:'advance',body:{steps:96}},'room',{action:'advance',body:{}}],
    [{action:'tick',body:{}},'world',{action:'advance',body:{steps:1}}],
    [{action:'advance',body:{}},'world',{action:'advance',body:{steps:96}}]
  ];
  for(const [intent,endpoint,expected] of cases){
    const record={...intent,cursor:{...cursor},revision:17,started_at:123};
    const before=JSON.stringify(record);
    assert.equal(JSON.stringify(api.forEndpoint(record,endpoint)),JSON.stringify(expected));
    assert.equal(JSON.stringify(record),before);
  }
  assert.throws(()=>api.forEndpoint({action:'advance',body:{steps:3}},'room'),/未发送重试/);
});
test('reload shows scoped pending before initial GET; cannot silently begin another advance',()=>{
  const env=environment(),room={id:'synthetic-room',clock_cursor:{...cursor},revision:17};
  const original=mount(env,()=>env.api.context({username:'teacher'},room));
  original.operation.begin('advance');
  const refreshed=environment(env);
  const next=mount(refreshed,()=>refreshed.api.context(undefined,undefined,'synthetic-room'));
  assert.equal(next.operation.read().cursor.current_point,60);
  assert.match(next.node.children[0].textContent,/结果待核查.*刷新页面不会解除/);
  assert.throws(()=>next.operation.begin('advance'),/已有推进结果/);
  assert.throws(()=>next.operation.repeat(),/先核查/);
  assert.equal(next.node.children[2].disabled,true);
});
test('start acknowledgement survives refresh and sync failure, never permits resending',()=>{
  const env=environment(),room={id:'synthetic-room',clock_cursor:{...cursor,current_point:0,started:false},revision:17};
  const {operation,node}=mount(env,()=>env.api.context({username:'teacher'},room));
  const original=operation.begin('start');
  assert.match(node.children[0].textContent,/开赛/);
  operation.acknowledge(original);
  operation.failed(Object.assign(Error('sync denied'),{status:403}));
  assert.equal(operation.read().acknowledged,true);
  assert.equal(node.children[2].hidden,true);
  const refreshed=mount(environment(env),()=>env.api.context(undefined,undefined,room.id));
  assert.equal(refreshed.operation.read().action,'start');
  assert.match(refreshed.node.children[0].textContent,/同步待核查/);
  refreshed.operation.reconcile(room.clock_cursor);
  assert.throws(()=>refreshed.operation.repeat(),/不能重发/);
  room.clock_cursor={...cursor,current_point:40,started:true};
  refreshed.operation.reconcile(room.clock_cursor);
  assert.equal(refreshed.operation.read(),null);
});
test('explicit checked retry keeps original cursor/revision, never a freshly captured intent',()=>{
  const env=environment();let room={id:'synthetic-room',clock_cursor:{...cursor},revision:17};
  const {operation}=mount(env,()=>({username:'teacher',room}));
  operation.begin('advance',{steps:96});
  room={...room,revision:99};
  operation.reconcile(room.clock_cursor);
  const repeated=operation.repeat();
  assert.equal(repeated.revision,17);
  assert.equal(JSON.stringify(repeated.cursor),JSON.stringify(cursor));
  assert.equal(repeated.body.steps,96);
  assert.throws(()=>operation.repeat(),/先核查/);
});
test('only authoritative changed cursor resolves unknown outcome',()=>{
  const env=environment(),room={id:'synthetic-room',clock_cursor:{...cursor}};
  const {operation}=mount(env,()=>({username:'teacher',room}));
  operation.begin('advance');operation.failed(new Error('lost response'));
  assert.ok(operation.read());
  operation.reconcile({...cursor});
  assert.ok(operation.read());
  room.clock_cursor={...cursor,trading_day:'2026-10-13',current_point:40};
  operation.reconcile(room.clock_cursor);
  assert.equal(operation.read(),null);
});
test('account and room scopes isolate pending records',()=>{
  const env=environment(),room={id:'room-a',clock_cursor:{...cursor}};
  mount(env,()=>({username:'teacher-a',room})).operation.begin('advance');
  assert.equal(mount(env,()=>({username:'teacher-b',room})).operation.read(),null);
  assert.equal(mount(env,()=>({username:'teacher-a',room:{...room,id:'room-b'}})).operation.read(),null);
});
test('late acknowledgement cannot clear a newer pending operation in another page',()=>{
  const env=environment(),room={id:'room-a',clock_cursor:{...cursor}};
  const first=mount(env,()=>({username:'teacher',room})).operation;
  const original=first.begin('advance');
  room.clock_cursor={...cursor,trading_day:'2026-10-13',current_point:40};
  const second=mount(env,()=>({username:'teacher',room})).operation;
  second.reconcile(room.clock_cursor);
  second.begin('clock-step');
  assert.equal(first.finish('late reply',original),false);
  assert.equal(second.read().action,'clock-step');
  assert.equal(second.read().cursor.current_point,40);
});
test('storage failure prevents begin; malformed record retains protection',()=>{
  const env=environment(),ctx=()=>({username:'teacher',room:{id:'room-a',clock_cursor:{...cursor}}});
  env.local.setItem=()=>{throw Error('storage unavailable');};
  const {operation}=mount(env,ctx);
  assert.throws(()=>operation.begin('advance'),/无法保存/);
  const malformed=environment();
  malformed.local.setItem('arena-training-operation-v1:teacher:room-a','broken-json');
  const protectedOperation=mount(malformed,ctx).operation;
  assert.equal(protectedOperation.read().invalid,true);
  assert.throws(()=>protectedOperation.begin('advance'),/已有推进结果/);
});
test('timeout makes exactly one request and never retries automatically',async()=>{
  let calls=0;
  const env=environment({},(_path,options)=>{
    calls++;
    return new Promise((_resolve,reject)=>options.signal.addEventListener('abort',()=>reject(Error('aborted'))));
  });
  await assert.rejects(env.api.request('/synthetic/advance',{method:'POST'},5),error=>error.code==='training_response_unknown');
  assert.equal(calls,1);
});
test('response body remains inside the transport deadline',async()=>{
  let calls=0;
  const env=environment({},async(_path,options)=>{
    calls++;
    return {json:()=>new Promise((_resolve,reject)=>options.signal.addEventListener('abort',()=>reject(Error('body aborted'))))};
  });
  await assert.rejects(env.api.request('/synthetic/advance',{method:'POST'},5),error=>error.code==='training_response_unknown');
  assert.equal(calls,1);
});
