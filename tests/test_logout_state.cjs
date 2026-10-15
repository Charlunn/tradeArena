// Actual shared logout helper with isolated storage/transport; no rendered UI score.
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('static/training-operation.js','utf8');
function environment(reply,{deadline=false,removeFailure=false,feedbackFailure=false}={}) {
  const scoped='arena-pending-order-v1:synthetic-room:synthetic-actor:synthetic-user';
  const progress='arena-training-operation-v1:synthetic-user:synthetic-room';
  const draft='arena-world-draft:synthetic-user:synthetic-room:12';
  const local=new Map([[scoped,'original unknown record'],[progress,'original pending cursor'],['elec-trade-arena-room-v1','old room session']]);
  const session=new Map([[draft,'original draft'],['arena-training-room-context:synthetic-user','original context'],['arena-management-token','synthetic-token'],['arena-management-username','synthetic-user'],['arena-training-session','1']]);
  const storage=map=>({getItem:key=>map.get(key)??null,setItem:(key,value)=>map.set(key,value),removeItem:key=>{if(removeFailure&&key==='arena-management-token')throw Error('synthetic storage failure');map.delete(key);}});
  const calls=[],timers=[],routes=[],feedback=[];let stops=0;
  const context={window:{},document:{body:{dataset:{}}},sessionStorage:storage(session),localStorage:storage(local),AbortController,
    setTimeout:(fn,ms)=>{timers.push(ms);return setTimeout(fn,deadline?5:ms);},clearTimeout,
    location:{replace:path=>routes.push(path)},fetch:(path,options)=>{calls.push({path,options});return reply(options);}};
  vm.runInNewContext(source,context);
  const options={token:'synthetic-token',stop:()=>{stops++;},feedback:value=>{feedback.push(value);if(feedbackFailure)throw Error('synthetic render failure');}};
  return {api:context.window.TrainingOperation,options,calls,timers,routes,feedback,local,session,scoped,progress,draft,stops:()=>stops};
}
function retained(env) {
  assert.equal(env.local.get(env.scoped),'original unknown record');
  assert.equal(env.local.get(env.progress),'original pending cursor');
  assert.equal(env.session.get(env.draft),'original draft');
  assert.equal(env.session.get('arena-training-room-context:synthetic-user'),'original context');
}
test('confirmed logout is one POST, stops immediately, keeps scoped records, consumes feedback once',async()=>{
  let resolve;
  const env=environment(()=>new Promise(yes=>{resolve=yes;}));
  const first=env.api.logout(env.options),second=env.api.logout(env.options);
  assert.equal(first,second);assert.equal(env.api.isLeaving(),true);assert.equal(env.stops(),1);
  assert.equal(env.calls.length,1);assert.equal(env.calls[0].path,'/api/manage/logout');
  assert.equal(env.calls[0].options.method,'POST');assert.equal(env.calls[0].options.headers.Authorization,'Bearer synthetic-token');
  assert.deepEqual(env.timers,[10000]);
  resolve({ok:true,status:200,json:async()=>({ok:true})});
  const result=await first;
  assert.equal(result.outcome,'confirmed');assert.equal(result.status,200);
  assert.equal(env.session.has('arena-management-token'),false);assert.equal(env.session.has('arena-training-session'),false);
  assert.equal(env.local.has('elec-trade-arena-room-v1'),false);retained(env);
  assert.deepEqual(env.routes,['/login']);assert.match(env.api.consumeLogoutFeedback(),/服务端已确认/);
  assert.equal(env.api.consumeLogoutFeedback(),'');
});
test('403 or an unconfirmed body clears local identity without claiming server logout',async()=>{
  for(const [status,body] of [[403,{error:'synthetic denied'}],[200,{ok:false}],[200,{}]]){
    const env=environment(async()=>({ok:status===200,status,json:async()=>body}));
    const result=await env.api.logout(env.options);
    assert.equal(result.outcome,'local-only');assert.equal(env.calls.length,1);retained(env);
    assert.match(env.api.consumeLogoutFeedback(),/服务端退出尚未确认/);
  }
});
test('unsettled response body obeys the 10-second deadline with no retry',async()=>{
  const env=environment(async options=>({ok:true,status:200,json:()=>new Promise((_yes,no)=>options.signal.addEventListener('abort',()=>no(Error('synthetic aborted body'))))}),{deadline:true});
  const result=await env.api.logout(env.options);
  assert.equal(result.outcome,'local-only');assert.equal(result.status,null);
  assert.deepEqual(env.timers,[10000]);assert.equal(env.calls.length,1);assert.deepEqual(env.routes,['/login']);retained(env);
});
test('transport error and feedback-render errors still perform local cleanup',async()=>{
  const env=environment(async()=>{throw Error('synthetic network failure');},{feedbackFailure:true});
  assert.equal((await env.api.logout(env.options)).outcome,'local-only');
  assert.equal(env.session.has('arena-management-token'),false);assert.deepEqual(env.routes,['/login']);retained(env);
});
test('storage cleanup failure is reported instead of claiming local logout',async()=>{
  const env=environment(async()=>({ok:true,status:200,json:async()=>({ok:true})}),{removeFailure:true});
  assert.equal((await env.api.logout(env.options)).outcome,'local-incomplete');
  assert.equal(env.session.get('arena-management-token'),'synthetic-token');
  assert.match(env.api.consumeLogoutFeedback(),/未完全清除/);retained(env);
});
test('login reads the saved result through the already-served shared script',async()=>{
  const html=fs.readFileSync('static/login.html','utf8');
  assert.ok(html.indexOf('/static/training-operation.js')<html.indexOf('/static/login.js'));
  const env=environment(async()=>({ok:false,status:403,json:async()=>({})}));
  await env.api.logout(env.options);
  const nodes=new Map([['login-message',{textContent:''}],['login-form',{addEventListener(){}}]]);
  vm.runInNewContext(fs.readFileSync('static/login.js','utf8'),{document:{getElementById:id=>nodes.get(id)},window:{TrainingOperation:env.api},location:{search:''},URLSearchParams,fetch:async()=>({json:async()=>({required:false})})});
  await Promise.resolve();
  assert.match(nodes.get('login-message').textContent,/服务端退出尚未确认/);
  assert.equal(env.session.has('arena-logout-result-v1'),false);
});
