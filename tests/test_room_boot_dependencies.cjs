// Page-declared dependencies plus the actual initialization function; not a GUI score.
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
test('the room page declares the helper needed to start its account read and show a read failure',async()=>{
  const html=fs.readFileSync('static/room.html','utf8'),source=fs.readFileSync('static/room.js','utf8');
  const scripts=[...html.matchAll(/<script\b[^>]*src="([^"]+)"[^>]*>/g)].map(match=>match[1]);
  const status={textContent:''},messages=[],calls=[];
  const ctx={window:{},document:{body:{dataset:{}}},sessionStorage:{getItem:()=> 'synthetic-token'},localStorage:{getItem:()=>null},
    state:{},STORAGE:'elec-trade-arena-room-v1',requestedRoom:'synthetic-room',
    $:()=>status,notice:message=>messages.push(message),location:{replace(){throw Error('unexpected navigation');}},
    fetch:async(path,options)=>{calls.push({path,options});return {status:403,ok:false,json:async()=>({error:'synthetic read failure'})};}};
  vm.createContext(ctx);
  for(const path of scripts.slice(0,scripts.indexOf('/static/room.js'))){
    vm.runInContext(fs.readFileSync('.'+path,'utf8'),ctx,{filename:path});
  }
  const isLeaving=source.split('\n').find(line=>line.startsWith('const isLeaving='));
  const start=source.indexOf('async function restoreRoomSession()'),end=source.indexOf('\nrestoreRoomSession();',start);
  vm.runInContext(isLeaving+'\n'+source.slice(start,end),ctx);
  await ctx.restoreRoomSession();
  assert.equal(calls.length,1);
  assert.equal(calls[0].path,'/api/manage/overview?room_id=synthetic-room');
  assert.equal(calls[0].options.headers.Authorization,'Bearer synthetic-token');
  assert.equal(ctx.state.syncUnavailable,true);
  assert.match(status.textContent,/房间连接失败：synthetic read failure/);
  assert.deepEqual(messages,['房间连接失败：synthetic read failure']);
});
test('unmodified room HTML and every declared production script initialize with the real helper',async()=>{
  const html=fs.readFileSync('static/room.html','utf8'),nodes=new Map(),calls=[],intervals=[];
  class Element {
    constructor(){this.textContent='';this.dataset={};this.handlers=new Map();this.classList={add(){},remove(){},toggle(){}};}
    addEventListener(type,handler){this.handlers.set(type,handler);}
    querySelectorAll(){return [];}
    insertAdjacentHTML(){}
    replaceChildren(){}
  }
  for(const [,id] of html.matchAll(/\bid="([^"]+)"/g))nodes.set(id,new Element());
  const queryNodes=new Map(['.system-sidebar nav','.workspace-tab','.workspace-home','.shell','.breadcrumb'].map(selector=>[selector,new Element()]));
  const ctx={TextEncoder:require('node:util').TextEncoder,TextDecoder:require('node:util').TextDecoder,ResizeObserver:class{observe(){}},window:{addEventListener(){}},document:{body:new Element(),hidden:false,addEventListener(){},getElementById:id=>nodes.get(id)||null,
      querySelector:selector=>queryNodes.get(selector)||null,querySelectorAll:()=>[]},
    sessionStorage:{getItem:()=> 'synthetic-token'},localStorage:{getItem:()=>null},URLSearchParams,
    location:{search:'?room=synthetic-room&hour=0&delivery_day=2026-10-14',hash:'',replace(){throw Error('unexpected navigation');}},
    setInterval:fn=>{intervals.push(fn);return intervals.length;},clearInterval(){},setTimeout:()=>1,clearTimeout(){},
    fetch:async(path,options)=>{calls.push({path,options});return {status:403,ok:false,json:async()=>({error:'synthetic read failure'})};}};
  vm.createContext(ctx);
  for(const [,attrs,inline] of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)){
    const path=attrs.match(/\bsrc="([^"]+)"/)?.[1];
    // Use precisely the scripts in the actual page, with their original code.
    vm.runInContext(path?fs.readFileSync('.'+path,'utf8'):inline,ctx,{filename:path||'room.html:inline'});
  }
  await new Promise(setImmediate);
  for(const method of ['isLeaving','logout','consumeLogoutFeedback','request'])assert.equal(typeof ctx.window.TrainingOperation?.[method],'function',method);
  assert.equal(calls.length,1);assert.equal(calls[0].path,'/api/manage/overview?room_id=synthetic-room');
  assert.match(nodes.get('room-status').textContent,/房间连接失败：synthetic read failure/);
  assert.match(nodes.get('notice').textContent,/房间连接失败：synthetic read failure/);
  assert.equal(intervals.length,1);await intervals[0]();
  await nodes.get('room-refresh').handlers.get('click')();
  assert.equal(calls.length,1);
});
