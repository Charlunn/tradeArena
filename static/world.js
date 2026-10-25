(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  let liveRoom=null,stopLive=null;
  const token = sessionStorage.getItem('arena-management-token');
  const isLeaving=()=>window.TrainingOperation.isLeaving();
  if (!token) { location.replace('/login'); return; }
  const view = document.body.dataset.worldView;
  const routes = {public:'/world',trade:'/room',enterprise:'/enterprise',organizer:'/manage/world'};
  const params = new URLSearchParams(location.search);
  let roomId = params.get('room')||params.get('room_id'), deliveryDay=params.get('delivery_day'), selectedHour = Math.max(0,Math.min(23,Number(params.get('hour')) || 0));
  let archiveDownloading=false, decisionDownloading=false, pendingOrder=null;
  let data, busy=false, reading=false, planDraft=null, mutationSerial=0, readSettled=Promise.resolve(), syncUnavailable=false, readFailure=null, syncTerminal=false, syncControls=[], busyControls=[];
  const trainingOperation=window.TrainingOperation.mount($('world-training-operation'),()=>window.TrainingOperation.context(data?.account,data?.room,roomId),{
    busy:()=>busy,check:async()=>{const ok=await load(true);if(ok===false&&readFailure)throw readFailure;},confirmed:()=>message('最新房间进度已同步。','','sync'),retry:pending=>act(pending.action,pending.body,true)
  });
  const safe=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt=(value,digits=3)=>value!==null&&value!==undefined&&value!==''&&Number.isFinite(Number(value))?Number(value).toLocaleString('zh-CN',{minimumFractionDigits:digits,maximumFractionDigits:digits}):'—';
  const signedMoney=value=>`${Number(value)<0?'−':'+'} ${fmt(Math.abs(Number(value)),2)}`;
  const period=hour=>`${String(hour).padStart(2,'0')}:00–${String(hour+1).padStart(2,'0')}:00`;
  const interval=step=>`${String(Math.floor(step/4)).padStart(2,'0')}:${String(step%4*15).padStart(2,'0')}`;
  const secondsText=value=>{if(value==null||!Number.isFinite(Number(value)))return '—';const n=Math.max(0,Math.ceil(Number(value)));return `${Math.floor(n/60)}分${String(n%60).padStart(2,'0')}秒`;};
  const phaseText=value=>({preparation:'开盘准备',trading:'交易阶段',delivery:'物理交割',review:'复核与日结算',waiting:'待开赛'})[value]||value||'待开赛';
  const nodes={west:'西部',central:'中部',east:'东部'};
  const names={normal:'正常供需',cloudy:'午间阴云',outage:'午间火电故障',congested:'线路收紧',tight:'供电紧张：故障与线路收紧',light_load:'低负荷情景'};
  const orderStatus={open:'未成交/部分成交',filled:'全部成交',cancelled:'已撤销',expired:'已到期'};
  const settlementStatus=value=>({provisional:'暂计',final:'已最终结算',pending_reference:'待参考价结算',not_required:'无需调整',not_started:'尚未交割'})[value]||value||'状态待核实';
  const rowFinal=(own,row)=>{const month=own?.financial_status?.months?.find(m=>m.month===String(row.day||'').slice(0,7));return !!(month?month.calendar_month_finalized:own?.financial_status?.calendar_month_finalized)&&!row.recovery_pending&&['final','not_required'].includes(row.settlement_status);};
  const contractPriceSource=value=>({initial_contract:'初始合同',opening_contract:'初始合同',opening_unsigned_forecast_synthetic:'已确认合成初始合同',trade:'成交合同',market_trade:'市场成交',own_contract:'本人合同价',reference:'合同参考价',missing:'缺少合同参考价',missing_reference:'缺少合同参考价'})[value]||value||'未提供';
  const text=(id,value)=>{if(!isLeaving()&&$(id))$(id).textContent=value;};
  const html=(id,value)=>{if(!isLeaving()&&$(id))$(id).innerHTML=value;};
  const hide=(id,value)=>{if(!isLeaving()&&$(id))$(id).hidden=value;};
  const disable=(id,value)=>{if(!isLeaving()&&$(id))$(id).disabled=value;};
  const on=(id,event,handler)=>{if($(id))$(id).addEventListener(event,handler);};
  const message=(value,kind='',source='action',leavingFeedback=false)=>{if(isLeaving()&&!leavingFeedback)return;$('world-message').textContent=value;$('world-message').className=kind;$('world-message').dataset.source=source;};
  const marketState=room=>room.market_state||(room.completed?'completed':!room.started?'waiting':room.clock?.phase&&room.clock.phase!=='trading'?room.clock.phase:room.is_trading_day===false?'non_trading_day':!room.earliest_delivery?'no_delivery_window':'open');
  const marketLabel=room=>({completed:'已结束',waiting:'待开赛',preparation:'开赛准备',delivery:'物理交割中',review:'复核与日结算',non_trading_day:'休市（非交易日）',no_delivery_window:'本交易日无可申报交割日',open:'合约交易中'})[marketState(room)]||'状态待核';
  function syncFeedback(value){syncUnavailable=true;document.body.dataset.worldSync='unavailable';message(value,'error','sync');if(!syncControls.length)syncControls=[...document.querySelectorAll('button,input,select')].filter(node=>!['world-refresh','world-logout'].includes(node.id)&&!node.closest('.training-operation')).map(node=>({node,disabled:busyControls.find(control=>control.node===node)?.disabled??node.disabled}));syncControls.forEach(({node})=>{node.disabled=true;});if(!data?.room){hide('world-empty',false);text('world-empty',value);} }
  function link(target,hour=selectedHour,id=roomId) {
    const query=new URLSearchParams();if(id)query.set('room',id);if(hour!=null)query.set('hour',hour);
    if(deliveryDay||data?.room?.delivery_day)query.set('delivery_day',deliveryDay||data.room.delivery_day);
    window.ArenaUnit.addTo(query);
    return routes[target]+(query.size?'?'+query:'');
  }
  function bindContext() {
    if(roomId){const url=new URL(location.href);url.searchParams.set('room',roomId);url.searchParams.set('hour',selectedHour);history.replaceState(null,'',url);}
    document.querySelectorAll('[data-world-link]').forEach(a=>{a.href=link(a.dataset.worldLink);a.classList.toggle('active',a.dataset.worldLink===view);});
    $('world-management').href='/manage'+(roomId?'?'+window.ArenaUnit.addTo(new URLSearchParams({world:roomId,...(deliveryDay?{delivery_day:deliveryDay}:{}),hour:String(selectedHour)})):'');
    if($('world-risk-trade'))$('world-risk-trade').href=link('trade');
    if($('world-order-enterprise'))$('world-order-enterprise').href=link('enterprise');
  }
  async function api(path,body,progression=false) {
    if(isLeaving())throw new Error('正在退出登录，本页操作已停止。');
    const options={method:body===undefined?'GET':'POST',headers:{...window.ArenaUnit.headers(),'Content-Type':'application/json',Authorization:`Bearer ${token}`},...(body===undefined?{}:{body:JSON.stringify(body)})};
    const {response,payload}=progression||trainingOperation?.read()?await window.TrainingOperation.request(path,options):await fetch(path,options).then(async response=>({response,payload:await response.json()}));
    if(isLeaving())throw new Error('正在退出登录，本页操作已停止。');
    if(response.status===202||payload.code==='room_restoring'){const error=new Error('房间正在恢复，交易暂不可用。'+window.RoomRecovery.describe(payload.restoring));error.status=202;error.restoring=true;throw error;}
    if(!response.ok){const error=new Error(payload.error||`请求失败（${response.status}），请刷新核对。`);error.status=response.status;error.code=payload.code;throw error;}
    return payload;
  }
  function validISOCalendarDay(value){if(!/^\d{4}-\d{2}-\d{2}$/.test(value)||Number(value.slice(0,4))<1)return false;const parsed=new Date(value+'T00:00:00Z');return Number.isFinite(parsed.getTime())&&parsed.toISOString().slice(0,10)===value;}
  async function load(force=false) {
    if(isLeaving())return false;
    if(reading){if(!force)return;await readSettled;return load(true);}
    reading=true;let finishRead;readSettled=new Promise(resolve=>{finishRead=resolve;});
    const serial=mutationSerial;
    const pendingAtRead=trainingOperation?.read();
    try {
      const query=new URLSearchParams({view});
      if(roomId)query.set('room_id',roomId);
      if(deliveryDay||data?.room?.delivery_day)query.set('delivery_day',deliveryDay||data.room.delivery_day);
      let invalidDate=false;
      if(query.has('delivery_day')&&!validISOCalendarDay(query.get('delivery_day'))){
        if(!roomId||query.get('room_id')!==roomId){const error=new Error('交割日格式无效，请指定房间并重新选择合法日期。');error.dateInput=true;throw error;}
        query.delete('delivery_day');invalidDate=true;
      }
      let payload;
      try{payload=await api(`/api/world?${query}`);}
      catch(error){
        if(error.status!==400||error.message!=='交割日超出本场范围'||!query.has('delivery_day')||!roomId||query.get('room_id')!==roomId)throw error;
        if(isLeaving()||serial!==mutationSerial)return;
        query.delete('delivery_day');
        payload=await api(`/api/world?${query}`);
        if(isLeaving()||serial!==mutationSerial)return;
        deliveryDay=payload.room?.delivery_day||null;
        const current=new URL(location.href);if(deliveryDay)current.searchParams.set('delivery_day',deliveryDay);else current.searchParams.delete('delivery_day');history.replaceState(null,'',current);
        message('交割日超出本场范围，已恢复本房间合法日期；可直接重新选择日期。','error','date');
      }
      if(isLeaving()||serial!==mutationSerial)return;
      if(invalidDate){deliveryDay=payload.room?.delivery_day||null;const current=new URL(location.href);if(deliveryDay)current.searchParams.set('delivery_day',deliveryDay);else current.searchParams.delete('delivery_day');history.replaceState(null,'',current);message('交割日格式无效，已恢复本房间合法日期；可直接重新选择日期。','error','date');}
      data=payload;window.ArenaUnit.mount(data.units,data.viewer?.actor,$('world-own-help'),()=>busy||!!pendingOrder||!!planDraft);syncUnavailable=false;readFailure=null;syncTerminal=false;syncControls.forEach(({node,disabled})=>{if(node.isConnected)node.disabled=disabled;});syncControls=[];document.body.dataset.worldSync='ready';if($('world-message').dataset.source==='sync')message('','','sync');if(data.room){roomId=data.room.id;deliveryDay=deliveryDay||data.room.delivery_day;const c=data.room.clock;data.room.started=data.room.started??!!(c&&c.phase!=='waiting');data.room.closed=data.room.closed??(marketState(data.room)!=='open');data.room.steps=Number(data.room.steps??c?.point??0);const start=new Date(`${data.room.start_day}T00:00:00Z`),end=new Date(`${data.room.training_end_day||data.room.delivery_day}T00:00:00Z`);data.room.horizon_steps=Number(data.room.total_physical_steps)||(Number.isFinite(start.getTime())&&Number.isFinite(end.getTime())?Math.max(96,(Math.floor((end-start)/86400000)+1)*96):96);}bindContext();render(pendingAtRead);
      if(data.room?.id!==liveRoom){stopLive?.();liveRoom=data.room?.id;stopLive=null;if(liveRoom)stopLive=window.connectRoomLive({session:{id:liveRoom,token},url:'/api/manage/events?room_id='+encodeURIComponent(liveRoom),blocked:()=>isLeaving()||busy||reading,refresh:async()=>{await load();return !!data?.room&&!syncUnavailable&&!syncTerminal;},onStale:()=>{if(!isLeaving())syncFeedback('实时连接中断，正在重新核查公开数据。');},onReady:()=>{}});}

    } catch(error) {
      if(isLeaving()||serial!==mutationSerial)return;
      readFailure=error;syncTerminal=[400,401,403,404,409].includes(error.status)&&!error.restoring;
      if(error.dateInput){message(error.message,'error','date');if(!data?.room){hide('world-content',true);hide('world-empty',false);text('world-empty',error.message);}return false;}
      if(error.restoring){syncFeedback(error.message);return false;}
      if(error.code==='room_restore_failed'){syncFeedback('房间恢复失败，原记录已保留，交易暂不可用。请联系组织者检查服务记录。');return false;}
      // A denied or missing explicit room never switches to another room.
      if([401,403,404].includes(error.status)){
        data=undefined;hide('world-content',true);hide('world-clock',true);hide('world-teacher',true);hide('world-empty',false);
        text('world-empty',error.status===401?'登录状态已失效，请重新登录；原待核查记录保留。':error.status===404?'指定房间不存在，请向组织者核对入口。':view==='organizer'?'本账号没有组织者权限，请进入企业工作台或省级公开信息。':'本账号未在开赛前选择该房间主体，无法进入。请返回管理联系组织者，下一房间在开赛前选择。');
        if(view==='organizer'){$('world-teacher')?.remove();$('world-clock')?.remove();$('world-content').replaceChildren();}
      }
      if(![401,403,404].includes(error.status)){syncFeedback('连接中断，正在自动重连；当前显示上次同步，操作暂不可用。');return false;}
      message(error.message,'error','sync');throw error;
    } finally {reading=false;finishRead();}
  }
  function setBusy(value){if(isLeaving())return;busy=value;document.body.dataset.worldBusy=String(value);if(value){busyControls=[...document.querySelectorAll('button,#world-plan-mode,#world-plan-value,#world-delivery-day')].filter(node=>!['world-refresh','world-logout'].includes(node.id)&&!node.closest('.training-operation')).map(node=>({node,disabled:node.disabled}));busyControls.forEach(({node})=>{node.disabled=true;});}else{if(!syncUnavailable)busyControls.forEach(({node,disabled})=>{if(node.isConnected)node.disabled=disabled;});else ['world-refresh','world-logout'].forEach(id=>disable(id,false));busyControls=[];if(archiveDownloading)disable('world-organizer-download',true);if(data&&!syncUnavailable)render();}}
  function orderContext(){const room=data?.room?.id,actor=data?.own?.actor,username=data?.account?.username;return room&&actor&&username?{room,actor,username,key:'arena-pending-order-v1:'+encodeURIComponent(room)+':'+encodeURIComponent(actor)+':'+encodeURIComponent(username)}:null;}
  function restoreOrderPending(){const ctx=orderContext();if(!ctx){pendingOrder=null;return null;}if(pendingOrder&&(pendingOrder.room!==ctx.room||pendingOrder.actor!==ctx.actor||pendingOrder.username!==ctx.username))pendingOrder=null;if(pendingOrder)return pendingOrder;
    try{const p=JSON.parse(localStorage.getItem(ctx.key)||'null');if(p&&p.version===1&&p.room===ctx.room&&p.actor===ctx.actor&&p.username===ctx.username)pendingOrder={...p,status:'unknown',checked:false};}
    catch{pendingOrder={...ctx,status:'unknown',checked:false};}return pendingOrder;}
  function saveOrderPending(){const ctx=orderContext(),p=pendingOrder;if(!ctx||!p)return false;try{localStorage.setItem(ctx.key,JSON.stringify({version:1,room:p.room,actor:p.actor,username:p.username,status:p.status,day:p.day,period:p.period,request_id:p.request_id,checked:!!p.checked}));return true;}catch{return false;}}
  function clearOrderPending(){const ctx=orderContext();if(!ctx)return false;try{localStorage.removeItem(ctx.key);pendingOrder=null;return true;}catch{if(pendingOrder){pendingOrder.status='unknown';pendingOrder.checked=false;}return false;}}
  function renderOrderPending(){
    if(isLeaving())return;
    const p=restoreOrderPending();let node=$('world-pending-order');
    if(!p){if(node)node.hidden=true;const submit=$('world-order-form')?.querySelector('[type="submit"]');if(submit)submit.disabled=busy||syncUnavailable;return;}
    if(!node){node=document.createElement('section');node.id='world-pending-order';node.className='panel';$('world-content')?.prepend(node);}
    node.hidden=false;node.innerHTML=`<h3>${p.status==='submitting'?'正在提交':'申报结果待核查'}</h3><p role="status" aria-live="polite">${p.status==='submitting'?'正在提交，请等待结果；当前申报不可重复发送。':'本次申报响应未确认，旧草稿已锁定。请核对本人订单、成交和机会；相似量价不能证明唯一关联。'}</p><p id="world-pending-feedback" role="status" aria-live="polite"></p><button type="button" id="world-pending-read" ${busy?'disabled':''}>刷新核查</button><button type="button" id="world-pending-end" ${p.checked&&!busy?'':'disabled'}>结束本次待核查，开始空白申报</button>`;
    const submit=$('world-order-form')?.querySelector('[type="submit"]');if(submit)submit.disabled=true;
  }
  document.addEventListener('click',async event=>{
    if(isLeaving())return;
    const id=event.target.closest('button')?.id;if(!['world-pending-read','world-pending-end'].includes(id)||busy)return;
    const p=restoreOrderPending(),ctx=orderContext();if(!p||!ctx)return;
    if(id==='world-pending-read'){
      event.target.disabled=true;p.checked=false;
      try{const success=await load(true),current=orderContext();if(success===false||!current||current.key!==ctx.key)throw new Error('房间或主体同步未完成。');if(p.request_id){const found=await api(`/api/world/rooms/${encodeURIComponent(ctx.room)}/receipt-status`,{request_id:p.request_id});if(orderContext()?.key!==ctx.key||pendingOrder!==p)throw new Error('核查上下文变化。');if(found.request_receipt){if(!clearOrderPending())throw new Error('无法清理已确认状态。');renderOrderPending();message(`已找到本次请求的成功回执，关联委托：${found.request_receipt.order_ids.map(id=>'#'+id).join('、')||'无新增委托'}。未重复发送。`);return;}}
      p.checked=true;saveOrderPending();renderOrderPending();text('world-pending-feedback',p.request_id?'尚无本次请求的成功回执；不能据此认定未执行，请继续核对本人记录。':'已读取本人最新记录；请求与记录的关联仍需核对。旧草稿保持锁定。');}
      catch{p.checked=false;saveOrderPending();renderOrderPending();text('world-pending-feedback','读取失败，旧草稿仍锁定；可再次刷新核查。');}
      return;
    }
    if(!p.checked)return;if(!clearOrderPending()){renderOrderPending();text('world-pending-feedback','待核查状态未能清理，旧草稿仍锁定。');return;}
    for(const hour of new Set([p.period,selectedHour]))try{sessionStorage.removeItem(`arena-world-draft:${ctx.username}:${ctx.room}:${ctx.actor}:${hour}`);}catch{}
    for(const id of ['world-order-qty','world-order-price'])if($(id))$(id).value='';$('world-order-dialog')?.close();render();message('已结束旧草稿；原申报结果仍需核对。请选择时段开始空白申报。');
  });
  async function act(action,body={},retrying=false){
    if(isLeaving())return false;
    const submittingOrder=['orders','cancel'].includes(action);if(submittingOrder&&restoreOrderPending()){renderOrderPending();message('本次申报仍待核查，请先核查；旧草稿不能重发。','error');return false;}
    if(busy||syncUnavailable)return false;
    if(trainingOperation?.read()&&!retrying){trainingOperation.draw();message('已有推进结果待核查，请在时钟控件旁核查原状态。','error');return false;}
    let accepted=false,progressPending=null;
    if(submittingOrder){body={...body,request_id:body.request_id||Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')};const ctx=orderContext();pendingOrder=ctx?{...ctx,request_id:body.request_id,status:'submitting',day:data.room.delivery_day,period:body.hour,checked:false}:null;if(!saveOrderPending()){pendingOrder=null;renderOrderPending();message('无法保存待核查状态，尚未发送申报。','error');return false;}}
    mutationSerial++;
    setBusy(true);message('正在处理，请等待状态更新…','busy');
    try {
      const progression=!!trainingOperation&&window.TrainingOperation.actions.has(action);
      const pending=progression?(retrying?trainingOperation.repeat():trainingOperation.begin(action,body)):null;
      progressPending=pending;
      const intent=pending?window.TrainingOperation.forEndpoint(pending,'world'):{action,body};
      const path=action==='create'?'/api/world/rooms':`/api/world/rooms/${encodeURIComponent(roomId)}/${intent.action}`;
      const evidence=['orders','cancel','plan'].includes(action)&&data?.observation_version?{observation_version:data.observation_version}:{};
      const contextDay=deliveryDay||data?.room?.delivery_day,actionQuery=new URLSearchParams({view});
      if(!['create','retry'].includes(action)&&contextDay)actionQuery.set('delivery_day',contextDay);
      const payload=await api(path+'?'+actionQuery,action==='create'?body:{...intent.body,...(['orders','plan'].includes(action)?{delivery_day:data.room.delivery_day}:{}),...evidence,revision:pending?.revision??data.room.revision,...(pending?{expected_cursor:pending.cursor}:{})},progression);
      accepted=true;
      if(progression)trainingOperation.acknowledge(pending);
      if(action==='plan')planDraft=null;
      if(payload.room){
        data=payload;window.ArenaUnit.mount(data.units,data.viewer?.actor,$('world-own-help'),()=>busy||!!pendingOrder||!!planDraft);roomId=payload.room.id;
        if(action==='create'){
          deliveryDay=payload.room.delivery_day||null;
          const current=new URL(location.href);if(deliveryDay)current.searchParams.set('delivery_day',deliveryDay);else current.searchParams.delete('delivery_day');history.replaceState(null,'',current);
        }
        if(action==='retry'){
          deliveryDay=validISOCalendarDay(payload.room.trading_day)?payload.room.trading_day:null;
          const current=new URL(location.href);
          if(deliveryDay)current.searchParams.set('delivery_day',deliveryDay);else current.searchParams.delete('delivery_day');
          history.replaceState(null,'',current);
        }
        bindContext();
      }
      // Successful mutations already return an authoritative snapshot. Reuse
      // it when its date matches this page; retain a GET for mismatched context,
      // retry-date recovery, and every uncertain/error path below.
      const directSnapshot=payload.room&&payload.public_world&&Array.isArray(payload.history)&&
        (action==='create'||payload.room.delivery_day===(deliveryDay||contextDay||payload.room.delivery_day));
      if(directSnapshot){syncUnavailable=false;readFailure=null;syncTerminal=false;document.body.dataset.worldSync='ready';render(pending);}
      const synced=directSnapshot?true:await load(true);if(synced===false){if(submittingOrder&&pendingOrder){pendingOrder.status='unknown';pendingOrder.checked=false;saveOrderPending();renderOrderPending();}message('操作已提交；房间同步尚未完成，请等待恢复后核对，不要重复提交。','error','sync');return true;}
      if(submittingOrder)clearOrderPending();
      const messages={orders:'委托已提交，请查看成交与剩余量。',cancel:'委托已撤销。',retry:'同题练习已创建，原参与者的初始状态已恢复。',advance:'交割与结算已更新。','clock-pause':'仿真时钟已暂停。','clock-resume':'仿真时钟已恢复。','clock-step':'已推进一步；到达阶段边界时会自动暂停。','clock-end-trading':'交易阶段已结束，时钟已暂停。'};
      message(messages[action]||'状态已更新。');return true;
    }catch(error){
      trainingOperation?.failed(error,progressPending);
      const messages={'recovery exceeds available production capacity':'追赶进度所需产能超过本主体可用产能，未保存计划；请选择普通生产或削峰，并结合剩余任务核对。','training end must be within 366 days of the start':'最后交割日须在训练起始日后366天以内。','stale revision':'房间状态已变化，本次未执行。已刷新，请核对后自行决定。','not a participant in this room':'本账号未在开赛前选择主体，不能进入该房间。','quantity exceeds remaining actor forecast bound':'申报量超过本人剩余预测上限，本次未执行。','trading is closed':'合约窗口已关闭，本次未执行。','contract window is closed':'合约窗口已关闭，本次未执行。','pause the clock before manual advance':'请先暂停时钟，再手动推进。','clock is not in an active phase':'当前阶段不能控制时钟。','clock is not in trading preparation':'当前已不在交易准备阶段。','clock already started':'时钟已经启动。','clock is already running':'时钟正在运行。','manual clock uses single steps':'手动模式请使用“推进一步”。','clock stopped after a processing error; inspect the saved room':'时钟因处理错误停止，请检查房间记录。','room clock is not in an active phase':'当前阶段不能推进时钟。','actor unavailable':'该主体不可用或已被选择，请刷新后另选。','finish the current world room first':'请先完成当前训练房间。'};
      const unknown=!(error.status===202&&error.restoring)&&(!error.status||error.status>=500||error.restoring);
      if(submittingOrder&&pendingOrder){if(accepted||unknown&&!(error.status===202&&error.restoring)){pendingOrder.status='unknown';pendingOrder.checked=false;saveOrderPending();}else clearOrderPending();}
      message(accepted&&syncTerminal?`操作已提交；状态读取被拒绝（HTTP ${error.status}），自动核查已停止，原记录保留。请核对登录与权限，不要重复提交。`:accepted?'操作已提交，后续同步尚未确认；请刷新核对，不要重复提交。':unknown?'响应尚未确认，请核查已提交状态，不要重复提交。':messages[error.message]||`服务端拒绝：${error.message}`,'error',accepted?'sync':'action');if(error.code!=='training_response_unknown'&&!syncTerminal)try{await load(true);}catch(_){}return accepted;
    }finally{setBusy(false);}
  }
  function render(cursorRecord=null){
    if(isLeaving())return;
    if(archiveDownloading)disable('world-organizer-download',true);
    if(!data)return;
    const pendingBeforeRender=trainingOperation?.read();
    renderOrderPending();
    const teacher=!!data.viewer?.organizer||['admin','super_admin'].includes(data.account?.role),room=data.room;
    text('world-who',(data.account?.name||'训练成员')+(data.viewer?.name?' · '+data.viewer.name:''));hide('world-organizer-link',!teacher);hide('world-empty',!!room);hide('world-content',!room);if(!room)text('world-empty','尚无可进入的训练房间。成员请等待组织者建房后在企业工作台选择主体。');
    hide('world-teacher',view!=='organizer'||!teacher);hide('world-clock',view!=='organizer'||!teacher||!room);
    hide('world-create-form',!!room&&!room.completed);
    window.TrainingStatus.render(room);
    if(!room){if($('world-teacher'))$('world-teacher').open=true;if(data.unavailable_rooms?.length)message('部分房间无法恢复，原记录已保留：'+data.unavailable_rooms.join('、'),'error');return;}
    if($('world-delivery-day')){$('world-delivery-day').min=room.start_day;$('world-delivery-day').max=room.training_end_day;if(document.activeElement!==$('world-delivery-day'))$('world-delivery-day').value=room.delivery_day;disable('world-delivery-day',busy);text('world-delivery-help',room.earliest_delivery?`当前交易月的日期窗口：${room.earliest_delivery} 至 ${room.current_month_end||room.month_end||room.training_end_day}；历史日与后续月份仅查看。开闭市以房间时钟为准。`:'本交易日没有可申报交割日；仍可选择日期查看合同与已实现账单。');}
    const clock=room.clock,phase=marketLabel(room);
    const clockTime=clock?.phase==='trading'?clock.simulated_trading_time:data.public_world?.time;
    const clockLine=clock?`<br><strong>${phaseText(clock.phase)} · ${clock.mode==='manual'?'手动单步，无自动计时':`${clock.running?'仿真运行中':'已暂停'} · ${clock.phase==='trading'?'阶段剩余':'下一步剩余'} ${secondsText(clock.phase==='trading'?clock.phase_remaining_seconds:clock.remaining_seconds)}`}</strong>　交易步 ${clock.trade_step??0}/20　${clock.phase==='trading'?'交易阶段时间':'物理世界时间'} ${safe(clockTime||'—')}${clock.error?`　错误：${safe(clock.error)}`:''}${clock.mode==='timed'?`<br>本场时钟设置：每交易阶段 ${fmt(clock.trading_seconds,0)} 秒；每交割步 ${fmt(clock.delivery_seconds_per_step,0)} 秒。`:''}`:'';
    const total=room.horizon_steps||room.total_physical_steps||96;
    const identityLine=teacher?'组织者观察身份；成员使用各自已分配或自选主体。':data.viewer?.name?'我的主体：'+safe(data.viewer.name)+'。':'尚未选择主体，请在企业工作台选择。';
    html('world-status',`<strong>${phase}</strong>　房间 ${safe(room.id)}　仿真交易日 ${safe(room.trading_day||'—')} / 所选交割日 ${safe(room.delivery_day||'—')}　训练范围 ${safe(room.start_day||'—')} 至 ${safe(room.training_end_day||room.delivery_day||'—')}　当日 ${room.steps}/96 点 · 累计 ${fmt(room.committed_physical_steps??data.public_world?.step,0)}/${total} 点${room.practice?'<br><strong>同题练习 · 已见过本题，不作为公平比赛成绩</strong>':''}${clockLine}<br>${identityLine} ${room.scripted_opponent?'NPC策略参与者已启用。':'NPC策略参与者未启用。'}`);
    renderPublic();
    if(view==='organizer')renderOrganizer();
    if(view==='trade')renderTrade();
    if(view==='enterprise')renderEnterprise(teacher);
    if(cursorRecord&&data.room?.clock_cursor)trainingOperation?.reconcile(data.room.clock_cursor,cursorRecord);
    if(view==='organizer'&&pendingBeforeRender&&!trainingOperation?.read())renderOrganizer();
  }
  function defaultDetails(id,context,open){
    const node=$(id);if(node&&node.dataset.context!==context){node.dataset.context=context;node.open=open;}
  }
  function renderOrganizerRecords(o){
    html('world-clearing-rows',(o.ledger||[]).map(r=>`<tr><td>${safe(r.day||'—')} ${interval(r.point??r.step)}</td><td>${fmt(r.account_cash_yuan,6)}</td><td>${fmt(r.clearing_pool_cash_yuan,6)}</td><td>${fmt(r.cash_balance_yuan,6)}</td></tr>`).join('')||'<tr><td colspan="4">尚无已交割的全场区间清算。</td></tr>');
    text('world-audit-scope',`最近 ${o.audit_shown??o.audit?.length??0} / ${o.audit_total??o.audit?.length??0} 条摘要；省略 ${o.audit_omitted??0} 条。完整动作前证据见教师 ZIP。${o.audit_pending_index?` ${o.audit_pending_index} 条已提交证据尚待写入索引。`:''}`);
    const actions={start:'开赛',orders:'申报','orders-batch':'批量申报',cancel:'撤单','cancel-period':'时段撤单',tick:'推进15分钟',advance:'推进交易日','clock-step':'推进一步','clock-end-trading':'结束交易阶段','ai-round':'AI报价','quote_decision':'AI报价决策','participation_selection':'参与池选择','clock-pause':'暂停时钟','clock-resume':'恢复时钟','auction-submit':'竞价申报','auction-cancel':'竞价撤销','auction-clear':'集中竞价出清','seat_assignment':'主体分配','production-plan':'生产计划','generation-plan':'机组计划'};
    html('world-audit-rows',(o.audit||[]).map(r=>{
      const intent=r.intent||{},result=r.outcome||{},source={human:'成员',ai:'策略 AI',organizer:'组织者'}[r.controller]||r.controller||'—';
      const parameters=[intent.side==null?'':({buy:'买入',sell:'卖出'})[intent.side]||intent.side,intent.quantity_mwh==null?'':`${fmt(intent.quantity_mwh,6)} MWh`,intent.price==null?'':`${fmt(Number(intent.price)*1000,6)} 元/MWh`,intent.order_id==null?'':`委托 #${intent.order_id}`].filter(Boolean).join(' · ');
      const outcome=result.accepted===true?'已执行':result.accepted===false?`已拒绝 · ${result.reason_code||'未提供原因'}`:'结果见原始记录';
      return `<tr><td>${safe(r.recorded_at||'—')}<small class="record-identity">${safe(r.id||'')}</small></td><td>${safe(source)}<br>${safe(data.actors?.find(a=>a.id===r.seat_id)?.name||r.seat_id||'—')}</td><td>${safe(r.trading_day||'—')} / ${r.point??'—'}</td><td>${safe(actions[r.kind]||r.kind||'—')}<br>${safe(parameters||'参数见原始记录')}</td><td>${safe(outcome)}</td></tr>`;
    }).join('')||'<tr><td colspan="5">尚无操作摘要；未操作不推断为主动观望。</td></tr>');
  }
  function renderPublic(){
    const w=data.public_world||{},weather=w.weather||{};
    text('world-weather',`已知天气：云量 ${fmt(Number(weather.cloud)*100,1)}% · 风力系数 ${fmt(weather.wind_factor)}。已实现节点价：${w.last_prices?Object.entries(w.last_prices).map(([n,p])=>`${nodes[n]||n} ${fmt(p,2)}`).join(' / ')+' 元/MWh':'尚未产生'}`);
    text('world-notices',(w.public_notices||[]).length?'已发布事件：'+w.public_notices.map(n=>`${{thermal_outage:'火电故障',teacher_thermal_outage:'教师火电故障'}[n.kind]||n.kind}（第${n.published_step}点发布）`).join('；'):'当前没有已发布的故障公告。');
    text('world-forecast-help',data.forecast?.kind==='beyond_forecast_horizon'?`目标交割日 ${data.forecast.delivery_day} 超出当前可发布的完整日预报范围；暂不提供天气预报，其他本场信息仍可查看。`:data.forecast?.kind==='past_day_no_new_forecast'?`目标交割日 ${data.forecast?.delivery_day||data.room.delivery_day||'—'} 已过去，本页不补造预报。`:`目标交割日 ${data.forecast?.delivery_day||data.room.delivery_day||'—'} · 发行点 ${data.forecast?.issued_step??'—'}。光伏、风电系数是当时发布的条件预报，不是未来实际发电或本人可用容量。`);
    const start=new Date(`${data.room.start_day}T00:00:00Z`),target=new Date(`${(data.forecast?.delivery_day||data.room.delivery_day)}T00:00:00Z`),dayStart=Math.floor((target-start)/86400000)*96;
    html('world-forecast',Array.from({length:24},(_,h)=>{const points=(data.forecast?.points||[]).filter(p=>p.step>=dayStart&&p.step<dayStart+96&&Math.floor((p.step-dayStart)/4)===h);const avg=key=>points.length?fmt(points.reduce((sum,p)=>sum+Number(p[key]??p[key==='solar_factor'?'solar_mw':'wind_mw']),0)/points.length):'—';return `<tr><td>${period(h)}</td><td>${avg('solar_factor')}</td><td>${avg('wind_factor')}</td></tr>`;}).join(''));
    const history=data.history||[];
    text('world-history-help',`已经累计交割 ${data.room.committed_physical_steps??data.public_world?.step??data.room.steps}/${data.room.horizon_steps||data.room.total_physical_steps||96} 点；${data.history_limit?`下表显示最近 ${history.length} / ${data.history_total} 个已实现区间，省略 ${data.history_omitted} 个；完整物理记录见教师 ZIP。`:`下表只显示已经实现的 ${history.length} 个区间。`}`);
    html('world-history',history.length?history.map(h=>`<tr><td>${safe(h.day||'')} ${interval(h.point??(h.step||0)%96)}</td><td>${fmt(h.total_supply_mwh??h.total_supply_mw)}</td><td>${fmt(h.total_demand_mwh??h.total_requested_mw)}</td><td>${fmt(h.unserved_mwh??h.total_unserved_mwh)}</td><td>${fmt(h.prices_yuan_per_mwh?.west??h.prices_yuan_per_mwh,2)}</td><td>${fmt(h.prices_yuan_per_mwh?.central,2)}</td><td>${fmt(h.prices_yuan_per_mwh?.east,2)}</td></tr>`).join(''):'<tr><td colspan="7">还未开始物理交割；预报与报价不是已实现结果。</td></tr>');
  }
  function renderTrade(){
    const room=data.room,own=data.own?.actor?data.own:null,book=data.book||[];
    text('world-contract-help',!own?'请先在企业工作台选择自己的主体。':room.closed?'合约窗口已关闭；查看本人成交与已到期委托。':!room.started?'等待组织者开赛。':'交易窗口开放；窄屏可左右滑动查看盘口，右侧申报按钮固定。');
    const quote=o=>o?`${fmt(o.price_yuan_per_mwh,2)} / ${fmt(o.remaining_mwh)}<br><small>${safe(o.actor_name||o.actor)} · ${['script','scripted'].includes(o.source)?'脚本':'参与者'}</small>`:'—';
    html('world-hours',Array.from({length:24},(_,h)=>{const info=hourInfo(own,h),asks=book.filter(o=>(o.hour??o.period)===h&&o.side==='sell').sort((a,b)=>(a.price_yuan_per_mwh??a.price*1000)-(b.price_yuan_per_mwh??b.price*1000)||a.id-b.id),bids=book.filter(o=>(o.hour??o.period)===h&&o.side==='buy').sort((a,b)=>(b.price_yuan_per_mwh??b.price*1000)-(a.price_yuan_per_mwh??a.price*1000)||a.id-b.id);return `<tr><td>${period(h)}</td><td>${own?availableText(info,own.side):'—'}</td><td>${own?fmt(info.contract_mwh):'—'}</td><td class="world-sell">${quote(asks[0])}</td><td class="world-buy">${quote(bids[0])}</td><td><button type="button" data-world-trade="${h}" class="outline" ${busy||!own||!room.started||room.closed||Math.max(Number(info.available_buy_mwh||info.available_mwh||0),Number(info.available_sell_mwh||0))<.001?'disabled':''}>申报</button></td></tr>`;}).join(''));
    text('world-usage',own?`已用 ${own.actions_used} 次；剩余 ${own.actions_remaining} 次。挂单、撤销沿用撮合器额度；拒绝不扣次数。`:'未选择主体，无本人委托。');
    html('world-orders',own?.orders?.length?own.orders.map(o=>`<tr><td>${safe(o.id)}</td><td>${period(o.hour??o.period)}</td><td>${o.side==='buy'?'买入':'卖出'}</td><td>${fmt(o.price_yuan_per_mwh??Number(o.priceYuanKwh??o.price)*1000)}</td><td>${fmt(o.quantity_mwh??o.quantity)}</td><td>${fmt(o.remaining_mwh??o.remaining)}</td><td>${safe(orderStatus[o.status]||o.status)}</td><td>${o.status==='open'&&!room.closed?`<button class="outline" type="button" data-world-cancel="${o.id}" ${busy?'disabled':''}>撤销</button>`:'—'}</td></tr>`).join(''):'<tr><td colspan="8">尚无本人委托。</td></tr>');
    text('world-trades',own?.trades?.length?'本人成交：'+own.trades.map(t=>`${period(t.hour??t.period)} ${fmt(t.quantity_mwh??t.quantity)} MWh × ${fmt(t.price_yuan_per_mwh??Number(t.priceYuanKwh??t.price)*1000)} 元/MWh`).join('；'):'尚无本人成交。');
  }
  function hourInfo(own,h){return own?.hourly?.find?.(x=>(x.hour??x.period)===h)??own?.hourly?.[h]??{};}
  function availableText(info,side){const buy=Number(info.available_buy_mwh??info.available_mwh??0),sell=Number(info.available_sell_mwh??0);return side==='both'?`买 ${fmt(buy)} / 卖 ${fmt(sell)}`:fmt(side==='sell'?sell:buy);}
  function actorKind(own){return own?.kind||({'generator':'generator','industrial':'industrial','retailer':'retailer','vpp':'vpp'}[own?.actor]||own?.actor);}
  function actorPreview(){
    const id=data?.own?.actor||$('world-actor')?.value,actor=data?.actors?.find(a=>a.id===id);
    html('world-actor-description',actor?`<p class="world-actor-note"><strong>${safe(actor.name)}</strong> · ${safe(nodes[actor.node]||actor.node)} · ${actor.side==='buy'?'仅买入':actor.side==='sell'?'仅卖出':'可买卖'}<br>${safe(actor.description||'')}</p>`:'');
  }
  function renderEnterprise(teacher){
    const room=data.room,own=data.own?.actor?data.own:null;
    const canSelect=!teacher&&data.account?.mode==='self'&&!own&&!room.started;
    hide('world-claim-form',!canSelect);
    const selected=$('world-actor').value;
    const filter=$('world-actor-kind')?.value||'',kindNames={generator:'发电企业',industrial:'用电企业',retailer:'售电公司',vpp:'虚拟电厂'};
    if(document.activeElement!==$('world-actor')){
      html('world-actor','<option value="">请选择主体</option>'+(data.actors||[]).filter(a=>!filter||a.kind===filter).map(a=>`<option value="${safe(a.id)}" ${!a.claimable||a.claimed?'disabled':''}>${safe(a.name)} · ${safe(kindNames[a.kind]||a.kind)} · ${a.side==='buy'?'仅买入':a.side==='sell'?'仅卖出':'双向'}${a.claimed?' · 已认领':''}</option>`).join(''));
      if([...$('world-actor').options].some(o=>o.value===selected&&!o.disabled))$('world-actor').value=selected;
    }
    text('world-own-help',own?`我的主体：${own.name} · ${kindNames[own.kind]||own.kind} · ${own.side==='sell'?'卖出':own.side==='buy'?'买入':'双向'}。本房间不能更换主体。`:teacher?'组织者为观察身份，请在账号管理中安排成员主体后开赛。':room.started?'已开赛，未选主体的账号无法加入。请联系组织者安排下一局。':canSelect?'选择符合任务的主体后，可进入交易中心等待开赛；开赛后不能更换。':'本账号由组织者指定主体，分配后自动显示。');actorPreview();
    if($('world-month-status'))text('world-month-status',(own?.statement_totals?.months||own?.financial_status?.months||[]).map(m=>`${m.month}：${settlementStatus(m.phase)}${m.pending_reference_points?'（'+m.pending_reference_points+'点待参考）':''}${m.cumulative_known_yuan==null?'':'；账单累计 '+fmt(m.cumulative_known_yuan,2)+' 元'}`).join('；'));
    const kind=actorKind(own),planning=own&&room.started&&['industrial','generator','vpp'].includes(kind)&&!room.completed;hide('world-plan-form',!planning);
    const eligiblePlan=kind==='vpp'||!!room.earliest_delivery&&room.delivery_day>=room.earliest_delivery&&room.delivery_day<=(room.current_month_end||room.month_end||room.training_end_day);
    const planWindowEnd=[room.current_month_end||room.month_end,room.training_end_day].filter(validISOCalendarDay).sort()[0];
    const planWindowHelp=!room.started?'尚未开赛，不能修改计划。':room.completed?'本局已结束，计划仅可查看。':validISOCalendarDay(room.earliest_delivery)&&planWindowEnd&&room.earliest_delivery<=planWindowEnd?`当前可改交割日窗口：${room.earliest_delivery} 至 ${planWindowEnd}；日期选择器可查看其他日期，窗口外不可修改计划。`:'本仿真交易日没有可改交割日；日期选择器仍可查看，不能修改计划。';
    hide('world-plan-help',!planning);text('world-plan-help',kind==='vpp'?'电池功率从下一未实现的15分钟物理区间生效；正值充电，负值放电。小时敞口按当前库存和效率投影持续设定值，未来电网约束仍可能限制执行。':`生产和机组计划按所选交割日 ${room.delivery_day||'—'} 保存，仅影响未实现区间。${planWindowHelp}${eligiblePlan?'':' 所选日期仅可查看。'}`);
    text('world-plan-submit',kind==='vpp'?'保存下一物理区间电池计划':`保存 ${room.delivery_day} 交割日计划`);disable('world-plan-submit',busy||!eligiblePlan);
    const planKey=`${room.id}:${own?.actor}:${room.delivery_day}`;
    if(planDraft?.key!==planKey)planDraft=null;
    if(planning){const factory=kind==='industrial',generator=kind==='generator',field=factory?'mode':generator?'available_fraction':'battery_mw';$('world-plan-label').closest('label').htmlFor=factory?'world-plan-mode':'world-plan-value';text('world-plan-label',factory?'生产模式':generator?'机组可用容量比例（0–1）':'电池计划（MW；正充电、负放电）');hide('world-plan-value',factory);hide('world-plan-mode',!factory);disable('world-plan-value',busy||factory||!eligiblePlan);disable('world-plan-mode',busy||!factory||!eligiblePlan);const batteryLimit=Math.max(0,Number(own?.resources?.battery?.power_mw)||0);$('world-plan-value').min=kind==='vpp'?-batteryLimit:0;$('world-plan-value').max=kind==='vpp'?batteryLimit:generator?1:100;$('world-plan-value').step=kind==='vpp'?.001:generator?.05:1;if(!planDraft){if(factory)$('world-plan-mode').value=own.plan?.mode||'normal';else if(document.activeElement!==$('world-plan-value'))$('world-plan-value').value=own.plan?.[field]??0;}}
    const production=own?.production||{},productionRows=production?.task_mwh!=null||production?.task_units!=null?[production]:Object.values(production).filter(x=>x&&typeof x==='object'&&(x.task_mwh!=null||x.task_units!=null)),mwhProduction=productionRows.some(x=>x.task_mwh!=null),taskKey=mwhProduction?'task_mwh':'task_units',deliveredKey=mwhProduction?'delivered_mwh':'produced_units',backlogKey=mwhProduction?'backlog_mwh':'remaining_units',portfolio=['retailer','vpp'].includes(kind),clients=own?.portfolio_clients||[];
    text('world-production',productionRows.length?`${portfolio?(kind==='retailer'?'代理客户任务合计':'聚合客户任务合计'):'累计任务'} ${fmt(productionRows.reduce((s,x)=>s+Number(x[taskKey]||0),0))} ${mwhProduction?'MWh':'任务单位'}；已交付 ${fmt(productionRows.reduce((s,x)=>s+Number(x[deliveredKey]??x.produced_units??0),0))}，待完成 ${fmt(productionRows.reduce((s,x)=>s+Number(x[backlogKey]??x.remaining_units??0),0))}。${portfolio?`${kind==='retailer'?'代理':'聚合'} ${clients.length} 家客户：${clients.map(c=>c.name||c.id).join('、')}。${kind==='retailer'?'小时计划与合同敞口为客户组合合计，非售电公司自有生产。':'任务来自聚合客户；小时计划还包含受库存和效率约束的电池投影，非虚拟电厂自有生产。'}`:productionRows.length>1?`含 ${productionRows.length} 项组合生产。`:''}`:own?.production_summary?`生产计划：${safe(JSON.stringify(own.production_summary))}`:'');
    if(kind==='industrial'&&own?.plan){const movable=own.plan.can_shift_load,capacity=Number(own.plan.recovery_capacity_mwh||0);$('world-plan-mode').querySelector('[value=avoid_peak]').disabled=movable===false;$('world-plan-mode').querySelector('[value=catch_up]').disabled=capacity<=0;text('world-plan-help',$('world-plan-help').textContent+` ${movable===false?'本主体没有可移动的生产时段，削峰不会改变用电曲线；该模式不可新选。':'削峰可移动弹性生产时段。'} 可恢复产能 ${fmt(capacity,3)} MWh；追赶进度还受剩余任务约束。`);}
    const company=own?.generation_company;
    if($('generation-company-panel')){
      hide('generation-company-panel',!company);
      if(company){text('generation-company-description',`${company.name} · ${company.unit_count} 个交易单元 · 总装机 ${fmt(company.capacity_mw)} MW；装机比例 ${Object.entries(company.capacity_share_by_type).map(([k,v])=>`${({solar:'光伏',wind:'风电',thermal:'火电',hydro:'水电'})[k]} ${fmt(v*100,1)}%`).join('、')}（不代表发电量比例）`);
        text('generation-company-statement',`企业已知净付款合计 ${fmt(company.statement.known_amount_yuan,2)} 元（负数为净收款），其中已出日账单 ${fmt(company.statement.closed_day_statement_yuan,2)} 元；待参考价点数 ${company.statement.pending_reference_points}。`);}
    }
    const retail=own?.retail_statement;
    if($('retail-contract-panel')){
      hide('retail-contract-panel',!retail);
      if(retail){
        text('retail-contract-terms',`合同：${retail.contract.mode==='fixed_price'?'固定电能价':'采购成本＋服务费'}；${fmt(retail.contract.rate_yuan_per_mwh,2)} 元/MWh（开房时确定的仿真参数）。`);
        text('retail-contract-summary',`按已公布区间累计测算：已实现用电 ${fmt(retail.actual_meter_mwh)} MWh；零售应收 ${fmt(retail.retail_revenue_yuan,2)} 元；批发电能费用 ${fmt(retail.wholesale_energy_cost_yuan,2)} 元；电能量毛差 ${fmt(retail.energy_margin_yuan,2)} 元。待参考价点数 ${retail.recovery_pending_points}；未分摊费用与舍入差 ${fmt(retail.unallocated_cost_and_rounding_yuan,2)} 元。`);
        text('retail-contract-basis',(retail.contract.mode==='fixed_price'?'固定价客户应收按已公布实际表计与合同电能价测算；采购侧待参考的超缺额回收金额不改变这一计费公式，但仍影响当前已知电能量毛差。':'成本加成客户应收按当前已知分摊采购成本加服务费测算；采购侧待参考的超缺额回收金额尚未计齐，后续月末补差会影响客户应收。')+'日历关账不自动补齐缺失参考。原始批发日账单与月末补差分列，本表不是独立客户日账单。');
        html('retail-client-bills',retail.clients.map(c=>`<tr><td>${safe(c.name)}</td><td>${fmt(c.meter_mwh)}</td><td>${fmt(c.allocated_wholesale_yuan,2)}</td><td>${fmt(c.retail_bill_yuan,2)}</td></tr>`).join(''));
      }
    }
    const r=own?.resources||{},battery=r.battery,hydro=r.hydro;text('world-resources',battery?`电池库存 ${fmt(battery.stored_mwh)} / ${fmt(battery.capacity_mwh)} MWh；功率上限 ${fmt(battery.power_mw)} MW，计划 ${fmt(battery.planned_mw)} MW（正充电、负放电），效率 ${fmt(Number(battery.efficiency)*100,0)}%。`:hydro?`水库库存 ${fmt(hydro.reservoir_m3,0)} / ${fmt(hydro.capacity_m3,0)} m³；机组状态按物理模型推进。`:'');
    const onsite=own?.production_summary,observed=own?.telemetry;
    const onsiteBasis=onsite?.forecast_basis==='extended_or_climatological_plan_estimate'?'规划基准自用光伏估算（超出公开天气预测范围）':onsite?.forecast_basis==='past_day_current_info_estimate'?'按当前信息回看的自用光伏计划估算（非历史预测）':'预测自用光伏';
    text('world-onsite-energy',onsite?.forecast_method?`有效自备光伏容量 ${fmt(onsite.onsite_pv_capacity_mw)} MW；所选交割日 ${room.delivery_day} ${onsiteBasis} ${fmt(onsite.onsite_pv_mwh)} MWh（发行第 ${onsite.forecast_issued_step} 点，非实际）。${observed?.visible_points?` 当前交易日 ${room.trading_day} 已可见 ${observed.visible_points} 点自用光伏 ${fmt(observed.observed_pv_mwh)} MWh，延迟 ${observed.delay_minutes} 分钟。`:' 当前交易日尚无可见光伏实测。'}`:'');
    hide('world-onsite-energy',!onsite?.forecast_method);
    html('world-exposure',own?(own.hourly||[]).map(h=>`<tr><td>${period(h.hour??h.period)}</td><td>${fmt(h.forecast_mwh??h.forecast)}</td><td>${fmt(h.planned_meter_mwh)}</td><td>${fmt(h.contract_mwh)}</td><td>${fmt(h.uncovered_mwh)}</td><td>${fmt(h.open_quantity_mwh)}</td><td>${availableText(h,own.side)}</td><td><a href="${link('trade',h.hour??h.period)}" aria-label="${period(h.hour??h.period)}进入该小时交易">进入该小时交易</a></td></tr>`).join(''):'<tr><td colspan="8">选择主体后查看本企业计划与敞口。</td></tr>');
    const supply=hourInfo(own,selectedHour);
    text('world-supply-help',kind==='generator'?`卖方口径：预测显示供应规模；计划、净合同和未覆盖量按供给方向记负。所选 ${period(selectedHour)} 计划供应 ${fmt(Math.max(0,-Number(supply.planned_meter_mwh||0)))} MWh，已签净售出 ${fmt(Math.max(0,-Number(supply.contract_mwh||0)))} MWh；${Number(supply.uncovered_mwh||0)<=0?'未覆盖供应 '+fmt(-Number(supply.uncovered_mwh||0)):'合同超出计划供应 '+fmt(Number(supply.uncovered_mwh||0))} MWh。负号不表示亏损；实际发电与收款以交割账单为准。`:own?'对照同一小时的计划用电、已成交净合同与未覆盖量；在途委托尚未成交。预测和计划不是已实现表计，账单在物理交割后产生。':'');
    const sides=own?.side==='both'?['buy','sell']:own?.side?[own.side]:[];
    if($('world-risk-side').dataset.actor!==own?.actor){html('world-risk-side',sides.map(s=>`<option value="${s}">${s==='buy'?'买入':'卖出'}</option>`).join(''));$('world-risk-side').dataset.actor=own?.actor||'';}
    $('world-risk-hour').value=selectedHour;riskPreview();
    const totals=own?.totals,statement=own?.statement_totals,ledger=own?.ledger||[];
    text('world-ledger-count',`${ledger.length} 条，保留全部区间`);
    defaultDetails('world-exposure-detail',`${room.id}:${own?.actor||'observer'}:${!!room.completed}`,!room.completed);
    const pending=Number(totals?.pending_reference_points||0),adjustments=own?.settlement_adjustments||[];
    const observer=teacher&&!own;
    const days=[...new Set(ledger.map(r=>r.day).filter(Boolean))].sort(),months=own?.financial_status?.months||[];
    text('world-ledger-scope',observer?`组织者为观察身份，没有个人交割账单；本房已实现 ${room.committed_physical_steps??data.public_world?.step??room.steps} 点。成员在各自主体下查看账单，观察者空值不表示成员账单缺失。`:ledger.length?`本房累计已实现：${days[0]||'—'} 至 ${days.at(-1)||'—'}，共 ${ledger.length} 点。所选交割日 ${room.delivery_day} 用于计划与合同查看，不筛选以下累计账单。${months.some(m=>m.calendar_month_finalized)&&months.some(m=>!m.calendar_month_finalized)?' 累计包含日历已关账月份与尚未关账月份；金额是否最终确认以各月结算状态为准。':''}`:'本人尚无已实现交割账单；所选日期用于计划与合同查看。');
    text('world-download','下载本人全时段已实现结算 CSV');
    const finalized=statement?.phase==='final';
    const amountLabel=finalized?'最终账单净付款':pending?'累计已知账单净付款':'累计暂计账单净付款';
    text('world-bill-state',observer?'组织者观察身份不适用个人金额；请进入世界管理查看全场记录，成员账单由各自账号核对。':statement?`${room.completed?'训练与逐日交割已完成':'当前已实现交割按账本累计'}；${finalized?'金额已按引擎状态最终确认。':pending?`仍有 ${pending} 点待参考价确认，金额为已知小计，尚非最终金额。`:'月度最终确认尚未完成，所示金额为暂计，不表示日账缺失。'}`:'获得本人主体并实现交割后，显示个人账单及其确认状态。');
    if(observer){text('world-month-status','个人结算状态不适用（观察身份）');text('world-total','本账号没有个人累计账单金额。');text('world-cash-explanation','成员账单在各自企业工作台中按主体查看。');}
    if(!observer)text('world-total',statement?`${amountLabel} ${fmt(statement.cumulative_known_yuan,2)} 元。已结日账 ${fmt(statement.closed_day_statement_yuan,2)} 元 + 未出日账的已实现暂计 ${fmt(statement.unbilled_known_yuan,2)} 元（${statement.unbilled_point_count||0} 点）。${pending?` ${pending} 点待参考价结算，回收金额尚未完整确认。`:''} 表计电量 ${fmt(totals?.meter_mwh,6)} MWh。`:'选择自己的主体后查看个人结算。');
    if(!observer)text('world-cash-explanation',statement&&ledger.length?`已结日账：原账 ${fmt(statement.closed_day_original_yuan,2)} 元 ${signedMoney(statement.closed_day_adjustment_yuan)} 元月末经济调整 = ${fmt(statement.closed_day_statement_yuan,2)} 元。逐点原账完整保留；原始汇总与舍入差额见下方对账明细。`:'尚无已实现付款可拆分；物理交割后，这里显示原账、已有调整和净付款解释。');
    const ledgerTableForStatement=$('world-ledger')?.closest('.table-scroll')||$('world-ledger')?.closest('table');
    if(ledgerTableForStatement&&!$('world-statement-audit'))ledgerTableForStatement.insertAdjacentHTML('beforebegin','<div id="world-statement-audit" class="query-note"></div>');
    const roundingDetail=s=>{const c=s.display_components_yuan||{};return `物理计价 ${fmt(c.physical_cash_yuan,2)} 元；合同影响 ${fmt(c.contract_effect_yuan,2)} 元；${s.pending_reference_points?'已知规则回收':'规则回收'} ${fmt(c.recovery_charge_yuan,2)} 元。组件分位合计 ${fmt(s.display_component_total_yuan,2)} 元 ${signedMoney(s.component_rounding_yuan)} 元组件舍入桥 = 逐点汇总到分 ${fmt(s.rounded_point_total_yuan,2)} 元；逐点汇总到分 ${signedMoney(s.statement_rounding_yuan)} 元账单舍入桥 = 账单累计 ${fmt(s.cumulative_known_yuan,2)} 元。原始逐点汇总 ${fmt(s.raw_point_total_yuan,6)} 元；差额（逐点到分减账单）${signedMoney(s.raw_minus_statement_yuan)} 元。`;};
    if($('world-statement-audit'))$('world-statement-audit').innerHTML=statement?`<details><summary>原始逐点金额与舍入对账</summary><p>本房累计：${roundingDetail(statement)}</p><p>账单按不可变日账分位加已有日级经济调整；未出日账的已实现点按月暂计到分，并纳入累计。跨月先各月分别汇总，再累加各月账单。两条舍入桥只解释展示差额，不计入交易、规则回收、经济调整或清算池。待参考点仍未完整确认。</p>${statement.months.map(m=>`<details><summary>${safe(m.month)} · ${settlementStatus(m.phase)} · 账单累计 ${fmt(m.cumulative_known_yuan,2)} 元${m.pending_reference_points?` · ${m.pending_reference_points}点待参考`:''}</summary><p>已结 ${m.closed_day_count} 张日账：原账 ${fmt(m.closed_day_original_yuan,2)} 元 ${signedMoney(m.closed_day_adjustment_yuan)} 元日级经济调整 = ${fmt(m.closed_day_statement_yuan,2)} 元；未出日账 ${m.unbilled_point_count} 个已实现点暂计 ${fmt(m.unbilled_known_yuan,2)} 元；本月账单累计 ${fmt(m.cumulative_known_yuan,2)} 元。</p><p>${roundingDetail(m)}</p></details>`).join('')}</details>`:'';
    disable('world-download',busy||!ledger.length);
    hide('world-download',observer);hide('world-ledger-detail',observer);
    const ledgerTable=$('world-ledger')?.closest('table');if(ledgerTable){const head=ledgerTable.querySelector('thead tr');if(head)head.innerHTML='<th>区间</th><th>状态</th><th>实际电量<br>MWh</th><th>合同电量<br>MWh</th><th>本人合同价<br>元/MWh</th><th>参考价<br>元/MWh</th><th>合同现金<br>元</th><th>量差电费<br>元</th><th>规则回收<br>元</th><th>原账<br>元</th><th>调整<br>元</th><th>最终金额<br>元</th>';}
    html('world-ledger',ledger.length?ledger.map(r=>`<tr><td>${safe(r.day||'')} ${interval(r.point??r.step)}</td><td>${settlementStatus(r.settlement_status)}</td><td>${fmt(r.meter_mwh,6)}</td><td>${fmt(r.contract_mwh,6)}</td><td>${r.contract_price_yuan_per_kwh==null?'—':fmt(Number(r.contract_price_yuan_per_kwh)*1000,6)}<br><small>${safe(contractPriceSource(r.contract_price_source))}</small></td><td>${fmt(r.reference_price_yuan_per_mwh,6)}</td><td>${fmt(r.contract_cash_yuan,6)}</td><td>${fmt(r.spot_cash_yuan,6)}</td><td>${r.recovery_pending?'待结算':fmt(r.recovery_charge_yuan,6)}</td><td>${fmt(r.original_cash_yuan??r.cash_yuan,6)}</td><td>${fmt(r.settlement_adjustment_yuan,6)}</td><td>${rowFinal(own,r)?fmt(Number(r.original_cash_yuan??r.cash_yuan)+Number(r.settlement_adjustment_yuan||0),6):'—'}</td></tr>`).join(''):'<tr><td colspan="12">尚无已交割的个人账单。</td></tr>');
    const auditAnchor=$('world-ledger-detail')||ledgerTable;
    if(auditAnchor&&!$('world-financial-audit'))auditAnchor.insertAdjacentHTML('afterend','<div id="world-financial-audit" class="financial-audit"></div>');
    const initial=(own?.initial_contracts||[]).filter(c=>(c.delivery_day||c.day)===room.delivery_day);
    const contractRows=initial.flatMap(c=>Array.from({length:24},(_,h)=>{const quantity=Array.isArray(c.quantity_mwh)?c.quantity_mwh[h]:c.quantity_mwh??c.contract_mwh,price=Array.isArray(c.price_yuan_per_kwh)?c.price_yuan_per_kwh[h]:c.price_yuan_per_kwh;return `<tr><td>${safe(c.delivery_day||c.day||'—')}</td><td>${period(h)}</td><td>${fmt(quantity,6)}</td><td>${price==null?'—':fmt(Number(price)*1000,6)}</td><td>${safe(contractPriceSource(c.contract_price_source||c.source||'初始合同'))}</td></tr>`;})).join('')||'<tr><td colspan="5">所选交割日暂无本人初始合同记录。</td></tr>';
    const adjustmentState=a=>{const month=own?.financial_status?.months?.find(m=>m.month===String(a.delivery_day||'').slice(0,7));return ledger.some(r=>r.day===a.delivery_day&&r.recovery_pending)?'pending_reference':(month?month.calendar_month_finalized:own?.financial_status?.calendar_month_finalized)?'final':'provisional';};
    const adjustmentRows=adjustments.map(a=>`<tr><td>${safe(a.delivery_day||'—')}</td><td>${fmt(a.original_total_yuan,2)}</td><td>${fmt(a.adjustment_yuan,2)}</td><td>${settlementStatus(adjustmentState(a))} · ${fmt(a.final_total_yuan,2)}</td><td>${(a.point_rows||[]).length?`<details><summary>${a.point_rows.length} 个调整点</summary><div class="table-scroll"><table class="world-table"><thead><tr><th>点</th><th>原账</th><th>复核后已知金额</th><th>调整</th><th>原回收</th><th>最终回收</th><th>参考价版本</th></tr></thead><tbody>${a.point_rows.map(p=>`<tr><td>${interval(p.point)}</td><td>${fmt(p.original_cash_yuan,6)}</td><td>${fmt(p.final_cash_yuan,6)}<br><small>${settlementStatus(p.settlement_status)}</small></td><td>${fmt(p.adjustment_yuan,6)}</td><td>${fmt(p.original_recovery_yuan,6)}</td><td>${fmt(p.final_recovery_yuan,6)}</td><td>${safe(p.old_reference_version||'—')} → ${safe(p.new_reference_version||'—')}</td></tr>`).join('')}</tbody></table></div></details>`:'—'}</td></tr>`).join('')||'<tr><td colspan="5">尚无月末调整记录。</td></tr>';
    const financialScope=JSON.stringify([room.id,own?.actor||null,room.delivery_day]);
    const financialDetails=$('world-financial-audit')?.dataset.scope===financialScope?['world-initial-contract-detail','world-adjustment-detail'].filter(id=>$(id)?.open):[];
    if($('world-financial-audit'))$('world-financial-audit').innerHTML=`<details id="world-initial-contract-detail" class="review-details"><summary>本人初始合同记录（${initial.length*24} 个小时记录）</summary><div class="table-scroll"><table class="world-table"><thead><tr><th>交割日</th><th>时段</th><th>电量 MWh</th><th>合同价 元/MWh</th><th>价源</th></tr></thead><tbody>${contractRows}</tbody></table></div></details><details id="world-adjustment-detail" class="review-details"><summary>月末结算调整（${adjustments.length} 笔；按原状态确认）</summary><div class="table-scroll"><table class="world-table"><thead><tr><th>交割日</th><th>原账总额</th><th>追加调整</th><th>已知总额（按状态确认）</th><th>逐点复核</th></tr></thead><tbody>${adjustmentRows}</tbody></table></div></details>`;
    if($('world-financial-audit'))$('world-financial-audit').dataset.scope=financialScope;
    hide('world-financial-audit',observer);hide('world-statement-audit',observer);
    financialDetails.forEach(id=>{if($(id))$(id).open=true;});
    hide('world-result',!room.completed);
    if(room.completed)html('world-result-text',observer?`<p>本房 ${fmt(room.total_physical_steps||96,0)} 个物理交割点已完成。当前为组织者观察身份，不适用个人净付款或个人结算状态；成员按各自主体核对账单与复盘。</p>`:`<p>${fmt(room.total_physical_steps||96,0)} 个物理交割点已完成。本人累计账单净付款 ${fmt(statement?.cumulative_known_yuan,2)} 元（${settlementStatus(statement?.phase)}）。任务、已交付与待完成数量见上方生产状态；结算明细以账本为准。</p>`);
    renderReview(teacher,own);
  }
  function renderOrganizer(){
    $('world-clock').append($('world-training-operation'));
    const room=data.room,o=data.organizer||{},clock=room.clock,timed=clock?.mode==='timed',running=!!clock?.running,trading=clock?.phase==='trading',delivery=clock?.phase==='delivery';
    defaultDetails('world-teacher',`${room.id}:${!!room.completed}`,false);
    hide('world-start',room.started);disable('world-start',busy||room.started||!data.actors?.some(a=>a.claimed));
    if($('world-members-entry')){$('world-members-entry').href='/manage?'+new URLSearchParams({world:room.id})+'#member-section';hide('world-members-entry',room.started);}
    disable('world-tick',busy||!room.started||room.completed||!!clock&&!delivery||timed&&running);disable('world-finish',busy||!room.started||room.completed||!!clock&&!delivery||timed&&running);
    hide('world-pause',!clock||!timed||!running||room.completed);hide('world-resume',!clock||!timed||running||!room.started||room.completed);
    $('world-resume').className='primary';text('world-resume',delivery?(room.steps===0?'开始物理交割':'继续物理交割'):'继续交易阶段');
    text('world-clock-help',room.completed?'本局已结束，可核对结算与同题练习。':!room.started?'成员选好主体后开赛；定时模式从开赛开始计时。':clock?.phase==='preparation'?'开盘前准备：可以查看信息和填写草稿；正式开盘后申报，草稿不保留队列优先权。':trading?(marketState(room)==='non_trading_day'?'今日按本场日历休市，不能人工申报或撤单；物理训练可继续。':marketState(room)==='no_delivery_window'?'本交易日无可申报交割日，申报与撤单关闭；物理训练可继续。':'暂停仅冻结时间；合法窗口的连续竞价仍按有效对手盘实时撮合，集中竞价需组织者统一出清。恢复后继续原剩余时间；自动模式按配置衔接下一阶段。'):delivery?`交易已结束，时钟${running?'运行中':'已暂停'}。${room.steps===0?'核对交易后开始物理交割；未成交报价将在首个交割点到期。':'可暂停核对已交割点。'} 生产和机组计划按所选D+2交割日生效；电池计划从下一未实现区间生效。`:'当天交割已完成，可核对日结算。');
    hide('world-step',!clock||room.completed||delivery);disable('world-step',busy||!room.started||timed&&running);hide('world-end-trading',!clock||!trading||room.completed);disable('world-end-trading',busy||timed&&running);hide('world-tick',!!clock&&!delivery);hide('world-finish',!!clock&&!delivery);
    text('world-tick',room.closed?'交割15分钟':'锁定合同并交割15分钟');text('world-finish',room.trading_day>=room.training_end_day?'完成最后交割并结束本局':room.closed?'完成当天交割并继续训练':'锁定合同并完成当天交割');
    const scenarioConfig=o.config?.scenario;
    const scenario=scenarioConfig&&typeof scenarioConfig==='object'?(scenarioConfig.scenario||'normal'):scenarioConfig;
    const opening=o.initial_contracts||{},manifest=opening.manifest||{},adjustmentSummary=o.settlement_adjustments||{};
    text('world-organizer-summary',`情景 ${names[scenario]||scenario||'—'}；种子 ${o.config?.seed??'—'}；日期范围 ${o.config?.start_day||room.start_day} 至 ${o.config?.end_day||room.training_end_day}；当前 ${Object.keys(o.claims||{}).length} 人；已实现物理点 ${o.row_count??o.rows?.length??0} 条、结算记录 ${o.ledger_count??o.ledger?.length??0} 条。\n初始合同簿：${opening.record_count??manifest.opening_record_count??0} 笔，有限开局组合（${manifest.origin==='historical_synthetic_registered_portfolio'?'合成登记组合':'合成组合'}），合同名义金额上限 ${fmt(manifest.fixed_notional_yuan_bound,2)} 元；买方付款上限 ${fmt(manifest.fixed_payment_yuan_bound,2)} 元，卖方收款上限 ${fmt(manifest.fixed_receipt_yuan_bound,2)} 元。它是已配置的有限初始合同，不是无限外部买卖账户。\n月末调整：${adjustmentSummary.record_count??0} 笔，涉及 ${adjustmentSummary.actor_count??0} 个主体。`);
    html('world-organizer-actors',Object.entries(o.claims||{}).map(([u,a])=>`<tr><td data-label="账号">${safe(u)}</td><td data-label="主体">${safe(data.actors?.find(x=>x.id===a)?.name||a)}</td><td data-label="类型">${safe(({generator:'发电企业',industrial:'用电企业',retailer:'售电公司',vpp:'虚拟电厂'})[data.actors?.find(x=>x.id===a)?.kind]||data.actors?.find(x=>x.id===a)?.kind||'—')}</td></tr>`).join('')||'<tr><td colspan="3">尚无参与者选择主体。</td></tr>');
    renderOrganizerRecords(o);
    text('world-organizer-state',JSON.stringify({config:o.config,state:o.state,assets:o.assets},null,2));text('world-organizer-rows',JSON.stringify({total:o.row_count??o.rows?.length??0,recent:o.rows||[]},null,2));text('world-organizer-audit',`操作审计：最近 ${o.audit_shown??o.audit?.length??0} / ${o.audit_total??o.audit?.length??0} 条摘要，省略 ${o.audit_omitted??0} 条；按最新在前排列。完整动作前证据、全部审计与账目保留在教师 ZIP。${o.audit_pending_index?` ${o.audit_pending_index} 条已提交证据尚待写入索引。`:''}\n`+JSON.stringify({initial_contracts:o.initial_contracts,settlement_adjustments:o.settlement_adjustments,ledger_count:o.ledger_count??o.ledger?.length??0,recent_ledger:o.ledger||[],audit:o.audit},null,2));renderPractice(o.retry,true);
  }
  function renderPractice(retry={},teacher=false){
    if(teacher&&(data.room?.completed||data.room?.practice||retry.state==='created')){const practice=$('world-teacher-practice');if(practice&&$('world-organizer-summary')?.previousElementSibling!==practice)$('world-organizer-summary').before(practice);}
    hide('world-retry',!teacher||retry.state!=='available');disable('world-retry',busy||retry.state!=='available');hide('world-retry-link',!retry.room_id);
    if(retry.room_id&&$('world-retry-link'))$('world-retry-link').href=link(view==='organizer'?'organizer':'enterprise',0,retry.room_id);
    if(teacher){const parent=data.room?.practice&&data.room?.parent_room_id;hide('world-parent-link',!parent);if(parent&&$('world-parent-link')){$('world-parent-link').href=link('organizer',selectedHour,parent);text('world-parent-link','查看原局 '+parent);}text('world-retry-link','返回同题练习 '+(retry.room_id||''));}
    if(!teacher){hide('world-parent-link',!data.room?.practice||!data.room?.parent_room_id||!data.own?.actor);if(data.room?.practice&&data.room.parent_room_id&&$('world-parent-link'))$('world-parent-link').href=link('enterprise',selectedHour,data.room.parent_room_id);text('world-retry-link','返回同题练习');}
    text('world-practice-help',data.room?.practice?'当前为同题练习；可查看本人的原局结果后返回。原局记录保留，练习沿用相同初始条件与外部情景，不作为公平比赛成绩。':retry.state==='created'?'本题重练已创建，仅原参与者可进入。清空练习订单、恢复初始合同和库存，使用相同种子与情景。练习不作为公平比赛成绩。':retry.state==='available'?'本局已完成，可由组织者在世界管理创建同题练习。原参与者保留主体与相同外部条件，可自行更换策略；成员刷新查看入口。':'同题练习需原局完成后由组织者创建；沿用同一训练房间、主体权限和结算规则。练习用于复盘，不作为公平比赛成绩。');
    if(trainingOperation?.read())['world-start','world-pause','world-resume','world-step','world-end-trading','world-tick','world-finish','world-retry'].forEach(id=>disable(id,true));trainingOperation?.draw();
  }
  function riskPreview(){
    if(!$('world-risk-preview'))return;
    const own=data?.own,qty=Number($('world-risk-qty').value);
    if(!own?.actor||!Number.isFinite(qty)||qty<=0){text('world-risk-preview','输入电量后查看假设成交对当前计划敞口的影响；不预测成交或结算。');return;}
    const signed=$('world-risk-side').value==='buy'?qty:-qty,info=hourInfo(own,selectedHour),residual=Number(info.planned_meter_mwh)-Number(info.contract_mwh)-signed;
    text('world-risk-preview',`假设本小时该方向成交 ${fmt(qty)} MWh，计划未覆盖量将为 ${fmt(residual)} MWh。此处只试算合同量对计划敞口的影响；成交价、量差电费及 V6 规则回收以实际账本为准。`);
  }
  function renderReview(teacher, own) {
    const review = data.review || {}, complete = !!data.room?.completed;
    $('world-review-panel').hidden = !complete || !own;
    $('world-practice').hidden = !complete&&!data.room?.practice&&!review.retry?.room_id;
    const exposure = {realized_spot_mwh:own?.totals?.realized_spot_mwh,planned_uncovered_mwh:own?.hourly?.reduce((sum,h)=>sum+Number(h.uncovered_mwh||0),0)};
    const impactReference=t=>{const points=(own?.ledger||[]).filter(r=>r.day===t.delivery_day&&Math.floor(Number(r.point??r.step)/4)===t.hour);return points.length===4&&points.every(r=>Number.isFinite(Number(r.reference_price_yuan_per_mwh)))?points.reduce((sum,r)=>sum+Number(r.reference_price_yuan_per_mwh),0)/4:null;};
    $('world-review-exposure').textContent = `训练范围累计已实现现货结算电量 ${fmt(exposure.realized_spot_mwh,6)} MWh（实际计量减已成交净合同；负数为净售电）。当前设定点的计划未覆盖量合计 ${fmt(exposure.planned_uncovered_mwh)} MWh，仅是计划假设，不代表任务已完成后仍需用电，也不是风险估计。`;
    $('world-impact-rows').innerHTML = review.contract_impacts?.length ? review.contract_impacts.map(t => `<tr><td>${safe(t.delivery_day)} · ${safe(t.trade_id)} / ${period(t.hour)}<small class="record-identity">该笔净付款变化 ${fmt(t.effect_yuan,6)} 元</small></td><td>${t.side === 'buy' ? '买入' : '卖出'} ${fmt(t.quantity_mwh,6)}</td><td>${fmt(t.price_yuan_per_mwh,6)}</td><td>${fmt(impactReference(t),6)}</td><td>${fmt(t.effect_yuan,6)}</td><td>${fmt(t.cash_without_this_contract_yuan,6)}</td></tr>`).join('') : '<tr><td colspan="6">没有本人成交合同；未成交或撤销的申报不计为合同收益。</td></tr>';
    const eventName = {order:'下单',orders:'下单','orders-batch':'批量下单','auction-submit':'竞价申报','auction-cancel':'竞价撤销',cancel:'撤单','cancel-period':'时段撤单',trade:'成交',plan:'计划变更','production-plan':'生产计划','generation-plan':'机组计划'};
    $('world-decision-rows').innerHTML = review.events?.length ? review.events.map(e => {
      const o = e.observation || {}, ref = e.observation_ref || {}, request = e.request || e.intent || {}, kind = e.event_type || e.action || e.kind, source = ref.source || o.source;
      const sourceText = source === 'published_snapshot' ? '页面引用的已发布快照' : '动作前服务端重建';
      const order = e.order_id == null ? '' : `委托${e.order_id}`, trade = e.trade_id == null ? '' : `成交${e.trade_id}`;
      const qty = e.quantity_mwh ?? request.quantity_mwh, price = e.price_yuan_per_mwh ?? request.price_yuan_per_mwh;
      const detail = `${qty == null ? '' : fmt(qty,6)+' MWh'}${price == null ? '' : ' × '+fmt(price,6)+' 元/MWh'}${e.outcome?.accepted === false ? ' · 未执行' : ''}`;
      const snapshot = {source:sourceText,version:ref.version || o.version,record_id:e.id,projection_version:ref.projection_version,step:o.step,revision:o.revision,market_event_index:o.market_event_index,action_market_event_index:o.action_market_event_index,public_world:o.public_world,forecast:o.forecast,own_state:o.own_state,own_exposure:o.own_exposure,server_state_at_action:{source:'动作时服务端重建',state:o.server_state_at_action},request,result:e.outcome,exposure_before:e.exposure_before,exposure_after:e.exposure_after,plan_before:e.plan_before,plan_after:e.plan_after};
      return `<tr><td>${safe(e.occurred_at_utc || e.recorded_at || '—')}</td><td>${safe(eventName[kind] || kind || '操作')}<br>${safe([order,trade].filter(Boolean).join(' / '))}</td><td>${safe(detail || '记录参数见快照')}</td><td><details><summary>${safe(sourceText)} · ${safe(String(ref.version || o.version || '').slice(0,12))}</summary><pre>${safe(JSON.stringify(snapshot,null,2))}</pre></details></td></tr>`;
    }).join('') : '<tr><td colspan="4">尚无本人操作记录；未操作不被推断为主动观望。</td></tr>';
    $('world-decision-download').disabled = busy || decisionDownloading || !own;
    renderPractice(review.retry, false);
    const comparison = review.comparison;
    $('world-practice-comparison').hidden = !complete || !own || !comparison;
    if (comparison) {
      const previous = comparison.previous || {}, current = comparison.current || {};
      const stats=current.production||current,hasMwh=stats.task_mwh!=null,hasUnits=stats.task_units!=null,metrics=[['账单净付款（元）','statement_total_yuan',2],['合同影响（元）','contract_effect_yuan',2],['实际计量（MWh）','meter_mwh',6],['已实现现货结算电量（MWh）','realized_spot_mwh',6],...(hasMwh?[['任务（MWh）','task_mwh',3],['已交付（MWh）','delivered_mwh',3],['待完成（MWh）','backlog_mwh',3]]:hasUnits?[['任务（单位）','task_units',3],['已交付（单位）','produced_units',3],['待完成（单位）','remaining_units',3]]:[])];
      $('world-practice-comparison').innerHTML = `<h3>本人与上一局的同题比较</h3><p>上局 ${safe(comparison.parent_room_id || data.room.parent_room_id)}；本局净付款−上局 ${fmt(comparison.difference_statement_yuan,2)} 元。保留相同初始条件和外部天气故障，策略可以改变实际调度、价格、产出与成本；这是已知题目的练习，不是公平比赛成绩或最优策略证明。付款较低不等于任务完成更好，发电收款不等于经营利润。</p><div class="table-scroll"><table class="world-table"><thead><tr><th>本人指标</th><th>上一局</th><th>本次练习</th></tr></thead><tbody>${metrics.map(([label,key,digits]) => `<tr><td>${safe(label)}</td><td>${fmt(previous[key],digits)}</td><td>${fmt(current[key],digits)}</td></tr>`).join('')}</tbody></table></div>`;
    }
  }
  function draftKey(){return `arena-world-draft:${data.account.username}:${roomId}:${data.own?.actor}:${selectedHour}`;}
  function draft(){try{return JSON.parse(sessionStorage.getItem(draftKey())||'null');}catch(_){return null;}}
  function saveDraft(){if(data?.own?.actor&&$('world-order-qty'))sessionStorage.setItem(draftKey(),JSON.stringify({quantity:$('world-order-qty').value,price:$('world-order-price').value,side:$('world-order-side').value}));}
  on('world-horizon-days','change',()=>{const custom=$('world-horizon-days').value==='custom';hide('world-end-field',!custom);disable('world-end-day',!custom);});
  on('world-date','change',()=>{if($('world-end-day')){$('world-end-day').min=$('world-date').value;if(!$('world-end-day').value||$('world-end-day').value<$('world-date').value)$('world-end-day').value=$('world-date').value;}});
  on('world-clock-mode','change',()=>{const manual=$('world-clock-mode').value==='manual';hide('world-clock-trading-field',manual);hide('world-clock-delivery-field',manual);disable('world-clock-trading-seconds',manual);disable('world-clock-delivery-seconds',manual);});
  if($('world-clock-mode'))$('world-clock-mode').dispatchEvent(new Event('change'));
  on('world-create-form','submit',e=>{e.preventDefault();if(!$('world-create-form').reportValidity())return;const horizon=$('world-horizon-days')?.value||'1';const target=new Date(`${$('world-date').value}T00:00:00Z`),start=new Date(target);start.setUTCDate(start.getUTCDate()-2);if(horizon==='1'&&[0,6].includes(start.getUTCDay())){message('目标日前两日是周末，按交易日规则无法为该目标提供申报窗口。请选择另一个目标日。','error');return;}const clock={mode:$('world-clock-mode').value,preparation_seconds:Number($('world-clock-preparation-seconds').value),auto_continue:true,...($('world-clock-mode').value==='timed'?{trading_seconds:Number($('world-clock-trading-seconds').value),delivery_seconds_per_step:Number($('world-clock-delivery-seconds').value)}:{})};act('create',{delivery_day:$('world-date').value,seed:Number($('world-seed').value),scenario:$('world-scenario').value,scripted_opponent:$('world-scripted').checked,horizon_days:horizon==='full_month'?null:1,...(horizon==='custom'?{training_end_day:$('world-end-day').value}:{}),clock});});
  on('world-delivery-day','change',()=>{if(busy)return;const input=$('world-delivery-day');if(!input.reportValidity())return;deliveryDay=input.value;location.assign(link(view));});
  on('world-actor','change',actorPreview);on('world-claim-form','submit',e=>{e.preventDefault();act('claim',{actor:$('world-actor').value});});
  on('world-actor-kind','change',()=>renderEnterprise(false));
  for(const [id,action,body] of [['world-start','start'],['world-pause','clock-pause'],['world-resume','clock-resume'],['world-step','clock-step'],['world-end-trading','clock-end-trading'],['world-tick','advance',{steps:1}],['world-finish','advance',{steps:96}],['world-retry','retry']])on(id,'click',()=>act(action,body));
  ['world-plan-mode','world-plan-value'].forEach(id=>on(id,'input',()=>{planDraft={key:`${data.room.id}:${data.own?.actor}:${data.room.delivery_day}`};}));
  on('world-plan-form','submit',e=>{e.preventDefault();if(!$('world-plan-form').reportValidity())return;const kind=actorKind(data.own);const body=kind==='industrial'?{mode:$('world-plan-mode')?.value||'normal',delivery_day:data.room.delivery_day}:kind==='generator'?{available_fraction:Number($('world-plan-value').value)}:{battery_mw:Number($('world-plan-value').value)};act('plan',body);});
  on('world-hours','click',e=>{
    const b=e.target.closest('[data-world-trade]');if(!b||busy)return;if(restoreOrderPending()){renderOrderPending();message('申报结果待核查，请先刷新核查。','error');return;}
    selectedHour=Number(b.dataset.worldTrade);bindContext();
    const own=data.own,info=hourInfo(own,selectedHour),available=Math.floor(Number(own.side==='sell'?info.available_sell_mwh:info.available_buy_mwh??info.available_mwh)*1000)/1000;
    text('world-order-title',`${data.room.delivery_day} ${period(selectedHour)} 申报`);
    text('world-order-context',`已成交净合同 ${fmt(info.contract_mwh)} MWh；还可申报 ${fmt(available)} MWh。上限是规则额度，不代表需求或保证供给。计划、敞口和库存请在企业工作台核对。`);
    html('world-order-side',(own.side==='both'?['buy','sell']:[own.side]).map(s=>`<option value="${s}">${s==='buy'?'买入':'卖出'}</option>`).join(''));
    const saved=draft();$('world-order-qty').max=available;$('world-order-qty').value=saved?.quantity||'';$('world-order-price').value=saved?.price||'';if(saved?.side&&[...$('world-order-side').options].some(o=>o.value===saved.side))$('world-order-side').value=saved.side;
    $('world-order-dialog').showModal();$('world-order-qty').focus();
  });
  ['world-order-qty','world-order-price','world-order-side'].forEach(id=>on(id,'input',saveDraft));
  on('world-order-enterprise','click',saveDraft);on('world-order-close','click',()=>$('world-order-dialog').close());
  on('world-order-form','submit',async e=>{e.preventDefault();if(busy||!$('world-order-form').reportValidity())return;const ok=await act('orders',{hour:selectedHour,side:$('world-order-side').value,quantity_mwh:Number($('world-order-qty').value),price_yuan_per_mwh:Number($('world-order-price').value)});if(ok){sessionStorage.removeItem(draftKey());$('world-order-dialog').close();}});
  on('world-orders','click',e=>{const b=e.target.closest('[data-world-cancel]');if(b)act('cancel',{order_id:Number(b.dataset.worldCancel)});});
  on('world-risk-form','submit',e=>e.preventDefault());
  on('world-risk-hour','change',()=>{selectedHour=Number($('world-risk-hour').value);bindContext();riskPreview();});
  ['world-risk-qty','world-risk-side'].forEach(id=>on(id,'input',riskPreview));
  on('world-refresh','click',async()=>{try{await load();message('已刷新。');}catch(e){message(e.message,'error');}});
  function download(payload,type,name){if(isLeaving())return;const url=URL.createObjectURL(new Blob([payload],{type})),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  function downloadBlob(blob,name){if(isLeaving())return;const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  on('world-download','click',()=>{const rows=data.own?.ledger||[],cols=['交割日','区间','结算状态','表计MWh','合同MWh','本人结算价元每MWh','参考价元每MWh','本人合同价元每kWh','合同价来源','合同现金元','量差电费元','规则回收元','物理计价元','合同影响元','已知账元','原账元','月末调整元','最终金额元','参考范围','样本点数'];const csv='\uFEFF'+[cols,...rows.map(r=>[r.day||'',interval(r.point??r.step),settlementStatus(r.settlement_status),r.meter_mwh??'',r.contract_mwh??'',r.price_yuan_per_mwh??'',r.reference_price_yuan_per_mwh??'',r.contract_price_yuan_per_kwh??'',contractPriceSource(r.contract_price_source),r.contract_cash_yuan??'',r.spot_cash_yuan??'',r.recovery_pending?'待结算':r.recovery_charge_yuan??'',r.physical_cash_yuan??'',r.contract_effect_yuan??'',r.cash_yuan??'',r.original_cash_yuan??r.cash_yuan??'',r.settlement_adjustment_yuan??0,rowFinal(data.own,r)?Number(r.original_cash_yuan??r.cash_yuan??0)+Number(r.settlement_adjustment_yuan||0):'',r.reference_scope||'',r.as_of_trade_count??''])].map(row=>row.map(v=>'"'+String(v??'').replaceAll('"','""')+'"').join(',')).join('\r\n');download(csv,'text/csv;charset=utf-8',`world-${data.room.id}-${data.own.actor}.csv`);});
  on('world-decision-download','click',async()=>{
    if(isLeaving()||busy||decisionDownloading||!data.own?.actor)return;
    const rid=data.room.id,actor=data.own.actor,query=new URLSearchParams({view:'enterprise',delivery_day:data.room.delivery_day});
    decisionDownloading=true;disable('world-decision-download',true);message('正在读取本人完整原始复盘证据，请保持此页。');
    try{
      const response=await fetch(`/api/world/rooms/${encodeURIComponent(rid)}/review-export?${query}`,{headers:{...window.ArenaUnit.headers(),'Content-Type':'application/json',Authorization:`Bearer ${token}`}});
      const responseText=await response.text();let exported;
      if(isLeaving())return;
      try{exported=JSON.parse(responseText);}catch{throw new Error('本人复盘返回内容无效，请刷新核对。');}
      if(response.status===202||exported?.code==='room_restoring')throw new Error('房间正在恢复，请稍候，正在自动重连。');
      if(!response.ok)throw new Error(exported?.error||`请求失败（${response.status}），请刷新核对。`);
      if(exported?.room_id!==rid||exported?.actor!==actor)throw new Error('导出房间或主体不一致，请刷新核对。');
      download(responseText,'application/json;charset=utf-8',`world-review-${rid}-${actor}.json`);message('已下载本人完整原始复盘 JSON；页面展示为轻量投影。');
    }catch(error){message(error.message,'error');}
    finally{decisionDownloading=false;disable('world-decision-download',busy||syncUnavailable||!data?.own?.actor);}
  });
  on('world-organizer-download','click',async()=>{
    if(isLeaving()||busy||archiveDownloading)return;
    const button=$('world-organizer-download');
    let status=$('world-archive-feedback');
    if(!status){status=document.createElement('p');status.id='world-archive-feedback';status.setAttribute('role','status');status.setAttribute('aria-live','polite');button.after(status);}
    archiveDownloading=true;button.disabled=true;status.textContent='正在生成完整教师 ZIP，完成后自动下载，请保持此页。';
    try{
      const response=await fetch(`/api/manage/decision-archive?room_id=${encodeURIComponent(data.room.id)}`,{headers:{...window.ArenaUnit.headers(),Authorization:`Bearer ${token}`}});
      if(!response.ok)throw new Error(`教师档案下载失败（HTTP ${response.status}）`);
      const blob=await response.blob();if(isLeaving())return;
      downloadBlob(blob,`training-${data.room.id}.zip`);status.textContent='已下载完整教师 ZIP。';
    }catch(error){if(!isLeaving())status.textContent=error.message;}
    finally{archiveDownloading=false;if(!isLeaving())button.disabled=busy||syncUnavailable;}
  });
  on('world-logout','click',()=>window.TrainingOperation.logout({token,stop:()=>{clearInterval(timer);mutationSerial++;document.querySelectorAll('button,input,select').forEach(node=>{node.disabled=true;});},feedback:text=>message(text,'','logout',true)}));
  if($('world-date')){const trading=new Date();while([0,6].includes(trading.getDay()))trading.setDate(trading.getDate()+1);trading.setDate(trading.getDate()+2);$('world-date').value=`${trading.getFullYear()}-${String(trading.getMonth()+1).padStart(2,'0')}-${String(trading.getDate()).padStart(2,'0')}`;window.TrainingSetup?.update();}
  bindContext();load().catch(e=>message(e.message,'error'));
  const timer=setInterval(()=>{if(!isLeaving()&&!busy&&!reading&&!document.hidden&&!syncTerminal&&!trainingOperation?.isChecking?.()&&(!trainingOperation?.read()||readFailure?.restoring)&&(!data?.room?.completed||syncUnavailable))load().catch(e=>message(e.message,'error','sync'));},30000);
  window.addEventListener('pagehide',()=>{clearInterval(timer);stopLive?.();});
})();
