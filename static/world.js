(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const token = sessionStorage.getItem('arena-management-token');
  if (!token) { location.replace('/login'); return; }
  const safe = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt = (value, digits = 3) => value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value)) ? Number(value).toLocaleString('zh-CN', {minimumFractionDigits:digits, maximumFractionDigits:digits}) : '—';
  const period = hour => `${String(hour).padStart(2,'0')}:00–${String(hour+1).padStart(2,'0')}:00`;
  const secondsText=value=>{if(value==null||!Number.isFinite(Number(value)))return '—';const n=Math.max(0,Math.ceil(Number(value)));return `${Math.floor(n/60)}分${String(n%60).padStart(2,'0')}秒`;};
  const phaseText=value=>({trading:'交易阶段',delivery:'物理交割',review:'复核与日结算',waiting:'待开赛'})[value]||value||'待开赛';
  const interval = step => `${String(Math.floor(step/4)).padStart(2,'0')}:${String(step%4*15).padStart(2,'0')}`;
  const names = {normal:'正常供需', cloudy:'午间阴云', outage:'午间火电故障', congested:'线路收紧', tight:'供电紧张：故障与线路收紧', light_load:'低负荷：480单位生产任务'};
  const nodes = {west:'西部', central:'中部', east:'东部'};
  const orderStatus = {open:'未成交/部分成交',filled:'全部成交',cancelled:'已撤销',expired:'已到期'};
  let data, busy = false, reading = false, selectedHour = 0, timer;
  let roomId = new URLSearchParams(location.search).get('room');
  const message = (text, kind = '') => { $('world-message').textContent = text; $('world-message').className = kind; };
  async function api(path, body) {
    const response = await fetch(path, {method:body === undefined ? 'GET' : 'POST', headers:{'Content-Type':'application/json',Authorization:`Bearer ${token}`}, ...(body === undefined ? {} : {body:JSON.stringify(body)})});
    const payload = await response.json();
    if (!response.ok) { const error = new Error(payload.error || `请求失败（${response.status}），请刷新核对。`); error.status = response.status; throw error; }
    return payload;
  }
  function actorPreview() {
    const id = data?.own?.actor || $('world-actor').value;
    const actor = data?.actors?.find(a => a.id === id);
    $('world-actor-description').innerHTML = actor ? `<p class="world-actor-note"><strong>${safe(actor.name)}</strong> · ${safe(nodes[actor.node] || actor.node)} · ${actor.side === 'buy' ? '仅买入' : actor.side === 'sell' ? '仅卖出' : '可买卖'}<br>${safe(actor.description || '')}</p>` : '';
  }
  function setBusy(value) {
    busy = value;
    document.body.dataset.worldBusy = String(value);
    document.querySelectorAll('button').forEach(b => { b.disabled = value; });
    if (!value && data) render();
  }
  async function load() {
    if (reading) return;
    reading = true;
    try {
      data = await api(roomId ? `/api/world/rooms/${encodeURIComponent(roomId)}` : '/api/world');
      if (data.room) roomId = data.room.id;
      render();
    } catch (error) {
      if (error.status === 403 && !data?.room) { $('world-empty').textContent = '本账号未在开赛前选择该房间主体，无法进入。请返回管理联系组织者，下一房间在开赛前选择。'; $('world-content').hidden = true; }
      throw error;
    } finally { reading = false; }
  }
  async function act(action, body = {}) {
    if (busy) return false;
    setBusy(true); message('正在处理，请等待状态更新…', 'busy');
    try {
      const path = action === 'create' ? '/api/world/rooms' : `/api/world/rooms/${encodeURIComponent(roomId)}/${action}`;
      const evidence = ['orders','cancel','plan'].includes(action) && data.observation_version ? {observation_version:data.observation_version} : {};
      const payload = await api(path, action === 'create' ? body : {...body,...evidence,revision:data.room.revision});
      if (payload.room) { data = payload; roomId = payload.room.id; }
      await load();
      message(action === 'orders' ? '委托已提交，请查看成交与剩余量。' : action === 'cancel' ? '委托已撤销。' : action === 'retry' ? '同题练习已创建，原参与者的初始状态已恢复。' : action === 'advance' ? '交割与结算已更新。' : action === 'clock-pause' ? '仿真时钟已暂停。' : action === 'clock-resume' ? '仿真时钟已恢复。' : action === 'clock-step' ? '已推进一步；到达阶段边界时会自动暂停。' : action === 'clock-end-trading' ? '交易阶段已结束，时钟已暂停。' : '状态已更新。');
      return true;
    } catch (error) {
      const messages = {'stale revision':'房间状态已变化，本次未执行。已刷新，请核对后自行决定。','not a participant in this room':'本账号未在开赛前选择主体，不能进入该房间。','quantity exceeds remaining actor forecast bound':'申报量超过本人剩余预测上限，本次未执行。','trading is closed':'合约窗口已关闭，本次未执行。','contract window is closed':'合约窗口已关闭，本次未执行。','pause the clock before manual advance':'请先暂停时钟，再手动推进。','clock is not in an active phase':'当前阶段不能控制时钟。','clock is not in trading preparation':'当前已不在交易准备阶段。','clock already started':'时钟已经启动。','clock is already running':'时钟正在运行。','manual clock uses single steps':'手动模式请使用“推进一步”。','clock stopped after a processing error; inspect the saved room':'时钟因处理错误停止，请检查房间记录。','room clock is not in an active phase':'当前阶段不能推进时钟。','actor unavailable':'该主体不可用或已被选择，请刷新后另选。','finish the current world room first':'请先完成当前单日房间。'}; message(messages[error.message] || error.message, 'error');
      // Only check the state. Never retry an order or physical advance.
      try { await load(); } catch (_) { /* preserve the original actionable error */ }
      return false;
    } finally { setBusy(false); }
  }
  function render() {
    if (!data) return;
    $('world-who').textContent = data.account?.name || '训练成员';
    const teacher = ['admin','super_admin'].includes(data.account?.role);
    $('world-teacher').hidden = !teacher;
    const room = data.room, own = data.own?.actor ? data.own : null;
    $('world-empty').hidden = !!room;
    $('world-content').hidden = !room;
    $('world-create-form').hidden = !!room && !room.completed;
    $('world-clock').hidden = !teacher || !room;
    if (!room) { if (teacher) $('world-teacher').open = true; if (data.unavailable_rooms?.length) message('部分房间无法恢复，原记录已保留：'+data.unavailable_rooms.join('、'),'error'); return; }
    const phase = room.completed ? '已结束' : room.closed ? '物理交割中' : room.started ? '合约交易中' : '等待开赛';
    if (teacher && room.completed) $('world-teacher').open = true;
    const clock=room.clock;
    const clockLine=clock?`<br><strong>${phaseText(clock.phase)} · ${clock.mode==='manual'?'手动单步，无自动计时':`${clock.running?'仿真运行中':'已暂停'} · ${clock.phase==='trading'?'阶段剩余':'下一步剩余'} ${secondsText(clock.phase==='trading'?clock.phase_remaining_seconds:clock.remaining_seconds)}`}</strong>　交易步 ${clock.trade_step??0}/20　仿真时间 ${safe(clock.simulated_trading_time||'—')}${clock.error?`　错误：${safe(clock.error)}`:''}${clock.mode==='timed'?`<br>本场时钟设置：每交易阶段 ${fmt(clock.trading_seconds,0)} 秒；每交割步 ${fmt(clock.delivery_seconds_per_step,0)} 秒。`:''}`:'';
    $('world-status').innerHTML = `<strong>${safe(phase)}</strong>　房间 ${safe(room.id)}　交割日 ${safe(room.delivery_day)}　进度 ${room.steps}/96　${safe(names[room.scenario] || room.scenario)}${room.practice ? '<br><strong>同题练习 · 已见过本题，不作为公平比赛成绩</strong>' : ''}${clockLine}<br>${own ? `我的主体：${safe(own.name)}。` : '先选择一个可用主体；组织者也可选择工厂独立体验。'} ${room.scripted_opponent ? '火电对手为明确脚本；报价已公开。' : '脚本对手关闭，由参与者自行报价。'}`;
    const timed=clock?.mode==='timed', running=!!clock?.running, trading=clock?.phase==='trading', delivery=clock?.phase==='delivery';
    $('world-start').hidden = room.started;
    $('world-start').disabled = busy || room.started || !data.actors?.some(a => a.claimed);
    $('world-tick').disabled = busy || !room.started || room.completed || !!clock&&!delivery || timed&&running;
    $('world-finish').disabled = busy || !room.started || room.completed || !!clock&&!delivery || timed&&running;
    $('world-pause').hidden=!clock||!timed||!running||room.completed;
    $('world-resume').hidden=!clock||!timed||running||!room.started||room.completed;
    $('world-resume').className='primary';
    $('world-resume').textContent=delivery?(room.steps===0?'开始物理交割':'继续物理交割'):'继续交易阶段';
    $('world-clock-help').textContent=!room.started?'成员选好主体后开赛；定时模式从开赛开始计时。':trading?'交易期间可暂停时钟，暂停冻结全场进度但仍允许申报；恢复后继续原剩余时间。交易结束自动暂停。':delivery?`交易已结束，时钟${running?'正在运行':'已暂停'}。${room.steps===0?'核对交易后开始物理交割；未成交报价将在首个交割点到期。':'可暂停核对已交割点，再继续原剩余时间。'} 生产与电池计划只调整下一时点。`:'当天交割已完成，可核对结算或创建下一房间。';
    $('world-step').hidden=!clock||room.completed||delivery;
    $('world-step').disabled=busy||!room.started||timed&&running;
    $('world-end-trading').hidden=!clock||!trading||room.completed;
    $('world-end-trading').disabled=busy||timed&&running;
    $('world-tick').hidden=!!clock&&!delivery;
    $('world-finish').hidden=!!clock&&!delivery;
    $('world-tick').textContent = room.closed ? '交割15分钟' : '锁定合同并交割15分钟';
    $('world-finish').textContent = room.closed ? '完成当天交割' : '锁定合同并完成当天交割';
    $('world-claim-form').hidden = !!own || room.started;
    const selected = $('world-actor').value;
    $('world-actor').innerHTML = '<option value="">请选择主体</option>' + (data.actors || []).map(a => `<option value="${safe(a.id)}" ${!a.claimable || a.claimed ? 'disabled' : ''}>${safe(a.name)} · ${a.side === 'buy' ? '买方' : a.side === 'sell' ? '卖方' : '双向'}${a.scripted ? ' · 脚本对手' : a.claimed ? ' · 已认领' : ''}</option>`).join('');
    if ([...$('world-actor').options].some(o => o.value === selected && !o.disabled)) $('world-actor').value = selected;
    $('world-own-help').textContent = own ? `已选择 ${own.name}，本房间不能更换主体。` : room.started ? '已开赛，未选主体的账号只可看公开信息。下一房间请在开赛前选择。' : '独立单日模式允许所有已启用成员自选，不继承标准房间分配。选择后不能更换，开赛后不能再选择。';
    actorPreview();
    const publicWorld = data.public_world || {}, weather = publicWorld.weather || {};
    $('world-weather').textContent = `已知天气：云量 ${fmt(Number(weather.cloud)*100,1)}% · 风力系数 ${fmt(weather.wind_factor)}；风光预报发行点 ${data.forecast?.issued_step ?? '—'}。实际节点价：${publicWorld.last_prices ? Object.entries(publicWorld.last_prices).map(([node, price]) => `${nodes[node] || node} ${fmt(price,2)}`).join(' / ')+' 元/MWh' : '尚未产生'}`;
    $('world-notices').textContent = (publicWorld.public_notices || []).length ? '已发布事件：' + publicWorld.public_notices.map(n => `${n.kind === 'thermal_outage' ? '火电故障' : n.kind === 'teacher_thermal_outage' ? '教师火电故障' : n.kind}（第${n.published_step}点发布）`).join('；') : '当前没有已发布的故障公告。';
    const planning = own && room.started && ['factory','battery'].includes(own.actor) && !room.completed;
    $('world-plan-form').hidden = !planning;
    if (planning) {
      const factory = own.actor === 'factory';
      $('world-plan-label').textContent = factory ? '下一时点生产功率（MW，0–84）' : '电池计划（MW；正数充电，负数放电，−10–10）';
      $('world-plan-value').min = factory ? 0 : -10; $('world-plan-value').max = factory ? 84 : 10;
      if (document.activeElement !== $('world-plan-value')) $('world-plan-value').value = own.plan?.[factory ? 'factory_mw' : 'battery_mw'] ?? (factory ? own.hourly?.[0]?.forecast_mwh : 0);
    }
    $('world-production').textContent = own?.production ? `工厂已产出 ${fmt(own.production.produced)} 教学单位，剩余任务 ${fmt(own.production.remaining)}。1 MWh实际用电对应1单位；欠供会减少产出，结束时未交任务按800元/单位计罚损。` : '';
    $('world-contract-help').textContent = !own ? '请选择主体后查看本人预测、合约和可申报量。' : room.closed&&room.steps===0 ? '合约窗口已关闭；待首个交割步后未成交报价到期。当前尚无物理交割记录。' : room.closed ? '合约已锁定，未成交报价已到期。现在查看实际交割与费用。' : !room.started ? '等待组织者开赛。默认无初始合同，开赛后按自己的风险目标申报。' : '合约交易窗口开放。价格80–284元/MWh；累计成交与在途委托共占用基准预测1.5倍上限。窄屏可左右滑动，弹窗可查看本小时量价。卖方合同量为负，买方为正。';
    const resources = own?.resources;
    $('world-resources').textContent = own?.actor === 'battery' ? `本人电池储能 ${fmt(resources?.stored_mwh)} / ${fmt(resources?.capacity_mwh)} MWh，充放电效率 ${fmt(Number(resources?.efficiency)*100,0)}%。实际功率受储能边界限制。` : own?.actor === 'hydro' ? `本人水库库存 ${fmt(resources?.reservoir_m3,0)} / ${fmt(resources?.capacity_m3,0)} m³。` : '';
    const book = data.book || [];
    $('world-hours').innerHTML = Array.from({length:24}, (_, hour) => {
      const info = own?.hourly?.find(h => h.hour === hour) || {};
      const forecastPoints = (data.forecast?.points || []).filter(p => p.step >= hour*4 && p.step < (hour+1)*4);
      const supplyForecast = forecastPoints.reduce((sum,p) => sum+Number(p.solar_mw)+Number(p.wind_mw),0)/4;
      const asks = book.filter(o => o.hour === hour && o.side === 'sell' && o.status === 'open').sort((a,b) => a.price_yuan_per_mwh-b.price_yuan_per_mwh);
      const bids = book.filter(o => o.hour === hour && o.side === 'buy' && o.status === 'open').sort((a,b) => b.price_yuan_per_mwh-a.price_yuan_per_mwh);
      const quote = o => o ? `${fmt(o.price_yuan_per_mwh,2)} / ${fmt(o.remaining_mwh)}<br><small>${safe(o.actor_name || o.actor)} · ${o.source === 'script' || o.source === 'scripted' ? '脚本' : '参与者'}</small>` : '—';
      return `<tr><td>${period(hour)}</td><td>${own ? fmt(info.forecast_mwh) : '—'}</td><td>${fmt(supplyForecast)}</td><td>${own ? fmt(info.planned_meter_mwh) : '—'}</td><td>${own ? fmt(info.contract_mwh) : '—'}</td><td>${own ? fmt(info.uncovered_mwh) : '—'}</td><td>${own ? fmt(info.available_mwh) : '—'}</td><td class="world-sell">${quote(asks[0])}</td><td class="world-buy">${quote(bids[0])}</td><td><button type="button" data-world-trade="${hour}" class="outline" ${busy || !own || !room.started || room.closed || Number(info.available_mwh) < .001 ? 'disabled' : ''}>申报</button></td></tr>`;
    }).join('');
    $('world-usage').textContent = own ? `已用 ${own.actions_used} 次；剩余 ${own.actions_remaining} 次。挂单、撤销沿用撮合器额度；拒绝不扣次数。` : '未选择主体，无本人委托。';
    $('world-orders').innerHTML = own?.orders?.length ? own.orders.map(o => `<tr><td>${safe(o.id)}</td><td>${period(o.hour)}</td><td>${o.side === 'buy' ? '买入' : '卖出'}</td><td>${fmt(o.price_yuan_per_mwh)}</td><td>${fmt(o.quantity_mwh)}</td><td>${fmt(o.remaining_mwh)}</td><td>${safe(orderStatus[o.status] || o.status)}</td><td>${o.status === 'open' && !room.closed ? `<button class="outline" type="button" data-world-cancel="${safe(o.id)}" ${busy ? 'disabled' : ''}>撤销</button>` : '—'}</td></tr>`).join('') : '<tr><td colspan="8">尚无本人委托。</td></tr>';
    $('world-trades').textContent = own?.trades?.length ? '本人成交：' + own.trades.map(t => `${period(t.hour)} ${fmt(t.quantity_mwh)} MWh × ${fmt(t.price_yuan_per_mwh)} 元/MWh = ${fmt(Number(t.quantity_mwh)*Number(t.price_yuan_per_mwh),2)} 元`).join('；') : '尚无本人成交。';
    const history = data.history || [];
    $('world-history-help').textContent = `已经交割 ${room.steps}/96 点；下表显示最近 ${Math.min(history.length,8)} 个已实现区间，不显示未来实际结果。`;
    $('world-history').innerHTML = history.length ? history.slice(-8).map(h => `<tr><td>${interval(h.step)}</td><td>${fmt(h.generation_mw?.thermal)}</td><td>${fmt(h.generation_mw?.hydro)}</td><td>${fmt(Number(h.generation_mw?.solar || 0)+Number(h.generation_mw?.wind || 0))}</td><td>${fmt(h.generation_mw?.external)}</td><td>${fmt(h.prices_yuan_per_mwh?.east,2)}</td><td>${fmt(Object.values(h.unserved_mw || {}).reduce((a,b) => a+Number(b),0)*.25)}</td></tr>`).join('') : '<tr><td colspan="7">还未开始物理交割；预报与报价不是已实现结果。</td></tr>';
    const totals = own?.totals;
    $('world-total').textContent = totals ? `已结算净付款 ${fmt(totals.cash_yuan,2)} 元；合同付款 ${fmt(totals.contract_cash_yuan,2)} 元，现货差额项 ${fmt(totals.spot_cash_yuan,2)} 元；实际电量 ${fmt(totals.meter_mwh,6)} MWh。` : '选择自己的主体后查看个人结算。';
    $('world-cash-explanation').textContent = totals && ledgerReady(own) ? `同一已实现计量和节点价格：物理计价 ${fmt(totals.physical_cash_yuan,2)} 元 + 合同现金差额 ${fmt(totals.contract_effect_yuan,2)} 元 = 净付款 ${fmt(totals.cash_yuan,2)} 元。合同差额为${Number(totals.contract_effect_yuan) < 0 ? '负：付款减少／收款增加' : Number(totals.contract_effect_yuan) > 0 ? '正：付款增加／收款减少' : '零'}。此拆分只解释已交割点，不是未来收益预测；合同不能补足缺电或免除欠交罚损。` : '尚无已实现付款可拆分。';
    const ledger = own?.ledger || [];
    $('world-download').disabled = busy || !ledger.length;
    $('world-ledger').innerHTML = ledger.length ? ledger.map(row => `<tr><td>${interval(row.step)}</td><td>${fmt(row.meter_mwh,6)}</td><td>${fmt(row.contract_mwh,6)}</td><td>${fmt(row.price_yuan_per_mwh,6)}</td><td>${fmt(row.reference_price_yuan_per_mwh,6)}</td><td>${fmt(row.contract_cash_yuan,6)}</td><td>${fmt(row.spot_cash_yuan,6)}</td><td>${fmt(row.cash_yuan,6)}</td></tr>`).join('') : '<tr><td colspan="8">尚无已交割的个人账单。</td></tr>';
    $('world-result').hidden = !room.completed;
    if (room.completed) {
      const result = data.result || {}, outcome = result.own || {}, comparison = result.counterfactual;
      let text = `<p>96点交割完成。公共清算余额 ${fmt(result.public_balance_yuan,6)} 元（应接近0）。${own ? `本人累计净付款 ${fmt(outcome.cash_yuan ?? totals?.cash_yuan,2)} 元。` : '选择主体的成员可查看本人结果。'}</p>`;
      if (own?.actor === 'factory') text += `<p>完成任务 ${fmt(outcome.produced ?? own.production?.produced)} 单位；未交 ${fmt(outcome.remaining ?? own.production?.remaining)} 单位；欠交罚损 ${fmt(outcome.undelivered_penalty_yuan,2)} 元；本任务贡献结果 ${fmt(outcome.contribution_yuan,2)} 元。贡献 = 产出×650 − 电费 − 欠交×800，不能作不同主体的统一排名。</p>`;
      if (comparison?.available === false) text += '<p>正常情景对照暂未生成；本人实际交割结果已保存，当前不作差额结论。</p>';
      if (comparison?.available === true) text += `<p>相同任务、计划与合同的正常情景净付款 ${fmt(comparison.normal_cash_yuan,2)} 元；本情景 ${fmt(comparison.actual_cash_yuan,2)} 元；本情景−正常 ${fmt(comparison.difference_cash_yuan,2)} 元。负差表示付款减少或收款增加，不等于物理任务完成得更好。${own?.actor === 'factory' ? `正常产出 ${fmt(comparison.normal_produced)}，本情景产出 ${fmt(comparison.actual_produced)}；正常贡献结果 ${fmt(comparison.normal_contribution_yuan,2)} 元，本情景 ${fmt(comparison.actual_contribution_yuan,2)} 元（均已计欠交罚损）。` : ''}</p>`;
      $('world-result-text').innerHTML = text;
    }
    renderReview(teacher, own);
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
    const retry = review.retry || {};
    $('world-retry').hidden = !teacher || retry.state !== 'available';
    $('world-retry').disabled = busy || retry.state !== 'available';
    $('world-retry-link').hidden = !retry.room_id;
    if (retry.room_id) $('world-retry-link').href = `/world?room=${encodeURIComponent(retry.room_id)}`;
    $('world-practice-help').textContent = retry.state === 'created' ? '本题重练已创建，仅原参与者可进入。练习清空订单和持仓、恢复初始状态，保留相同外部天气与故障。' : retry.state === 'available' ? '已完成本局，可由组织者创建同题练习。原参与者保留主体，清空订单与持仓，恢复相同初始条件、天气和故障，再自行换策略。成员可刷新查看重练入口。练习不作为公平比赛成绩。' : '同题重练首版仅支持完整单日买卖方。需要原局完成，由组织者创建；不用于多人公平比赛排名。';
    const comparison = review.comparison;
    $('world-practice-comparison').hidden = !complete || !own || !comparison;
    if (comparison) {
      const previous = comparison.previous || {}, current = comparison.current || {};
      const metrics = [['净付款（元）','cash_yuan',2],['合同现金差额（元）','contract_effect_yuan',2],['实际计量（MWh）','meter_mwh',6],['已实现现货结算电量（MWh）','realized_spot_mwh',6],...(own?.actor === 'factory' ? [['完成任务（单位）','produced',3],['未交任务（单位）','remaining',3],['欠交罚损（元）','undelivered_penalty_yuan',2],['任务贡献（元）','contribution_yuan',2]] : [])];
      $('world-practice-comparison').innerHTML = `<h3>本人与上一局的同题比较</h3><p>上局 ${safe(comparison.parent_room_id || data.room.parent_room_id)}；本局净付款−上局 ${fmt(comparison.difference_cash_yuan,2)} 元。保留相同初始条件和外部天气故障，策略可以改变实际调度、价格、产出与成本；这是已知题目的练习，不是公平比赛成绩或最优策略证明。付款较低不等于任务完成更好，发电收款不等于经营利润。</p><div class="table-scroll"><table class="world-table"><thead><tr><th>本人指标</th><th>上一局</th><th>本次练习</th></tr></thead><tbody>${metrics.map(([label,key,digits]) => `<tr><td>${safe(label)}</td><td>${fmt(previous[key],digits)}</td><td>${fmt(current[key],digits)}</td></tr>`).join('')}</tbody></table></div>`;
    }
  }
  function ledgerReady(own) { return !!own?.ledger?.length; }
  function riskPreview() {
    const q = Number($('world-order-qty').value), p = Number($('world-order-price').value), raw = $('world-assumed-reference').value;
    if (!raw || !Number.isFinite(q) || q <= 0 || !Number.isFinite(p)) { $('world-risk-preview').textContent = '可自行输入假设东部参考价，试算本单现金差额；不是系统预测，也不会提交该假设。'; return; }
    const reference = Number(raw);
    if (!Number.isFinite(reference) || reference < 0 || reference > 10000) { $('world-risk-preview').textContent = '假设参考价须在0–10000元/MWh内。'; return; }
    const signed = $('world-order-side').value === 'buy' ? q : -q;
    const effect = signed * (p-reference);
    const info = data.own.hourly.find(h => h.hour === selectedHour);
    const residual = Number(info.planned_meter_mwh) - Number(info.contract_mwh) - signed;
    $('world-risk-preview').textContent = `若本单全量以申报价成交、参考价为 ${fmt(reference,2)}：本小时合同现金差额 ${fmt(effect,2)} 元（${effect < 0 ? '付款减少／收款增加' : effect > 0 ? '付款增加／收款减少' : '无差额'}）；成交后计划未覆盖量 ${fmt(residual)} MWh。这是自行假设的试算；实际可能部分成交、中点价成交或未成交，物理计量另行结算。`;
  }
  $('world-clock-mode').onchange=()=>{const manual=$('world-clock-mode').value==='manual';$('world-clock-trading-field').hidden=manual;$('world-clock-delivery-field').hidden=manual;$('world-clock-trading-seconds').disabled=manual;$('world-clock-delivery-seconds').disabled=manual;};$('world-clock-mode').onchange();
  $('world-create-form').onsubmit = e => { e.preventDefault(); if (!$('world-create-form').reportValidity()) return; roomId = null; const clock={mode:$('world-clock-mode').value,...($('world-clock-mode').value==='timed'?{trading_seconds:Number($('world-clock-trading-seconds').value),delivery_seconds_per_step:Number($('world-clock-delivery-seconds').value)}:{})};act('create',{delivery_day:$('world-date').value,seed:Number($('world-seed').value),scenario:$('world-scenario').value,scripted_opponent:$('world-scripted').checked,clock}); };
  $('world-actor').onchange = actorPreview;
  $('world-claim-form').onsubmit = e => { e.preventDefault(); act('claim',{actor:$('world-actor').value}); };
  $('world-start').onclick = () => act('start');
  $('world-pause').onclick = () => act('clock-pause');
  $('world-resume').onclick = () => act('clock-resume');
  $('world-step').onclick = () => act('clock-step');
  $('world-end-trading').onclick = () => act('clock-end-trading');
  $('world-tick').onclick = () => act('advance',{steps:1});
  $('world-finish').onclick = () => act('advance',{steps:96});
  $('world-retry').onclick = () => act('retry');
  $('world-plan-form').onsubmit = e => { e.preventDefault(); if (!$('world-plan-form').reportValidity()) return; act('plan',{[data.own.actor === 'factory' ? 'factory_mw' : 'battery_mw']:Number($('world-plan-value').value)}); };
  $('world-hours').onclick = e => {
    const button = e.target.closest('[data-world-trade]'); if (!button || busy) return;
    selectedHour = Number(button.dataset.worldTrade);
    const own = data.own, info = own.hourly.find(h => h.hour === selectedHour), available = Math.floor(Number(info.available_mwh)*1000)/1000;
    $('world-order-title').textContent = `${data.room.delivery_day} ${period(selectedHour)} 申报`;
    $('world-order-context').textContent = `基准预测 ${fmt(info.forecast_mwh)} MWh，当前设定点持续执行的计划／供给假设 ${fmt(info.planned_meter_mwh)} MWh（非未来实际电量），已成交净合同 ${fmt(info.contract_mwh)} MWh，计划未覆盖量 ${fmt(info.uncovered_mwh)} MWh；在途未成交 ${fmt(info.open_quantity_mwh)} MWh，还可申报 ${fmt(available)} MWh。正量为用电／买入，负量为供电／卖出。申报上限不等于需求或保供。`;
    $('world-order-side').innerHTML = (own.side === 'both' ? ['buy','sell'] : [own.side]).map(side => `<option value="${side}">${side === 'buy' ? '买入' : '卖出'}</option>`).join('');
    $('world-order-qty').max = Math.min(100,available); $('world-order-qty').value = ''; $('world-order-price').value = '284';
    riskPreview();
    $('world-order-dialog').showModal(); $('world-order-qty').focus();
  };
  ['world-order-qty','world-order-price','world-order-side','world-assumed-reference'].forEach(id => $(id).addEventListener('input',riskPreview));
  $('world-order-close').onclick = () => $('world-order-dialog').close();
  $('world-order-form').onsubmit = async e => {
    e.preventDefault(); if (busy || !$('world-order-form').reportValidity()) return;
    const ok = await act('orders',{hour:selectedHour,side:$('world-order-side').value,quantity_mwh:Number($('world-order-qty').value),price_yuan_per_mwh:Number($('world-order-price').value)});
    if (ok) $('world-order-dialog').close();
  };
  $('world-orders').onclick = e => { const b = e.target.closest('[data-world-cancel]'); if (b) act('cancel',{order_id:Number(b.dataset.worldCancel)}); };
  $('world-refresh').onclick = async () => { try { await load(); message('已刷新。'); } catch (e) { message(e.message,'error'); } };
  $('world-logout').onclick = async () => { try { await api('/api/manage/logout',{}); } finally { sessionStorage.removeItem('arena-management-token'); location.href = '/login'; } };
  $('world-download').onclick = () => {
    const rows = data.own?.ledger || [], keys = ['step','meter_mwh','contract_mwh','price_yuan_per_mwh','reference_price_yuan_per_mwh','contract_cash_yuan','spot_cash_yuan','cash_yuan'];
    const csv = '\uFEFF' + ['区间,实际电量MWh,合同电量MWh,节点价元每MWh,东部参考价元每MWh,合同付款元,现货差额项元,净付款元', ...rows.map(r => [interval(r.step),...keys.slice(1).map(k => Number(r[k]).toFixed(9))].join(','))].join('\r\n');
    const url = URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'})), a = document.createElement('a'); a.href = url; a.download = `world-${data.room.id}-${data.own.actor}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(url),1000);
  };
  $('world-decision-download').onclick = () => {
    if (!data.own?.actor) return;
    const payload = {room_id:data.room.id,actor:data.own.actor,scope:'本人已发布信息及结果；不证明阅读，不推断动机',review:data.review};
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json;charset=utf-8'})), a=document.createElement('a');
    a.href=url; a.download=`world-review-${data.room.id}-${data.own.actor}.json`; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
  $('world-date').value = new Date(Date.now()+2*86400000).toISOString().slice(0,10);
  load().catch(e => message(e.message,'error'));
  timer = setInterval(() => { if (!busy && !reading && !document.hidden && !data?.room?.completed) load().catch(e => message(e.message,'error')); },3000);
  window.addEventListener('pagehide',() => clearInterval(timer));
})();
