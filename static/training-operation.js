/* Organizer progression only: preserve uncertainty; never retry automatically. */
(() => {
  'use strict';
  const actions = new Set(['start', 'advance', 'tick', 'clock-step', 'clock-end-trading']);
  const labels = {start:'开赛',advance:'推进到下一天',tick:'推进15分钟','clock-step':'推进一步','clock-end-trading':'结束交易阶段'};
  const cursorKeys = ['trading_day','is_trading_day','current_point','started','finished'];
  const sameCursor = (a,b) => !!a && !!b && cursorKeys.every(key => a[key] === b[key]);
  const copy = value => JSON.parse(JSON.stringify(value));
  let leaving=false, logoutTask=null;
  const logoutMessages={
    confirmed:'服务端已确认退出登录。',
    'local-only':'已清除本地登录状态；服务端退出尚未确认，请重新登录。',
    'local-incomplete':'本页操作已停止，但本地登录状态未完全清除；请关闭本页后重新登录。'
  };
  function consumeLogoutFeedback() {
    try {
      const result=sessionStorage.getItem('arena-logout-result-v1');
      sessionStorage.removeItem('arena-logout-result-v1');
      return logoutMessages[result]||'';
    } catch { return '无法读取退出结果，请重新登录。'; }
  }
  function logout({token,stop,feedback}={}) {
    if(logoutTask)return logoutTask;
    leaving=true;
    const tell=value=>{try{feedback?.(value);}catch{}};
    try{stop?.();}catch{}
    if(document.body)document.body.dataset.logoutState='waiting';
    tell('正在退出登录，本页交易和同步已停止…');
    logoutTask=(async()=>{
      let confirmed=false,status=null;
      try {
        const result=await request('/api/manage/logout',{
          method:'POST',headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})},body:'{}'
        },10000);
        status=result.response.status;
        confirmed=result.response.ok&&result.payload.ok===true;
      } catch {}
      let cleared=true;
      for(const key of ['arena-management-token','arena-management-username','arena-training-session']){
        try{sessionStorage.removeItem(key);}catch{cleared=false;}
      }
      try{localStorage.removeItem('elec-trade-arena-room-v1');}catch{cleared=false;}
      // Account/room-scoped unknown operations and drafts remain available to
      // their original owner. Never clear all storage or retry a business POST.
      const outcome=!cleared?'local-incomplete':confirmed?'confirmed':'local-only';
      let saved=false;
      try{sessionStorage.setItem('arena-logout-result-v1',outcome);saved=true;}catch{}
      if(document.body)document.body.dataset.logoutState=outcome;
      tell(logoutMessages[outcome]);
      location.replace('/login'+(saved?'':'?logout=feedback-unavailable'));
      return {outcome,status};
    })();
    return logoutTask;
  }
  function forEndpoint(record,endpoint) {
    let action=record.action,body=copy(record.body||{});
    if(action==='advance'&&body.steps!=null&&![1,96].includes(body.steps))
      throw new Error('原推进步数无法核实，未发送重试。');
    if(endpoint==='room') {
      if(action==='advance'){if(body.steps===1)action='tick';body={};}
    } else if(endpoint==='world') {
      if(action==='tick'){action='advance';body={steps:1};}
      else if(action==='advance')body={steps:body.steps??96};
    } else throw new Error('无效的推进入口，未发送重试。');
    return {action,body};
  }
  function context(account,room,requestedRoom) {
    const username=account?.username||sessionStorage.getItem('arena-management-username');
    if(!username)return {};
    if(account?.username)sessionStorage.setItem('arena-management-username',username);
    const key='arena-training-room-context:'+encodeURIComponent(username);
    if(room){const cached={id:room.id,clock_cursor:room.clock_cursor,revision:room.revision,training_end_day:room.training_end_day};sessionStorage.setItem(key,JSON.stringify(cached));return {username,room};}
    if(account){sessionStorage.removeItem(key);return {username,room:null};}
    try{const cached=JSON.parse(sessionStorage.getItem(key)||'null');return {username,room:!requestedRoom||cached?.id===requestedRoom?cached:null};}
    catch{return {username};}
  }
  async function request(path,options,timeoutMs=60000) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(),timeoutMs);
    try {
      const response = await fetch(path,{...options,signal:controller.signal});
      return {response,payload:await response.json()};
    } catch(error) {
      if(controller.signal.aborted) {
        const unknown = new Error(`等待响应超过${Math.ceil(timeoutMs/1000)}秒，操作或页面同步尚未确认；请核查，勿重复提交。`);
        unknown.code = 'training_response_unknown';
        throw unknown;
      }
      throw error;
    } finally { clearTimeout(timer); }
  }
  function mount(container,context,{busy,check,retry,confirmed}) {
    if(!container)return null;
    const status=document.createElement('p'),checkButton=document.createElement('button'),retryButton=document.createElement('button');
    status.setAttribute('role','status');status.setAttribute('aria-live','polite');
    for(const button of [checkButton,retryButton]){button.type='button';button.className='outline';}
    checkButton.textContent='核查已提交状态';retryButton.textContent='核查后重试本次推进';
    container.replaceChildren(status,checkButton,retryButton);
    let checkedKey='',checking=false,notice='',checkRecord=null,autoIdentity='',autoAttempts=0,autoAfter=0,autoStopped=false,displayScope='';
    const identity=p=>p&&!p.invalid?JSON.stringify([p.username,p.room,p.action,p.started_at,p.body.steps??null,p.cursor]):'';
    const sameRecord=(a,b)=>!!identity(a)&&identity(a)===identity(b);
    function armAuto(record){autoIdentity=identity(record);autoAttempts=0;autoAfter=Date.now()+1000;autoStopped=false;}
    const key=()=>{const ctx=context();return ctx?.username&&ctx.room?.id?'arena-training-operation-v1:'+encodeURIComponent(ctx.username)+':'+encodeURIComponent(ctx.room.id):null;};
    function read() {
      const scoped=key();if(!scoped)return null;
      try {
        const value=JSON.parse(localStorage.getItem(scoped)||'null');if(!value)return null;
        const ctx=context();
        if(value.version!==1||value.username!==ctx.username||value.room!==ctx.room.id||!actions.has(value.action)||
           !value.cursor||!cursorKeys.every(name=>Object.hasOwn(value.cursor,name))||!value.body||
           typeof value.body!=='object'||Array.isArray(value.body)||!Number.isFinite(value.started_at))
          return {invalid:true};
        return value;
      } catch { return {invalid:true}; }
    }
    function write(value) {
      const scoped=key();if(!scoped)throw new Error('房间状态尚未就绪，未发送推进。');
      try{localStorage.setItem(scoped,JSON.stringify(value));}
      catch{throw new Error('无法保存推进待核查状态，未发送新的推进。');}
    }
    function finish(message,record=read()) {
      try{
        const scoped=record?.username&&record?.room?'arena-training-operation-v1:'+encodeURIComponent(record.username)+':'+encodeURIComponent(record.room):key();
        const stored=JSON.parse(localStorage.getItem(scoped)||'null');
        // A late reply belongs to its original request, never a newer pending
        // operation created in another page after an authoritative read.
        if(stored&&!sameRecord(stored,record))return false;
        localStorage.removeItem(scoped);checkedKey='';notice=message;draw();return true;
      }
      catch{notice='已收到状态，但待核查记录未能清理。请保留本页并重新核查。';draw();return false;}
    }
    function begin(action,body={}) {
      if(read())throw new Error('已有推进结果待核查，尚未发送新的推进。');
      const ctx=context();
      if(!ctx?.room?.clock_cursor)throw new Error('缺少服务端推进状态，请重新读取房间；未发送推进。');
      const pending={version:1,username:ctx.username,room:ctx.room.id,action,cursor:copy(ctx.room.clock_cursor),
        revision:ctx.room.revision,body:body.steps==null?{}:{steps:body.steps},started_at:Date.now()};
      if(!actions.has(action))throw new Error('无效的推进操作。');
      const room=ctx.room;
      if(action==='advance'&&body.steps!==1)pending.display_label=room.training_end_day&&pending.cursor.trading_day>=room.training_end_day?'完成最后交割并结束本局':'完成交割并进入下一训练日';
      write(pending);checkedKey='';notice='';armAuto(pending);draw();return pending;
    }
    function reconcile(cursor,record=read()) {
      const pending=read();if(!pending||pending.invalid||!cursor)return;
      if(!sameRecord(record,pending))return;
      if(checking&&!sameRecord(checkRecord,pending))return;
      if(!sameCursor(pending.cursor,cursor)) {
        if(finish('已核实房间状态变化：'+cursor.trading_day+'，第'+cursor.current_point+'/96点。请核对当前进度；旧状态不能再次推进。',pending))confirmed?.(cursor,pending);
      } else {
        checkedKey=key();notice=pending.acknowledged?'已读取服务端，但本页尚未核实新状态；请继续核查，不能重发已确认操作。':'已读取服务端，原状态尚未变化。如需重试，只能重试本次原状态；服务端会拒绝重复推进。';draw();
      }
    }
    function acknowledge(record) {
      const pending=read();
      if(!sameRecord(pending,record))return false;
      write({...pending,acknowledged:true});checkedKey='';armAuto(pending);
      notice='服务端已确认'+labels[pending.action]+'；正在读取并显示最新房间状态，勿重复提交。';draw();return true;
    }
    function repeat() {
      const pending=read(),ctx=context();
      if(pending?.acknowledged)throw new Error('服务端已确认本次操作，请继续核查页面同步；不能重发。');
      if(!pending||pending.invalid||checkedKey!==key()||!sameCursor(pending.cursor,ctx?.room?.clock_cursor))
        throw new Error('请先核查服务端当前状态，未发送重试。');
      checkedKey='';notice='';draw();return pending;
    }
    function failed(error,record=read()) {
      if(!record||record.invalid||!sameRecord(record,read()))return;
      if(read()?.acknowledged){checkedKey='';autoStopped=[400,401,403,404,409].includes(error.status)&&!error.restoring;notice=autoStopped?`服务端已确认操作；随后读取被拒绝（HTTP ${error.status}），自动核查已停止，原记录保留。请核对登录与权限，勿重发。`:'服务端已确认操作，页面同步尚未完成；请继续核查，勿重复提交。';draw();}
      else if([400,401,403,404,409].includes(error.status))finish('服务端拒绝本次请求：'+error.message+' 请核对当前进度。',record);
      else {checkedKey='';notice='响应尚未确认；请核查已提交状态。时间仅为等待时长，不代表服务端仍在计算。';armAuto(record);draw();}
    }
    function draw() {
      if(leaving)return;
      const scope=key();
      if(scope!==displayScope){displayScope=scope;notice='';checkedKey='';autoIdentity='';autoAttempts=0;autoAfter=0;autoStopped=false;}
      const pending=read();container.hidden=!pending&&!notice;
      if(!pending){status.textContent=notice;checkButton.hidden=true;retryButton.hidden=true;return;}
      checkButton.hidden=false;checkButton.disabled=checking||busy();
      retryButton.hidden=!!pending.invalid||!!pending.acknowledged;retryButton.disabled=busy()||checking||checkedKey!==key();
      if(pending.invalid){status.textContent='推进待核查记录无法读取。新的推进已锁定，请联系组织者核查原状态。';return;}
      const seconds=Math.max(0,Math.floor((Date.now()-pending.started_at)/1000));
      const elapsed=Math.floor(seconds/60)+'分'+String(seconds%60).padStart(2,'0')+'秒';
      const operation=pending.display_label||(pending.action==='advance'&&pending.body.steps===1?'推进15分钟':labels[pending.action]);
      status.textContent=operation+' · 原状态 '+pending.cursor.trading_day+' 第'+pending.cursor.current_point+'/96点 · 已等待 '+elapsed+'。'+
        (checking?'正在核查服务端已提交状态。':pending.acknowledged?'已确认处理，页面同步待核查；刷新不会解除保护。':busy()?'正在等待响应，勿重复提交。':'结果待核查，刷新页面不会解除本次保护。')+' '+notice;
    }
    async function checkNow(automatic=false){
      const record=read();if(leaving||checking||busy()||!record||record.invalid)return false;
      checking=true;checkRecord=record;if(automatic)autoAttempts++;draw();
      try{await check();return true;}
      catch(error){
        if(sameRecord(record,read())){checkedKey='';autoStopped=!(error.restoring||['room_restoring','room_restore_busy'].includes(error.code));notice=autoStopped?([400,401,403,404,409].includes(error.status)?`核查被拒绝（HTTP ${error.status}）：${error.message}。自动核查已停止，原操作记录保留；请核对登录与房间权限。`:`核查读取或显示失败：${error.message}。自动核查已停止，原待核查状态保留，未重发操作。`):'房间正在恢复，原操作记录保留；仅核查状态，不重发推进。';}
        return false;
      }finally{
        checking=false;checkRecord=null;
        if(sameRecord(record,read())&&automatic&&!autoStopped){autoAfter=Date.now()+Math.min(8000,1000*2**autoAttempts);if(autoAttempts>=4){autoStopped=true;notice='自动核查4次仍未确认新状态，已暂停；原操作保留，请手动继续核查。';}}
        draw();
      }
    }
    checkButton.onclick=()=>checkNow(false);
    retryButton.onclick=()=>{if(retryButton.disabled)return;const pending=read();if(pending&&!pending.invalid)retry(pending);};
    const timer=setInterval(()=>{
      draw();const pending=read();
      if(!autoIdentity&&pending&&!pending.invalid)armAuto(pending);
      if(!leaving&&!document.hidden&&!checking&&!busy()&&!autoStopped&&identity(pending)===autoIdentity&&Date.now()>=autoAfter)void checkNow(true);
    },1000);
    window.addEventListener('pagehide',()=>clearInterval(timer));
    draw();
    return {read,begin,repeat,reconcile,acknowledge,failed,draw,finish,sameCursor,check:checkNow,isChecking:()=>checking};
  }
  window.TrainingOperation={actions,request,mount,sameCursor,context,forEndpoint,logout,consumeLogoutFeedback,isLeaving:()=>leaving};
})();
