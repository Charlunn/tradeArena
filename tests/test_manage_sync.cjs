// Actual management control-flow checks with fake transport/DOM; not GUI acceptance.
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('static/manage.js','utf8');
const loadSource=source.slice(source.indexOf('  function load('),source.indexOf("  $('restore-check').onclick"));
const actionSource=source.slice(source.indexOf('  async function runTrainingAction('),source.indexOf("  for(const [id,action] of [['manage-ai'"));
function context(extra={}) {
  const messages=[],nodes=new Map();
  const ctx={messages,liveRoom:null,stopLive:null,overview:null,restoreTimer:null,loadTask:null,trainingBusy:false,isLeaving:()=>false,
    clockButtons:['start-room'],clearTimeout(){},setTimeout(){return 1;},URLSearchParams,
    location:{search:''},window:{connectRoomLive:()=>()=>{},ArenaUnit:{get:()=>null},TrainingStatus:{render(){}}},document:{},friendlyError:x=>x,
    $:id=>{if(!nodes.has(id))nodes.set(id,{textContent:'',disabled:false,hidden:false,removeAttribute(){},before(){}});return nodes.get(id);},
    message:(value,error)=>messages.push({value,error}),renderClock(){},
    trainingOperation:{read:()=>null,draw(){},failed(){},reconcile(){}},...extra};
  vm.createContext(ctx);return ctx;
}
test('concurrent management reads await the same request; read failure propagates',async()=>{
  let calls=0,reject;
  const ctx=context({api:()=>{calls++;return new Promise((_resolve,no)=>{reject=no;});}});
  vm.runInContext(loadSource,ctx);
  const first=ctx.load(),second=ctx.load();
  assert.equal(first,second);assert.equal(calls,1);
  reject(Error('synthetic body timeout'));
  await assert.rejects(first,/synthetic body timeout/);
  assert.equal(ctx.loadTask,null);
  assert.ok(ctx.messages.some(m=>m.error&&m.value==='synthetic body timeout'));
});
test('render failure propagates without resolving the stored pending operation',async()=>{
  let reconciles=0;
  const ctx=context({api:async()=>({account:{name:'Teacher',role:'admin'},room:{clock_cursor:{started:true}}}),
    renderAdmin:()=>{throw Error('synthetic render failure');},
    trainingOperation:{read:()=>null,reconcile(){reconciles++;}}});
  vm.runInContext(loadSource,ctx);
  await assert.rejects(ctx.load(),/synthetic render failure/);
  assert.equal(reconciles,0);
});
test('post-action synchronization reads again after an older in-flight read',async()=>{
  const replies=[];
  const ctx=context({api:()=>new Promise(resolve=>replies.push(resolve)),renderAdmin(){}});
  vm.runInContext(loadSource,ctx);
  const old=ctx.load(),fresh=ctx.load(true);
  assert.equal(replies.length,1);
  replies[0]({account:{name:'Teacher',role:'admin'},room:null});
  await old;
  assert.equal(replies.length,2);
  replies[1]({account:{name:'Teacher',role:'admin'},room:null});
  await fresh;
});
test('accepted start plus failed synchronization shows failure, never success or resubmission',async()=>{
  let operations=0;
  const ctx=context({load:async()=>{throw Error('synthetic overview failure');}});
  vm.runInContext(actionSource,ctx);
  await ctx.runTrainingAction(async()=>{operations++;return {started:true};},'正在开赛','success marker');
  assert.equal(operations,1);
  assert.ok(ctx.messages.some(m=>m.error&&/操作已确认，页面同步失败/.test(m.value)));
  assert.ok(!ctx.messages.some(m=>m.value==='success marker'));
  assert.equal(ctx.trainingBusy,false);
});
test('an accepted operation cannot show full success while the original cursor remains',async()=>{
  let pending=null,operations=0;
  const ctx=context({load:async()=>{},trainingOperation:{read:()=>pending,draw(){},failed(){}}});
  vm.runInContext(actionSource,ctx);
  await ctx.runTrainingAction(async()=>{operations++;pending={acknowledged:true};return {started:true};},'正在开赛','success marker');
  assert.equal(operations,1);
  assert.ok(ctx.messages.some(m=>m.error&&/尚未核实新状态/.test(m.value)));
  assert.ok(!ctx.messages.some(m=>m.value==='success marker'));
});
test('management read arriving during logout cannot render or reconcile the old account',async()=>{
  let resolve,leaving=false,renders=0,reconciles=0;
  const ctx=context({isLeaving:()=>leaving,api:()=>new Promise(yes=>{resolve=yes;}),renderAdmin:()=>renders++,trainingOperation:{read:()=>null,reconcile:()=>reconciles++}});
  vm.runInContext(loadSource,ctx);
  const pending=ctx.load();leaving=true;
  resolve({account:{name:'Teacher',role:'admin'},room:{clock_cursor:{started:true}}});
  assert.equal(await pending,false);assert.equal(ctx.overview,null);assert.equal(renders,0);assert.equal(reconciles,0);
  assert.equal(await ctx.load(),false);
});
test('training action settling during logout cannot read again or reenable controls',async()=>{
  let resolve,leaving=false,reads=0;
  const ctx=context({isLeaving:()=>leaving,load:async()=>{reads++;}});
  vm.runInContext(actionSource,ctx);
  const pending=ctx.runTrainingAction(()=>new Promise(yes=>{resolve=yes;}),'pending','success marker');
  leaving=true;resolve({started:true});await pending;
  assert.equal(reads,0);assert.equal(ctx.$('start-room').disabled,true);assert.equal(ctx.trainingBusy,false);
  assert.ok(!ctx.messages.some(m=>m.value==='success marker'));
});
