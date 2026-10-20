// Execute production page functions/callbacks with isolated transport. No GUI acceptance.
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const sources=Object.fromEntries(['manage','world','room'].map(name=>[name,fs.readFileSync('static/'+name+'.js','utf8')]));
const slice=(text,start,end)=>text.slice(text.indexOf(start),text.indexOf(end,text.indexOf(start)));
test('each page refuses new requests after logout and rejects late response bodies',async()=>{
  for(const name of ['manage','world','room']){
    let leaving=false,calls=0,resolveBody,bodyStarted;
    const started=new Promise(yes=>{bodyStarted=yes;});
    const request=async()=>{calls++;return {ok:true,status:200,json:()=>new Promise(yes=>{resolveBody=yes;bodyStarted();})};};
    const ctx={token:'synthetic-token',isLeaving:()=>leaving,state:{session:{token:'synthetic-room-token'}},trainingOperation:{read:()=>null},
      fetch:request,window:{ArenaUnit:{headers:()=>({})},TrainingOperation:{request:async(path,options)=>{const response=await request(path,options);return {response,payload:await response.json()};}}}};
    const start=name==='room'?'async function api(':'  async function api(';
    const end={manage:'  function enterRoom(',world:'  function validISOCalendarDay(',room:'function saveSession('}[name];
    vm.createContext(ctx);vm.runInContext(slice(sources[name],start,end),ctx);
    const pending=ctx.api('/synthetic-read');await started;
    leaving=true;resolveBody({room:{id:'synthetic-room'}});
    await assert.rejects(pending,/正在退出登录/);
    await assert.rejects(ctx.api('/synthetic-read'),/正在退出登录/);assert.equal(calls,1,name);
  }
});
test('world read arriving after logout leaves the previous snapshot and controls untouched',async()=>{
  let leaving=false,resolve,calls=0;
  const original={room:{id:'synthetic-room'},own:{actor:'synthetic-actor'}};
  const ctx={isLeaving:()=>leaving,reading:false,readSettled:Promise.resolve(),mutationSerial:0,roomId:'synthetic-room',deliveryDay:null,data:original,view:'enterprise',URLSearchParams,trainingOperation:null,
    validISOCalendarDay:()=>true,api:()=>{calls++;return new Promise(yes=>{resolve=yes;});}};
  vm.createContext(ctx);vm.runInContext(slice(sources.world,'  async function load(','  function setBusy('),ctx);
  const pending=ctx.load();leaving=true;resolve({room:{id:'other-synthetic-room'}});await pending;
  assert.equal(ctx.data,original);assert.equal(ctx.reading,false);
  assert.equal(await ctx.load(),false);assert.equal(calls,1);
});
test('room read arriving after logout does not redraw, repoll or change synchronization status',async()=>{
  let leaving=false,resolve,calls=0,renders=0;
  const ctx={isLeaving:()=>leaving,state:{session:{id:'synthetic-room'},selectedDay:'2026-10-12',busy:false,polling:false,syncUnavailable:true},
    fetchRoom:()=>{calls++;return new Promise(yes=>{resolve=yes;});},render:()=>renders++};
  vm.createContext(ctx);vm.runInContext(slice(sources.room,'async function refresh()','async function selectDeliveryDay('),ctx);
  const pending=ctx.refresh();leaving=true;resolve({id:'synthetic-room'});
  assert.equal(await pending,false);assert.equal(renders,0);assert.equal(ctx.state.syncUnavailable,true);assert.equal(ctx.state.polling,false);
  assert.equal(await ctx.refresh(),false);assert.equal(calls,1);
});
test('logout callbacks stop page polling before the request and disable existing controls',()=>{
  for(const name of ['manage','world','room']){
    const controls=[{disabled:false},{disabled:false}],cleared=[];let callback;
    const ctx={token:'synthetic-token',timer:31,memberTimer:32,restoreTimer:33,roomTimer:34,mutationSerial:4,state:{revision:5},
      sessionStorage:{getItem:()=> 'synthetic-token'},clearInterval:id=>cleared.push(id),clearTimeout:id=>cleared.push(id),
      document:{querySelectorAll:()=>controls},message(){},notice(){},
      $:()=>({textContent:'',addEventListener:(_event,fn)=>{callback=fn;}}),on:(_id,_event,fn)=>{callback=fn;},
      window:{TrainingOperation:{logout:options=>{options.stop();}}}};
    const line=sources[name].split('\n').find(line=>line.includes(name==='manage'?"$('logout').onclick=":name==='world'?"on('world-logout','click'":"$('room-logout').addEventListener"));
    if(name==='manage'){const button={};ctx.$=()=>button;vm.createContext(ctx);vm.runInContext(line,ctx);callback=button.onclick;}
    else{vm.createContext(ctx);vm.runInContext(line,ctx);}
    callback();assert.ok(controls.every(node=>node.disabled),name);
    assert.deepEqual(cleared,{manage:[33,32],world:[31],room:[34]}[name]);
    if(name==='world')assert.equal(ctx.mutationSerial,5);
    if(name==='room')assert.equal(ctx.state.revision,6);
  }
});
test('pending-order read failing during logout retains its record without restoring controls or overwriting feedback',async()=>{
  let leaving=false,callback,reject,persisted=0;
  const attempt={room:'synthetic-room',actor:'synthetic-actor',username:'synthetic-user',checked:false};
  const button={id:'pending-read',disabled:false,isConnected:true,closest(){return this;}};
  const feedback={textContent:'logout feedback'},end={disabled:true};
  const ctx={isLeaving:()=>leaving,state:{pendingAttempt:attempt,session:{id:attempt.room},busy:false},persistPending:()=>persisted++,fetchRoom:()=>new Promise((_yes,no)=>{reject=no;}),
    $:id=>id==='fusion-room-modal-content'?{addEventListener:(_type,fn)=>{callback=fn;}}:id==='pending-read-feedback'?feedback:id==='pending-end'?end:null};
  vm.createContext(ctx);
  vm.runInContext(sources.room.slice(sources.room.lastIndexOf("$('fusion-room-modal-content').addEventListener('click'"),sources.room.indexOf("$('room-detail-box').addEventListener('click'")),ctx);
  const pending=callback({target:button});leaving=true;reject(Error('synthetic logout'));await pending;
  assert.equal(button.disabled,true);assert.equal(feedback.textContent,'logout feedback');assert.equal(ctx.state.pendingAttempt,attempt);assert.equal(attempt.checked,false);assert.equal(persisted,1);
});
