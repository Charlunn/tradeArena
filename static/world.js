(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const token = sessionStorage.getItem('arena-management-token');
  if (!token) { location.replace('/login'); return; }
  const view = document.body.dataset.worldView;
  const routes = {public:'/world',trade:'/world/trade',enterprise:'/enterprise',organizer:'/manage/world'};
  const params = new URLSearchParams(location.search);
  let roomId = params.get('room'), selectedHour = Math.max(0,Math.min(23,Number(params.get('hour')) || 0));
  let data, busy=false, reading=false;
  const safe=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt=(value,digits=3)=>value!==null&&value!==undefined&&value!==''&&Number.isFinite(Number(value))?Number(value).toLocaleString('zh-CN',{minimumFractionDigits:digits,maximumFractionDigits:digits}):'—';
  const period=hour=>`${String(hour).padStart(2,'0')}:00–${String(hour+1).padStart(2,'0')}:00`;
  const interval=step=>`${String(Math.floor(step/4)).padStart(2,'0')}:${String(step%4*15).padStart(2,'0')}`;
  const secondsText=value=>{if(value==null||!Number.isFinite(Number(value)))return '—';const n=Math.max(0,Math.ceil(Number(value)));return `${Math.floor(n/60)}分${String(n%60).padStart(2,'0')}秒`;};
  const phaseText=value=>({trading:'交易阶段',delivery:'物理交割',review:'复核与日结算',waiting:'待开赛'})[value]||value||'待开赛';
  const nodes={west:'西部',central:'中部',east:'东部'};
  const names={normal:'正常供需',cloudy:'午间阴云',outage:'午间火电故障',congested:'线路收紧',tight:'供电紧张：故障与线路收紧',light_load:'低负荷：480单位生产任务'};
  const orderStatus={open:'未成交/部分成交',filled:'全部成交',cancelled:'已撤销',expired:'已到期'};
  const text=(id,value)=>{if($(id))$(id).textContent=value;};
  const html=(id,value)=>{if($(id))$(id).innerHTML=value;};
  const hide=(id,value)=>{if($(id))$(id).hidden=value;};
  const disable=(id,value)=>{if($(id))$(id).disabled=value;};
  const on=(id,event,handler)=>{if($(id))$(id).addEventListener(event,handler);};
  const message=(value,kind='')=>{text('world-message',value);$('world-message').className=kind;};
  function link(target,hour=selectedHour,id=roomId) {
    const query=new URLSearchParams();if(id)query.set('room',id);if(hour!=null)query.set('hour',hour);
    return routes[target]+(query.size?'?'+query:'');
  }
  function bindContext() {
    if(roomId){const url=new URL(location.href);url.searchParams.set('room',roomId);url.searchParams.set('hour',selectedHour);history.replaceState(null,'',url);}
    document.querySelectorAll('[data-world-link]').forEach(a=>{a.href=link(a.dataset.worldLink);a.classList.toggle('active',a.dataset.worldLink===view);});
    $('world-management').href='/manage'+(roomId?'?world='+encodeURIComponent(roomId):'');
    if($('world-risk-trade'))$('world-risk-trade').href=link('trade');
    if($('world-order-enterprise'))$('world-order-enterprise').href=link('enterprise');
  }
  async function api(path,body) {
    const response=await fetch(path,{method:body===undefined?'GET':'POST',headers:{'Content-Type':'application/json',Authorization:`Bearer ${token}`},...(body===undefined?{}:{body:JSON.stringify(body)})});
    const payload=await response.json();
    if(!response.ok){const error=new Error(payload.error||`请求失败（${response.status}），请刷新核对。`);error.status=response.status;throw error;}
    return payload;
  }
  async function load() {
    if(reading)return;
    reading=true;
    try {
      const payload=await api((roomId?`/api/world/rooms/${encodeURIComponent(roomId)}`:'/api/world')+'?view='+view);
      data=payload;if(data.room)roomId=data.room.id;bindContext();render();
    } catch(error) {
      // A denied or missing explicit room never switches to another room.
      if([403,404].includes(error.status)){
        data=undefined;hide('world-content',true);hide('world-clock',true);hide('world-teacher',true);hide('world-empty',false);
        text('world-empty',error.status===404?'指定房间不存在，请向组织者核对入口。':view==='organizer'?'本账号没有组织者权限，请进入企业工作台或省级公开信息。':'本账号未在开赛前选择该房间主体，无法进入。请返回管理联系组织者，下一房间在开赛前选择。');
        if(view==='organizer'){$('world-teacher')?.remove();$('world-clock')?.remove();$('world-content').replaceChildren();}
      }
      throw error;
    } finally {reading=false;}
  }
  function setBusy(value){busy=value;document.body.dataset.worldBusy=String(value);document.querySelectorAll('button').forEach(b=>b.disabled=value);if(!value&&data)render();}
  async function act(action,body={}){
    if(busy)return false;
    setBusy(true);message('正在处理，请等待状态更新…','busy');
    try {
      const path=action==='create'?'/api/world/rooms':`/api/world/rooms/${encodeURIComponent(roomId)}/${action}`;
      const evidence=['orders','cancel','plan'].includes(action)&&data?.observation_version?{observation_version:data.observation_version}:{};
      const payload=await api(path+'?view='+view,action==='create'?body:{...body,...evidence,revision:data.room.revision});
      if(payload.room){data=payload;roomId=payload.room.id;bindContext();}
      await load();
      const messages={orders:'委托已提交，请查看成交与剩余量。',cancel:'委托已撤销。',retry:'同题练习已创建，原参与者的初始状态已恢复。',advance:'交割与结算已更新。','clock-pause':'仿真时钟已暂停。','clock-resume':'仿真时钟已恢复。','clock-step':'已推进一步；到达阶段边界时会自动暂停。','clock-end-trading':'交易阶段已结束，时钟已暂停。'};
      message(messages[action]||'状态已更新。');return true;
    }catch(error){
      const messages={'stale revision':'房间状态已变化，本次未执行。已刷新，请核对后自行决定。','not a participant in this room':'本账号未在开赛前选择主体，不能进入该房间。','quantity exceeds remaining actor forecast bound':'申报量超过本人剩余预测上限，本次未执行。','trading is closed':'合约窗口已关闭，本次未执行。','contract window is closed':'合约窗口已关闭，本次未执行。','pause the clock before manual advance':'请先暂停时钟，再手动推进。','clock is not in an active phase':'当前阶段不能控制时钟。','clock is not in trading preparation':'当前已不在交易准备阶段。','clock already started':'时钟已经启动。','clock is already running':'时钟正在运行。','manual clock uses single steps':'手动模式请使用“推进一步”。','clock stopped after a processing error; inspect the saved room':'时钟因处理错误停止，请检查房间记录。','room clock is not in an active phase':'当前阶段不能推进时钟。','actor unavailable':'该主体不可用或已被选择，请刷新后另选。','finish the current world room first':'请先完成当前单日房间。'};
      message(messages[error.message]||error.message,'error');try{await load();}catch(_){}return false;
    }finally{setBusy(false);}
  }
  function render(){
    if(!data)return;
    const teacher=!!data.viewer?.organizer||['admin','super_admin'].includes(data.account?.role),room=data.room;
    text('world-who',(data.account?.name||'训练成员')+(data.viewer?.name?' · '+data.viewer.name:''));hide('world-organizer-link',!teacher);hide('world-empty',!!room);hide('world-content',!room);
    hide('world-teacher',view!=='organizer'||!teacher);hide('world-clock',view!=='organizer'||!teacher||!room);
    hide('world-create-form',!!room&&!room.completed);
    if(!room){if($('world-teacher'))$('world-teacher').open=true;if(data.unavailable_rooms?.length)message('部分房间无法恢复，原记录已保留：'+data.unavailable_rooms.join('、'),'error');return;}
    const clock=room.clock,phase=room.completed?'已结束':room.closed?'物理交割中':room.started?'合约交易中':'等待开赛';
    const clockLine=clock?`<br><strong>${phaseText(clock.phase)} · ${clock.mode==='manual'?'手动单步，无自动计时':`${clock.running?'仿真运行中':'已暂停'} · ${clock.phase==='trading'?'阶段剩余':'下一步剩余'} ${secondsText(clock.phase==='trading'?clock.phase_remaining_seconds:clock.remaining_seconds)}`}</strong>　交易步 ${clock.trade_step??0}/20　仿真时间 ${safe(clock.simulated_trading_time||'—')}${clock.error?`　错误：${safe(clock.error)}`:''}${clock.mode==='timed'?`<br>本场时钟设置：每交易阶段 ${fmt(clock.trading_seconds,0)} 秒；每交割步 ${fmt(clock.delivery_seconds_per_step,0)} 秒。`:''}`:'';
    html('world-status',`<strong>${phase}</strong>　房间 ${safe(room.id)}　交割日 ${safe(room.delivery_day)}　进度 ${room.steps}/96${room.practice?'<br><strong>同题练习 · 已见过本题，不作为公平比赛成绩</strong>':''}${clockLine}<br>${data.viewer?.name?'我的主体：'+safe(data.viewer.name)+'。':'尚未选择主体，请在企业工作台选择。'} ${room.scripted_opponent?'透明火电脚本对手已启用。':'脚本对手关闭，由参与者自行报价。'}`);
    renderPublic();
    if(view==='organizer')renderOrganizer();
    if(view==='trade')renderTrade();
    if(view==='enterprise')renderEnterprise(teacher);
  }
  function renderPublic(){
    const w=data.public_world||{},weather=w.weather||{};
    text('world-weather',`已知天气：云量 ${fmt(Number(weather.cloud)*100,1)}% · 风力系数 ${fmt(weather.wind_factor)}。已实现节点价：${w.last_prices?Object.entries(w.last_prices).map(([n,p])=>`${nodes[n]||n} ${fmt(p,2)}`).join(' / ')+' 元/MWh':'尚未产生'}`);
    text('world-notices',(w.public_notices||[]).length?'已发布事件：'+w.public_notices.map(n=>`${{thermal_outage:'火电故障',teacher_thermal_outage:'教师火电故障'}[n.kind]||n.kind}（第${n.published_step}点发布）`).join('；'):'当前没有已发布的故障公告。');
    text('world-forecast-help',`发行时间 ${data.forecast?.issued_time||'—'}，发行点 ${data.forecast?.issued_step??'—'}，交割日 ${data.forecast?.delivery_day||'—'}。风光条件均值预报未校准，不是未来实际发电，也不是本人容量。`);
    html('world-forecast',Array.from({length:24},(_,h)=>{const points=(data.forecast?.points||[]).filter(p=>p.step>=h*4&&p.step<(h+1)*4);return `<tr><td>${period(h)}</td><td>${fmt(points.reduce((s,p)=>s+Number(p.solar_mw),0)/4)}</td><td>${fmt(points.reduce((s,p)=>s+Number(p.wind_mw),0)/4)}</td></tr>`;}).join(''));
    const history=data.history||[];
    text('world-history-help',`已经交割 ${data.room.steps}/96 点；下表只显示已经实现的 ${history.length} 个区间。`);
    html('world-history',history.length?history.map(h=>`<tr><td>${interval(h.step)}</td><td>${fmt(h.total_supply_mw)}</td><td>${fmt(h.total_requested_mw)}</td><td>${fmt(h.total_unserved_mwh)}</td><td>${fmt(h.prices_yuan_per_mwh?.west,2)}</td><td>${fmt(h.prices_yuan_per_mwh?.central,2)}</td><td>${fmt(h.prices_yuan_per_mwh?.east,2)}</td></tr>`).join(''):'<tr><td colspan="7">还未开始物理交割；预报与报价不是已实现结果。</td></tr>');
  }
  function renderTrade(){
    const room=data.room,own=data.own?.actor?data.own:null,book=data.book||[];
    text('world-contract-help',!own?'请先在企业工作台选择自己的主体。':room.closed?'合约窗口已关闭；查看本人成交与已到期委托。':!room.started?'等待组织者开赛。':'交易窗口开放；窄屏可左右滑动查看盘口，右侧申报按钮固定。');
    const quote=o=>o?`${fmt(o.price_yuan_per_mwh,2)} / ${fmt(o.remaining_mwh)}<br><small>${safe(o.actor_name||o.actor)} · ${['script','scripted'].includes(o.source)?'脚本':'参与者'}</small>`:'—';
    html('world-hours',Array.from({length:24},(_,h)=>{const info=own?.hourly?.find(x=>x.hour===h)||{},asks=book.filter(o=>o.hour===h&&o.side==='sell').sort((a,b)=>a.price_yuan_per_mwh-b.price_yuan_per_mwh||a.id-b.id),bids=book.filter(o=>o.hour===h&&o.side==='buy').sort((a,b)=>b.price_yuan_per_mwh-a.price_yuan_per_mwh||a.id-b.id);return `<tr><td>${period(h)}</td><td>${own?fmt(info.available_mwh):'—'}</td><td>${own?fmt(info.contract_mwh):'—'}</td><td class="world-sell">${quote(asks[0])}</td><td class="world-buy">${quote(bids[0])}</td><td><button type="button" data-world-trade="${h}" class="outline" ${busy||!own||!room.started||room.closed||Number(info.available_mwh)<.001?'disabled':''}>申报</button></td></tr>`;}).join(''));
    text('world-usage',own?`已用 ${own.actions_used} 次；剩余 ${own.actions_remaining} 次。挂单、撤销沿用撮合器额度；拒绝不扣次数。`:'未选择主体，无本人委托。');
    html('world-orders',own?.orders?.length?own.orders.map(o=>`<tr><td>${safe(o.id)}</td><td>${period(o.hour)}</td><td>${o.side==='buy'?'买入':'卖出'}</td><td>${fmt(o.price_yuan_per_mwh)}</td><td>${fmt(o.quantity_mwh)}</td><td>${fmt(o.remaining_mwh)}</td><td>${safe(orderStatus[o.status]||o.status)}</td><td>${o.status==='open'&&!room.closed?`<button class="outline" type="button" data-world-cancel="${o.id}" ${busy?'disabled':''}>撤销</button>`:'—'}</td></tr>`).join(''):'<tr><td colspan="8">尚无本人委托。</td></tr>');
    text('world-trades',own?.trades?.length?'本人成交：'+own.trades.map(t=>`${period(t.hour)} ${fmt(t.quantity_mwh)} MWh × ${fmt(t.price_yuan_per_mwh)} 元/MWh = ${fmt(t.quantity_mwh*t.price_yuan_per_mwh,2)} 元`).join('；'):'尚无本人成交。');
  }
  function actorPreview(){
    const id=data?.own?.actor||$('world-actor')?.value,actor=data?.actors?.find(a=>a.id===id);
    html('world-actor-description',actor?`<p class="world-actor-note"><strong>${safe(actor.name)}</strong> · ${safe(nodes[actor.node]||actor.node)} · ${actor.side==='buy'?'仅买入':actor.side==='sell'?'仅卖出':'可买卖'}<br>${safe(actor.description||'')}</p>`:'');
  }
  function renderEnterprise(teacher){
    const room=data.room,own=data.own?.actor?data.own:null;
    hide('world-claim-form',!!own||room.started);
    const selected=$('world-actor').value;
    html('world-actor','<option value="">请选择主体</option>'+(data.actors||[]).map(a=>`<option value="${safe(a.id)}" ${!a.claimable||a.claimed?'disabled':''}>${safe(a.name)} · ${a.side==='buy'?'买方':a.side==='sell'?'卖方':'双向'}${a.scripted?' · 脚本对手':a.claimed?' · 已认领':''}</option>`).join(''));
    if([...$('world-actor').options].some(o=>o.value===selected&&!o.disabled))$('world-actor').value=selected;
    text('world-own-help',own?`已选择 ${own.name}，本房间不能更换主体。`:room.started?'已开赛，未选主体的账号无法加入。下一房间请在开赛前选择。':'独立单日模式允许已启用成员自选，不继承月度房间分配。每人使用自己的账号，选择后不能更换，开赛后不能再选择。');actorPreview();
    const planning=own&&room.started&&['factory','battery'].includes(own.actor)&&!room.completed;hide('world-plan-form',!planning);
    if(planning){const factory=own.actor==='factory';text('world-plan-label',factory?'下一时点生产功率（MW，0–84）':'电池计划（MW；正充电、负放电，−10–10）');$('world-plan-value').min=factory?0:-10;$('world-plan-value').max=factory?84:10;if(document.activeElement!==$('world-plan-value'))$('world-plan-value').value=own.plan?.[factory?'factory_mw':'battery_mw']??(factory?own.hourly?.[0]?.forecast_mwh:0);}
    text('world-production',own?.production?`本企业任务 ${fmt(own.production.task_units)} 教学单位；已产出 ${fmt(own.production.produced)}，剩余 ${fmt(own.production.remaining)}。1 MWh实际用电对应1单位，欠供会减少产出；结束未交任务按800元/单位计罚损。`:'');
    const r=own?.resources;text('world-resources',own?.actor==='battery'?`本人电池储能 ${fmt(r?.stored_mwh)} / ${fmt(r?.capacity_mwh)} MWh，效率 ${fmt(Number(r?.efficiency)*100,0)}%。实际功率受库存边界限制。`:own?.actor==='hydro'?`本人水库库存 ${fmt(r?.reservoir_m3,0)} / ${fmt(r?.capacity_m3,0)} m³。`:'');
    html('world-exposure',own?own.hourly.map(h=>`<tr><td>${period(h.hour)}</td><td>${fmt(h.forecast_mwh)}</td><td>${fmt(h.planned_meter_mwh)}</td><td>${fmt(h.contract_mwh)}</td><td>${fmt(h.uncovered_mwh)}</td><td>${fmt(h.open_quantity_mwh)}</td><td>${fmt(h.available_mwh)}</td><td><a href="${link('trade',h.hour)}">合约交易</a></td></tr>`).join(''):'<tr><td colspan="8">选择主体后查看本企业计划与敞口。</td></tr>');
    const sides=own?.side==='both'?['buy','sell']:own?.side?[own.side]:[];
    if($('world-risk-side').dataset.actor!==own?.actor){html('world-risk-side',sides.map(s=>`<option value="${s}">${s==='buy'?'买入':'卖出'}</option>`).join(''));$('world-risk-side').dataset.actor=own?.actor||'';}
    $('world-risk-hour').value=selectedHour;riskPreview();
    const totals=own?.totals,ledger=own?.ledger||[];
    text('world-total',totals?`已结算净付款 ${fmt(totals.cash_yuan,2)} 元；合同付款 ${fmt(totals.contract_cash_yuan,2)} 元，现货差额项 ${fmt(totals.spot_cash_yuan,2)} 元；实际电量 ${fmt(totals.meter_mwh,6)} MWh。`:'选择自己的主体后查看个人结算。');
    text('world-cash-explanation',totals&&ledger.length?`同一已实现计量和节点价格：物理计价 ${fmt(totals.physical_cash_yuan,2)} 元 + 合同现金差额 ${fmt(totals.contract_effect_yuan,2)} 元 = 净付款 ${fmt(totals.cash_yuan,2)} 元。合同差额为${Number(totals.contract_effect_yuan)<0?'负：付款减少／收款增加':Number(totals.contract_effect_yuan)>0?'正：付款增加／收款减少':'零'}。只解释已交割点，不是未来收益预测；合同不能补足缺电或免除欠交罚损。`:'尚无已实现付款可拆分。');
    disable('world-download',busy||!ledger.length);
    html('world-ledger',ledger.length?ledger.map(r=>`<tr><td>${interval(r.step)}</td><td>${fmt(r.meter_mwh,6)}</td><td>${fmt(r.contract_mwh,6)}</td><td>${fmt(r.price_yuan_per_mwh,6)}</td><td>${fmt(r.reference_price_yuan_per_mwh,6)}</td><td>${fmt(r.contract_cash_yuan,6)}</td><td>${fmt(r.spot_cash_yuan,6)}</td><td>${fmt(r.cash_yuan,6)}</td></tr>`).join(''):'<tr><td colspan="8">尚无已交割的个人账单。</td></tr>');
    hide('world-result',!room.completed);
    if(room.completed){const result=data.result||{},outcome=result.own||{},c=result.counterfactual;let value=`<p>96点交割完成。公共清算余额 ${fmt(result.public_balance_yuan,6)} 元（应接近0）。本人累计净付款 ${fmt(outcome.cash_yuan??totals?.cash_yuan,2)} 元。</p>`;if(own?.actor==='factory')value+=`<p>完成任务 ${fmt(outcome.produced??own.production?.produced)} 单位；未交 ${fmt(outcome.remaining??own.production?.remaining)} 单位；欠交罚损 ${fmt(outcome.undelivered_penalty_yuan,2)} 元；本任务贡献结果 ${fmt(outcome.contribution_yuan,2)} 元。贡献 = 产出×650 − 电费 − 欠交×800，仅适合同工厂同任务比较。</p>`;if(c?.available===false)value+='<p>正常情景对照暂未生成，实际交割结果已保存。</p>';if(c?.available===true)value+=`<p>相同任务、计划与合同的正常情景净付款 ${fmt(c.normal_cash_yuan,2)} 元；本情景 ${fmt(c.actual_cash_yuan,2)} 元；本情景−正常 ${fmt(c.difference_cash_yuan,2)} 元。负差表示付款减少或收款增加，不等于物理任务完成更好。${own?.actor==='factory'?`正常产出 ${fmt(c.normal_produced)}，本情景产出 ${fmt(c.actual_produced)}；正常贡献 ${fmt(c.normal_contribution_yuan,2)}，本情景 ${fmt(c.actual_contribution_yuan,2)} 元（已计罚损）。`:''}</p>`;html('world-result-text',value);}
    renderReview(teacher,own);
  }
  function renderOrganizer(){
    const room=data.room,o=data.organizer||{},clock=room.clock,timed=clock?.mode==='timed',running=!!clock?.running,trading=clock?.phase==='trading',delivery=clock?.phase==='delivery';
    if(room.completed)$('world-teacher').open=true;
    hide('world-start',room.started);disable('world-start',busy||room.started||!data.actors?.some(a=>a.claimed));
    disable('world-tick',busy||!room.started||room.completed||!!clock&&!delivery||timed&&running);disable('world-finish',busy||!room.started||room.completed||!!clock&&!delivery||timed&&running);
    hide('world-pause',!clock||!timed||!running||room.completed);hide('world-resume',!clock||!timed||running||!room.started||room.completed);
    $('world-resume').className='primary';text('world-resume',delivery?(room.steps===0?'开始物理交割':'继续物理交割'):'继续交易阶段');
    text('world-clock-help',!room.started?'成员选好主体后开赛；定时模式从开赛开始计时。':trading?'暂停冻结全场进度但仍允许申报；恢复后继续原剩余时间。交易结束自动暂停。':delivery?`交易已结束，时钟${running?'运行中':'已暂停'}。${room.steps===0?'核对交易后开始物理交割；未成交报价将在首个交割点到期。':'可暂停核对已交割点。'} 生产与电池计划只调整下一点。`:'当天交割已完成，可核对结算或创建下一房间。');
    hide('world-step',!clock||room.completed||delivery);disable('world-step',busy||!room.started||timed&&running);hide('world-end-trading',!clock||!trading||room.completed);disable('world-end-trading',busy||timed&&running);hide('world-tick',!!clock&&!delivery);hide('world-finish',!!clock&&!delivery);
    text('world-tick',room.closed?'交割15分钟':'锁定合同并交割15分钟');text('world-finish',room.closed?'完成当天交割':'锁定合同并完成当天交割');
    text('world-organizer-summary',`情景 ${names[o.config?.scenario]||o.config?.scenario||'—'}；种子 ${o.config?.seed??'—'}；任务 ${fmt(o.config?.factory_task_units)} 单位；当前 ${Object.keys(o.claims||{}).length} 人。`);
    html('world-organizer-actors',Object.entries(o.claims||{}).map(([u,a])=>`<tr><td>${safe(u)}</td><td>${safe(data.actors?.find(x=>x.id===a)?.name||a)}</td><td>${safe(JSON.stringify(o.plans?.[a]||{}))}</td></tr>`).join('')||'<tr><td colspan="3">尚无参与者选择主体。</td></tr>');
    text('world-organizer-state',JSON.stringify({config:o.config,state:o.state},null,2));text('world-organizer-rows',JSON.stringify(o.rows||[],null,2));text('world-organizer-audit',JSON.stringify({ledger:o.ledger,audit:o.audit,result:o.result},null,2));renderPractice(o.retry,true);
  }
  function renderPractice(retry={},teacher=false){
    hide('world-retry',!teacher||retry.state!=='available');disable('world-retry',busy||retry.state!=='available');hide('world-retry-link',!retry.room_id);
    if(retry.room_id&&$('world-retry-link'))$('world-retry-link').href=link(view==='organizer'?'organizer':'enterprise',0,retry.room_id);
    text('world-practice-help',retry.state==='created'?'本题重练已创建，仅原参与者可进入。清空订单和持仓、恢复初始状态，保留相同外部天气与故障。练习不作为公平比赛成绩。':retry.state==='available'?'本局已完成，可由组织者在世界管理创建同题练习。原参与者保留主体与相同外部条件，可自行更换策略；成员刷新查看入口。':'同题练习需要原局完成，由组织者创建；首版支持完整单日买卖方，不支持含储能参与者或多人公平比赛排名。');
  }
  function riskPreview(){
    if(!$('world-risk-preview'))return;
    const own=data?.own,qty=Number($('world-risk-qty').value),price=Number($('world-risk-price').value),raw=$('world-assumed-reference').value;
    if(!own?.actor||!raw||!Number.isFinite(qty)||qty<=0||!Number.isFinite(price)){text('world-risk-preview','可自行输入假设东部参考价，试算现金差额；不是系统预测，也不会提交该假设。');return;}
    const reference=Number(raw);if(!Number.isFinite(reference)||reference<0||reference>10000){text('world-risk-preview','假设参考价须在0–10000元/MWh内。');return;}
    const signed=$('world-risk-side').value==='buy'?qty:-qty,info=own.hourly.find(h=>h.hour===selectedHour),effect=signed*(price-reference),residual=Number(info.planned_meter_mwh)-Number(info.contract_mwh)-signed;
    text('world-risk-preview',`若全量以假设合同价成交、参考价为 ${fmt(reference,2)}：本小时合同现金差额 ${fmt(effect,2)} 元（${effect<0?'付款减少／收款增加':effect>0?'付款增加／收款减少':'无差额'}）；成交后计划未覆盖量 ${fmt(residual)} MWh。自行假设试算；实际可能部分成交、中点价成交或未成交，物理计量另行结算。`);
  }
  function renderReview(teacher, own) {
    const review = data.review || {}, complete = !!data.room?.completed;
    $('world-review-panel').hidden = !complete || !own;
    $('world-practice').hidden = !complete;
    const exposure = review.exposure || {};
    $('world-review-exposure').textContent = `全日已实现现货结算电量 ${fmt(exposure.realized_spot_mwh,6)} MWh（实际计量减已成交净合同；负数为净售电）。当前设定点的计划未覆盖量合计 ${fmt(exposure.planned_uncovered_mwh)} MWh，仅是计划假设，不代表任务已完成后仍需用电，也不是风险估计。`;
    $('world-impact-rows').innerHTML = review.contract_impacts?.length ? review.contract_impacts.map(t => `<tr><td>${safe(t.trade_id)} / ${period(t.hour)}</td><td>${t.side === 'buy' ? '买入' : '卖出'} ${fmt(t.quantity_mwh,6)}</td><td>${fmt(t.price_yuan_per_mwh,6)}</td><td>${fmt(t.reference_price_yuan_per_mwh,6)}</td><td>${fmt(t.effect_yuan,6)}</td><td>${fmt(t.cash_without_this_contract_yuan,6)}</td></tr>`).join('') : '<tr><td colspan="6">没有本人成交合同；未成交或撤销的申报不计为合同收益。</td></tr>';
    const eventName = {order:'下单',orders:'下单',cancel:'撤单',trade:'成交',plan:'计划变更'};
    $('world-decision-rows').innerHTML = review.events?.length ? review.events.map(e => {
      const o = e.observation || {}, ref = e.observation_ref || {}, request = e.request || {}, kind = e.event_type || e.action, source = ref.source || o.source;
      const sourceText = source === 'published_snapshot' ? '页面引用的已发布快照' : '动作前服务端重建';
      const order = e.order_id == null ? '' : `委托${e.order_id}`, trade = e.trade_id == null ? '' : `成交${e.trade_id}`;
      const qty = e.quantity_mwh ?? request.quantity_mwh, price = e.price_yuan_per_mwh ?? request.price_yuan_per_mwh;
      const detail = `${qty == null ? '' : fmt(qty,6)+' MWh'}${price == null ? '' : ' × '+fmt(price,6)+' 元/MWh'}${e.outcome?.accepted === false ? ' · 未执行' : ''}`;
      const snapshot = {source:sourceText,version:ref.version || o.version,step:o.step,revision:o.revision,public_world:o.public_world,forecast:o.forecast,own_state:o.own_state,own_exposure:o.own_exposure,exposure_before:e.exposure_before,exposure_after:e.exposure_after,plan_before:e.plan_before,plan_after:e.plan_after};
      return `<tr><td>${safe(e.occurred_at_utc || e.recorded_at || '—')}</td><td>${safe(eventName[kind] || kind || '操作')}<br>${safe([order,trade].filter(Boolean).join(' / '))}</td><td>${safe(detail || '记录参数见快照')}</td><td><details><summary>${safe(sourceText)} · ${safe(String(ref.version || o.version || '').slice(0,12))}</summary><pre>${safe(JSON.stringify(snapshot,null,2))}</pre></details></td></tr>`;
    }).join('') : '<tr><td colspan="4">尚无本人操作记录；未操作不被推断为主动观望。</td></tr>';
    $('world-decision-download').disabled = busy || !own;
    renderPractice(review.retry, false);
    const comparison = review.comparison;
    $('world-practice-comparison').hidden = !complete || !own || !comparison;
    if (comparison) {
      const previous = comparison.previous || {}, current = comparison.current || {};
      const metrics = [['净付款（元）','cash_yuan',2],['合同现金差额（元）','contract_effect_yuan',2],['实际计量（MWh）','meter_mwh',6],['已实现现货结算电量（MWh）','realized_spot_mwh',6],...(own?.actor === 'factory' ? [['完成任务（单位）','produced',3],['未交任务（单位）','remaining',3],['欠交罚损（元）','undelivered_penalty_yuan',2],['任务贡献（元）','contribution_yuan',2]] : [])];
      $('world-practice-comparison').innerHTML = `<h3>本人与上一局的同题比较</h3><p>上局 ${safe(comparison.parent_room_id || data.room.parent_room_id)}；本局净付款−上局 ${fmt(comparison.difference_cash_yuan,2)} 元。保留相同初始条件和外部天气故障，策略可以改变实际调度、价格、产出与成本；这是已知题目的练习，不是公平比赛成绩或最优策略证明。付款较低不等于任务完成更好，发电收款不等于经营利润。</p><div class="table-scroll"><table class="world-table"><thead><tr><th>本人指标</th><th>上一局</th><th>本次练习</th></tr></thead><tbody>${metrics.map(([label,key,digits]) => `<tr><td>${safe(label)}</td><td>${fmt(previous[key],digits)}</td><td>${fmt(current[key],digits)}</td></tr>`).join('')}</tbody></table></div>`;
    }
  }
  function draftKey(){return `arena-world-draft:${data.account.username}:${roomId}:${selectedHour}`;}
  function draft(){try{return JSON.parse(sessionStorage.getItem(draftKey())||'null');}catch(_){return null;}}
  function saveDraft(){if(data?.own?.actor&&$('world-order-qty'))sessionStorage.setItem(draftKey(),JSON.stringify({quantity:$('world-order-qty').value,price:$('world-order-price').value,side:$('world-order-side').value}));}
  on('world-clock-mode','change',()=>{const manual=$('world-clock-mode').value==='manual';hide('world-clock-trading-field',manual);hide('world-clock-delivery-field',manual);disable('world-clock-trading-seconds',manual);disable('world-clock-delivery-seconds',manual);});
  if($('world-clock-mode'))$('world-clock-mode').dispatchEvent(new Event('change'));
  on('world-create-form','submit',e=>{e.preventDefault();if(!$('world-create-form').reportValidity())return;const clock={mode:$('world-clock-mode').value,...($('world-clock-mode').value==='timed'?{trading_seconds:Number($('world-clock-trading-seconds').value),delivery_seconds_per_step:Number($('world-clock-delivery-seconds').value)}:{})};act('create',{delivery_day:$('world-date').value,seed:Number($('world-seed').value),scenario:$('world-scenario').value,scripted_opponent:$('world-scripted').checked,clock});});
  on('world-actor','change',actorPreview);on('world-claim-form','submit',e=>{e.preventDefault();act('claim',{actor:$('world-actor').value});});
  for(const [id,action,body] of [['world-start','start'],['world-pause','clock-pause'],['world-resume','clock-resume'],['world-step','clock-step'],['world-end-trading','clock-end-trading'],['world-tick','advance',{steps:1}],['world-finish','advance',{steps:96}],['world-retry','retry']])on(id,'click',()=>act(action,body));
  on('world-plan-form','submit',e=>{e.preventDefault();if($('world-plan-form').reportValidity())act('plan',{[data.own.actor==='factory'?'factory_mw':'battery_mw']:Number($('world-plan-value').value)});});
  on('world-hours','click',e=>{
    const b=e.target.closest('[data-world-trade]');if(!b||busy)return;
    selectedHour=Number(b.dataset.worldTrade);bindContext();
    const own=data.own,info=own.hourly.find(h=>h.hour===selectedHour),available=Math.floor(Number(info.available_mwh)*1000)/1000;
    text('world-order-title',`${data.room.delivery_day} ${period(selectedHour)} 申报`);
    text('world-order-context',`已成交净合同 ${fmt(info.contract_mwh)} MWh；还可申报 ${fmt(available)} MWh。上限是规则额度，不代表需求或保证供给。计划、敞口和库存请在企业工作台核对。`);
    html('world-order-side',(own.side==='both'?['buy','sell']:[own.side]).map(s=>`<option value="${s}">${s==='buy'?'买入':'卖出'}</option>`).join(''));
    const saved=draft();$('world-order-qty').max=Math.min(100,available);$('world-order-qty').value=saved?.quantity||'';$('world-order-price').value=saved?.price||'284';if(saved?.side&&[...$('world-order-side').options].some(o=>o.value===saved.side))$('world-order-side').value=saved.side;
    $('world-order-dialog').showModal();$('world-order-qty').focus();
  });
  ['world-order-qty','world-order-price','world-order-side'].forEach(id=>on(id,'input',saveDraft));
  on('world-order-enterprise','click',saveDraft);on('world-order-close','click',()=>$('world-order-dialog').close());
  on('world-order-form','submit',async e=>{e.preventDefault();if(busy||!$('world-order-form').reportValidity())return;const ok=await act('orders',{hour:selectedHour,side:$('world-order-side').value,quantity_mwh:Number($('world-order-qty').value),price_yuan_per_mwh:Number($('world-order-price').value)});if(ok){sessionStorage.removeItem(draftKey());$('world-order-dialog').close();}});
  on('world-orders','click',e=>{const b=e.target.closest('[data-world-cancel]');if(b)act('cancel',{order_id:Number(b.dataset.worldCancel)});});
  on('world-risk-form','submit',e=>e.preventDefault());
  on('world-risk-hour','change',()=>{selectedHour=Number($('world-risk-hour').value);bindContext();riskPreview();});
  ['world-risk-qty','world-risk-price','world-risk-side','world-assumed-reference'].forEach(id=>on(id,'input',riskPreview));
  on('world-refresh','click',async()=>{try{await load();message('已刷新。');}catch(e){message(e.message,'error');}});
  function download(payload,type,name){const url=URL.createObjectURL(new Blob([payload],{type})),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  on('world-download','click',()=>{const rows=data.own?.ledger||[],keys=['meter_mwh','contract_mwh','price_yuan_per_mwh','reference_price_yuan_per_mwh','contract_cash_yuan','spot_cash_yuan','cash_yuan'];const csv='\uFEFF'+['区间,实际电量MWh,合同电量MWh,节点价元每MWh,东部参考价元每MWh,合同付款元,现货差额项元,净付款元',...rows.map(r=>[interval(r.step),...keys.map(k=>Number(r[k]).toFixed(9))].join(','))].join('\r\n');download(csv,'text/csv;charset=utf-8',`world-${data.room.id}-${data.own.actor}.csv`);});
  on('world-decision-download','click',()=>{if(data.own?.actor)download(JSON.stringify({room_id:data.room.id,actor:data.own.actor,scope:'本人已发布信息及结果；不证明阅读，不推断动机',review:data.review},null,2),'application/json;charset=utf-8',`world-review-${data.room.id}-${data.own.actor}.json`);});
  on('world-organizer-download','click',()=>download(JSON.stringify({room:data.room,organizer:data.organizer},null,2),'application/json;charset=utf-8',`world-organizer-${data.room.id}.json`));
  on('world-logout','click',async()=>{try{await api('/api/manage/logout',{});}finally{sessionStorage.removeItem('arena-management-token');sessionStorage.removeItem('arena-training-session');localStorage.removeItem('elec-trade-arena-room-v1');Object.keys(sessionStorage).filter(k=>k.startsWith('arena-world-draft:')).forEach(k=>sessionStorage.removeItem(k));location.href='/login';}});
  if($('world-date'))$('world-date').value=new Date(Date.now()+2*86400000).toISOString().slice(0,10);
  bindContext();load().then(()=>{if(view==='enterprise'&&data.own?.actor){const saved=draft();if(saved){$('world-risk-qty').value=saved.quantity;$('world-risk-price').value=saved.price;$('world-risk-side').value=saved.side;riskPreview();}}}).catch(e=>message(e.message,'error'));
  const timer=setInterval(()=>{if(!busy&&!reading&&!document.hidden&&!data?.room?.completed)load().catch(e=>message(e.message,'error'));},3000);
  window.addEventListener('pagehide',()=>clearInterval(timer));
})();
