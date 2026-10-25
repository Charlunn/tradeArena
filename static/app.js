const $ = (id) => document.getElementById(id);
const fmt = (value, digits = 2) => Number(value || 0).toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
const safe = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const state = { meta: null, match: null, matchId: null, selectedDay: null, statementDay: null, selectedHour: 12, side: 'buy', busy: false };
let toastTimer;

function toast(message, error = false) {
  const node = $('toast');
  node.textContent = message;
  node.classList.toggle('error', error);
  node.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.remove('show'), 3600);
}

async function api(path, options = {}) {
  const response = await fetch(path, { ...options, headers: { 'Content-Type': 'application/json', ...(options.headers || {}) } });
  const payload = await response.json();
  if (!response.ok) throw new Error(humanError(payload.error || `请求失败 (${response.status})`));
  return payload;
}

function humanError(message) {
  const known = {
    'opposite direction already chosen for delivery day and period': '这个交割日的该时段已选定相反交易方向，不能再切换。',
    'monthly action limit reached': '本月挂撤单次数已用完。',
    'delivery day is too early': '交割日早于本场规则允许的最早日期。',
    'delivery must remain in current month': '交割日必须在当前交易月内。',
    'price outside fusion limits': '报价超出融合交易允许范围。',
    'order quantity exceeds limit': '电量超过本场单笔上限。',
    'hourly gross quantity exceeds limit': '该交割时段的累计申报与成交电量已达到本场上限。',
    'buy quantity exceeds forecast load ceiling': '买入后该时段合同持仓超过预测负荷上限。',
    'sell quantity exceeds owned contracts': '卖出电量超过该时段已有合同，不能卖空。',
    'market is closed today': '今日休市，不能挂单或撤单。',
    'order is not cancellable by this agent': '该委托已成交、到期，或不属于你的席位，无法撤销。',
    'real-time factory control requires IoT mode': '该企业没有实时联网控制，不能立即压减设备。',
    'curtailment exceeds process capability': '压减比例超过该工艺的可调范围。',
    'no adjustable machine is running in that interval': '所选时间内没有正在运行的可调设备。',
    'production plan must target D+2 through month end': '排产只能调整 D+2 至月底的交割日。',
    'no production backlog is available for catch-up': '目前没有已经发生的欠产可补。',
    'recovery exceeds available production capacity': '补产超过该工艺可用的加班能力。',
    'price response requires an IoT factory': '只有物联网企业可以启用按价自动压减。',
    'invalid factory price response': '触发价或压减比例超出本场规则与工艺范围。',
  };
  return known[message] || message;
}

async function action(path, body = {}) {
  if (state.busy) return;
  state.busy = true;
  syncButtons();
  try {
    const payload = await api(`/api/matches/${state.matchId}/${path}`, { method: 'POST', body: JSON.stringify(body) });
    state.match = payload;
    render();
    return payload;
  } catch (error) {
    toast(error.message, true);
  } finally {
    state.busy = false;
    syncButtons();
  }
}

function syncButtons() {
  const m = state.match;
  const locked = lockedSide();
  $('advance-button').disabled = state.busy || !m || m.finished;
  $('ai-round-button').disabled = state.busy || !m || m.finished || !m.is_trading_day || m.ai_rounds_remaining <= 0 || !m.earliest_delivery;
  $('tick-button').disabled = state.busy || !m || m.finished;
  $('submit-order-button').disabled = state.busy || !m || m.finished || !m.is_trading_day || !m.earliest_delivery || (m.rules.count_submit && m.actions_remaining <= 0) || (!!locked && locked !== state.side);
  $('production-plan-button').disabled = state.busy || !m || m.finished || !m.production_by_day?.[state.selectedDay];
  $('production-curtail-button').disabled = state.busy || !m || m.finished || !m.production || m.production_telemetry?.mode !== 'iot' || m.production.max_realtime_curtail_fraction <= 0;
  $('price-response-enable').disabled = state.busy || !m || m.finished || !m.production || m.production_telemetry?.mode !== 'iot' || m.production.max_realtime_curtail_fraction <= 0;
  $('price-response-disable').disabled = state.busy || !m || m.finished || !m.price_response;
  $('statement-confirm-button').disabled = state.busy || !m?.finished || m.statement?.status === 'queried' || m.statement?.status === 'confirmed';
  $('statement-query-button').disabled = state.busy || !m?.finished;
}

function lockedSide() {
  const m = state.match;
  if (!m || m.rules.direction_lock === 'none') return null;
  return m.human_orders.find((order) => order.submitted_day === m.trading_day && order.delivery_day === state.selectedDay && (m.rules.direction_lock === 'delivery_day' || order.period === state.selectedHour))?.side || null;
}

function initRules(rules) {
  $('rule-actions').value = rules.max_monthly_actions;
  $('rule-base-ratio').value = rules.initial_user_contract_ratio;
  $('rule-base-price').value = rules.initial_user_contract_price;
  $('rule-load-ceiling').value = rules.max_user_contract_to_forecast_ratio;
  $('rule-offset').value = rules.earliest_delivery_offset_days;
  $('rule-order-max').value = rules.max_order_quantity_mwh;
  $('rule-hour-max').value = rules.max_hourly_gross_mwh;
  $('rule-weekdays').value = String(rules.trading_weekdays_only);
  $('rule-fusion-min').value = rules.fusion_price_min;
  $('rule-fusion-max').value = rules.fusion_price_max;
  $('rule-spot-min').value = rules.spot_price_min;
  $('rule-spot-max').value = rules.spot_price_max;
  $('rule-direction').value = rules.direction_lock;
  $('rule-execution').value = rules.execution_price;
  $('rule-matching').value = rules.matching_priority;
  $('rule-lifetime').value = rules.order_lifetime;
}

function ruleOverrides() {
  const base = state.meta.default_rules;
  const fields = {
    max_monthly_actions: Number($('rule-actions').value),
    initial_user_contract_ratio: Number($('rule-base-ratio').value),
    initial_user_contract_price: Number($('rule-base-price').value),
    max_user_contract_to_forecast_ratio: Number($('rule-load-ceiling').value),
    earliest_delivery_offset_days: Number($('rule-offset').value),
    max_order_quantity_mwh: Number($('rule-order-max').value),
    max_hourly_gross_mwh: Number($('rule-hour-max').value),
    trading_weekdays_only: $('rule-weekdays').value === 'true',
    fusion_price_min: Number($('rule-fusion-min').value),
    fusion_price_max: Number($('rule-fusion-max').value),
    spot_price_min: Number($('rule-spot-min').value),
    spot_price_max: Number($('rule-spot-max').value),
    direction_lock: $('rule-direction').value,
    execution_price: $('rule-execution').value,
    matching_priority: $('rule-matching').value,
    order_lifetime: $('rule-lifetime').value,
  };
  return Object.fromEntries(Object.entries(fields).filter(([key, value]) => value !== base[key]));
}

async function createMatch(event) {
  event.preventDefault();
  if (state.busy) return;
  state.busy = true;
  const button = $('create-form').querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    const payload = await api('/api/matches', { method: 'POST', body: JSON.stringify({
      start_day: $('start-day').value,
      seed: Number($('seed').value),
      human_role: $('human-role').value,
      production_profile: $('human-role').value === 'industrial_user' ? $('production-profile').value : null,
      telemetry_mode: $('telemetry-mode').value,
      rule_overrides: ruleOverrides(),
      scenario_controls: scenarioControls(),
    }) });
    state.matchId = payload.id;
    state.match = payload;
    state.selectedDay = payload.earliest_delivery;
    localStorage.setItem('elec-trade-arena-match', payload.id);
    showArena();
    render();
    window.setSimulationNav?.('fusion');
    toast('比赛已创建，AI 首轮挂单已进入盘口');
  } catch (error) {
    toast(error.message, true);
  } finally {
    state.busy = false;
    button.disabled = false;
    syncButtons();
  }
}

function showArena() {
  $('setup-screen').hidden = true;
  $('arena-screen').hidden = false;
  $('monthly-screen').hidden = true;
  $('new-match-button').hidden = false;
}

function showSetup() {
  state.match = null;
  state.matchId = null;
  state.selectedDay = null;
  localStorage.removeItem('elec-trade-arena-match');
  $('setup-screen').hidden = false;
  $('arena-screen').hidden = true;
  $('monthly-screen').hidden = true;
  $('new-match-button').hidden = true;
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function showMonthly() {
  $('setup-screen').hidden = true;
  $('arena-screen').hidden = true;
  $('monthly-screen').hidden = false;
  $('new-match-button').hidden = true;
  window.scrollTo({ top: 0, behavior: 'smooth' });
  if (!$('monthly-summary').children.length) runMonthly();
}

function leaveMonthly() {
  $('monthly-screen').hidden = true;
  if (state.match) { showArena(); window.setSimulationNav?.('fusion'); }
  else { $('setup-screen').hidden = false; window.setSimulationNav?.('home'); }
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function monthlyControls() {
  const values = {
    hydro_inflow: Number($('monthly-hydro').value),
    load_factor: Number($('monthly-load').value),
    wind_resource: Number($('monthly-wind').value),
    solar_resource: Number($('monthly-solar').value),
    import_capacity_factor: Number($('monthly-import').value),
    coal_cost_yuan_per_mwh: Number($('monthly-coal').value),
    thermal_capacity_payment_yuan_per_mwh: Number($('monthly-capacity').value),
    renewable_mechanism_ratio: Number($('monthly-mechanism-ratio').value),
    renewable_mechanism_price_yuan_per_mwh: Number($('monthly-mechanism-price').value),
    user_contract_ratio: Number($('monthly-contract').value),
    fusion_contract_ratio: Number($('monthly-fusion').value),
    user_load_error: Number($('monthly-load-error').value),
    meter_delta_gwh: Number($('monthly-meter').value),
  };
  const startupCount = Number($('monthly-startup-count').value);
  if (startupCount > 0) values.thermal_startup_events = [{
    capacity_mw: $('monthly-startup-capacity').value === '660及以上' ? '660及以上' : Number($('monthly-startup-capacity').value),
    state: $('monthly-startup-state').value,
    count: startupCount,
  }];
  return values;
}

function scenarioControls() {
  const controls = {
    hydro_inflow: Number($('scenario-hydro').value),
    wind_resource: Number($('scenario-wind').value),
    solar_resource: Number($('scenario-solar').value),
    load_factor: Number($('scenario-load').value),
    import_capacity_factor: Number($('scenario-import').value),
    coal_cost_yuan_per_mwh: Number($('scenario-coal').value),
    west_central_capacity_mw: Number($('scenario-west-line').value),
    east_central_capacity_mw: Number($('scenario-east-line').value),
  };
  if ($('scenario-onsite-pv').value !== '') controls.onsite_pv_capacity_mw = Number($('scenario-onsite-pv').value);
  if ($('scenario-waste-heat').value !== '') controls.waste_heat_capacity_mw = Number($('scenario-waste-heat').value);
  return controls;
}

function applyMonthPreset() {
  const month = Number(($('start-day').value || '').slice(5,7));
  const controls = state.meta?.monthly_presets?.[String(month)]?.controls;
  if (!controls) return;
  for (const [key, field] of Object.entries({
    hydro_inflow:'scenario-hydro', wind_resource:'scenario-wind',
    solar_resource:'scenario-solar', load_factor:'scenario-load',
    import_capacity_factor:'scenario-import', coal_cost_yuan_per_mwh:'scenario-coal',
  })) $(field).value = controls[key];
}

function useMonthlyScenario() {
  const controls = monthlyControls();
  $('scenario-hydro').value = controls.hydro_inflow;
  $('scenario-wind').value = controls.wind_resource;
  $('scenario-solar').value = controls.solar_resource;
  $('scenario-load').value = controls.load_factor;
  $('scenario-import').value = controls.import_capacity_factor;
  $('scenario-coal').value = controls.coal_cost_yuan_per_mwh;
  $('start-day').value = $('monthly-month').value + '-01';
  showSetup();
  toast('已填入供需情景；创建比赛后会按该情景运行');
}

async function runMonthly(event) {
  event?.preventDefault();
  const button = $('monthly-form').querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    const month = $('monthly-month').value;
    const [result, base] = await Promise.all([
      api('/api/monthly', { method: 'POST', body: JSON.stringify({ month, controls: monthlyControls() }) }),
      api('/api/monthly', { method: 'POST', body: JSON.stringify({ month }) }),
    ]);
    const balance = result.balance, user = result.user;
    const metric = (label, value, unit) => `<div class="metric-card"><span>${label}</span><strong>${fmt(value, 1)}</strong><small>${unit}</small></div>`;
    $('monthly-summary').innerHTML = [
      metric('省内负荷', balance.load_gwh, 'GWh'),
      metric('省间外购', balance.imports_gwh, 'GWh · 缺口补充'),
      metric('省间外送', balance.exports_gwh, 'GWh'),
      metric('模拟现货均价', balance.spot_price_yuan_per_mwh, '元/MWh'),
    ].join('');
    const baseByType = Object.fromEntries(base.generation.map((item) => [item.type, item]));
    const labels = { hydro: '水电', thermal: '火电', wind: '风电', solar: '光伏' };
    $('monthly-generation').innerHTML = result.generation.map((item) => {
      const delta = item.illustrative_margin_million_yuan - baseByType[item.type].illustrative_margin_million_yuan;
      return `<tr><td>${labels[item.type]}</td><td>${fmt(item.potential_gwh, 1)}</td><td>${fmt(item.delivered_gwh, 1)}</td><td>${fmt(item.curtailed_gwh, 1)}</td><td>${fmt(item.market_revenue_million_yuan, 1)}</td><td>${fmt(item.illustrative_margin_million_yuan, 1)}</td><td class="${delta >= 0 ? 'positive' : 'negative'}">${delta >= 0 ? '+' : ''}${fmt(delta, 1)}</td></tr>`;
    }).join('');
    $('monthly-user').innerHTML = `
      <p>预计用电 <strong>${fmt(user.forecast_load_gwh, 1)} GWh</strong>；月度及以上合同 ${fmt(user.monthly_plus_contract_gwh, 1)} GWh（${fmt(user.coverage_of_forecast * 100, 0)}%）；融合补购 ${fmt(user.fusion_contract_gwh, 1)} GWh；实际用电 ${fmt(user.actual_load_gwh, 1)} GWh。</p>
      <p>${user.below_80_percent_planning_target ? '<strong class="negative">月度及以上合同低于 80% 规划要求。</strong>' : '月度及以上合同达到 80% 规划要求。'} 合同买多风险电量 <strong>${fmt(user.over_contract_exposure_gwh, 1)} GWh</strong>，买少风险电量 <strong>${fmt(user.under_contract_exposure_gwh, 1)} GWh</strong>。本月采用 ${safe(result.rule_version)}，回收门槛 ${fmt(result.controls.user_recovery_band * 100, 0)}%，价格回收系数 ${fmt(result.recovery_price_coefficient, 1)}；这里只显示观察带外的电量。</p>
      ${result.thermal_startup_reference ? `<p>燃煤机组启动费用参考：${fmt(result.thermal_startup_reference_cost_million_yuan, 3)} 百万元（含税）。仅根据所选容量、冷温热状态和次数计算，未计入模拟利润或正式结算。</p>` : ''}
      <p>计量调平量 ${fmt(result.meter_reconciliation.meter_delta_gwh, 2)} GWh，以模拟月度实时均价 ${fmt(result.meter_reconciliation.reference_price_yuan_per_mwh, 1)} 元/MWh 演示，调平金额 ${fmt(result.meter_reconciliation.illustrative_adjustment_million_yuan, 2)} 百万元。正负号取决于计量差额方向。</p>
      <p>供需缺口未满足量 ${fmt(balance.unserved_gwh, 1)} GWh；外购容量上限 ${fmt(balance.import_capacity_gwh, 1)} GWh。外购电由系统补足缺口，不进入融合盘口。</p>`;
  } catch (error) {
    toast(error.message, true);
  } finally { button.disabled = false; }
}

function periodLabel(period) {
  return `${String(period).padStart(2, '0')}:00–${String((period + 1) % 24).padStart(2, '0')}:00`;
}

function renderHours() {
  const m = state.match;
  const positions = m.positions_by_day[state.selectedDay] || [];
  const open = m.book.filter((order) => order.delivery_day === state.selectedDay);
  $('hour-strip').innerHTML = Array.from({ length: m.rules.periods_per_day }, (_, hour) => {
    const hasAsk = open.some((order) => order.period === hour && order.side === 'sell');
    const position = positions[hour] || 0;
    const baseline = (m.base_contract_by_day?.[state.selectedDay] || [])[hour] || 0;
    const delta = position - baseline;
    const changed = Math.abs(delta) >= 0.001;
    return `<button type="button" class="hour-button ${hour === state.selectedHour ? 'active' : ''} ${changed ? 'has-position' : ''}" data-hour="${hour}" aria-label="选择 ${periodLabel(hour)}"><span>${String(hour).padStart(2, '0')}</span><small>${changed ? (delta > 0 ? '+' : '') + fmt(delta, 1) : hasAsk ? '●' : '—'}</small></button>`;
  }).join('');
}

function depthRows(orders, side) {
  if (!orders.length) return `<p class="empty-state">${state.match.finished ? '比赛已结束，盘口关闭。' : !state.match.is_trading_day ? '今日休市，盘口没有新挂单。' : '当前时段暂无挂单。可以先挂单，再运行一轮 AI。'}</p>`;
  return orders.slice(0, 6).map((order) => `<button type="button" class="depth-row ${side === 'sell' ? 'ask' : 'bid'}" data-price="${order.price}" data-side="${side}" title="用这个报价填入下单栏"><span>${fmt(order.price, 4)}</span><span>${fmt(order.remaining_mwh, 3)} MWh</span><span>${safe(order.agent_id)}</span></button>`).join('');
}

function renderBook() {
  const m = state.match;
  const day = state.selectedDay;
  const hour = state.selectedHour;
  const orders = m.book.filter((order) => order.delivery_day === day && order.period === hour && order.agent_id !== 'you');
  const asks = orders.filter((order) => order.side === 'sell').sort((a, b) => a.price - b.price || a.id - b.id);
  const bids = orders.filter((order) => order.side === 'buy').sort((a, b) => b.price - a.price || a.id - b.id);
  $('asks-list').innerHTML = depthRows(asks, 'sell');
  $('bids-list').innerHTML = depthRows(bids, 'buy');
  $('book-heading').textContent = `${day || '—'} · ${periodLabel(hour)}`;
  const position = (m.positions_by_day[day] || [])[hour] || 0;
  $('selected-position').textContent = `${position > 0 ? '+' : ''}${fmt(position, 3)} MWh`;
  $('ticket-target').textContent = `${day || '暂无可交易日'}  /  ${periodLabel(hour)}`;
  const locked = lockedSide();
  const forecast = (m.forecast_hourly_load_by_day?.[day] || [])[hour] ?? m.forecast_hourly_load_mwh;
  $('ticket-range').textContent = `允许报价 ${fmt(m.rules.fusion_price_min, 3)}—${fmt(m.rules.fusion_price_max, 3)} 元/kWh · 单笔≤${fmt(m.rules.max_order_quantity_mwh, 2)} MWh · 预计负荷 ${fmt(forecast, 2)} MWh${locked ? ` · 今日已锁定${locked === 'buy' ? '买入' : '卖出'}` : ''}`;
  $('order-price').min = m.rules.fusion_price_min;
  $('order-price').max = m.rules.fusion_price_max;
  $('order-quantity').max = m.rules.max_order_quantity_mwh;
}

function renderOrders() {
  const orders = state.match.human_orders.slice().reverse();
  $('my-orders').innerHTML = orders.length ? orders.slice(0, 25).map((order) => `<div class="order-item"><div><strong class="${order.side}">${order.side === 'buy' ? '买入' : '卖出'} ${fmt(order.price, 4)}</strong><small>${order.delivery_day} · ${periodLabel(order.period)} · 剩余 ${fmt(order.remaining_mwh, 3)} / ${fmt(order.quantity_mwh, 3)} MWh</small></div>${order.status === 'open' ? `<button class="cancel-button" data-cancel="${order.id}" type="button">撤单</button>` : `<span class="status-label">${{filled:'已成交',cancelled:'已撤销',expired:'已到期'}[order.status] || safe(order.status)}</span>`}</div>`).join('') : '<p class="empty-state">还没有委托。选择时段后即可挂单。</p>';
}

function renderTrades() {
  const trades = state.match.recent_trades.slice().reverse();
  $('trades-body').innerHTML = trades.length ? trades.slice(0, 20).map((trade) => `<tr><td>${trade.delivery_day}</td><td>${periodLabel(trade.period)}</td><td>${safe(trade.buyer_id)}</td><td>${safe(trade.seller_id)}</td><td>${fmt(trade.quantity_mwh, 3)}</td><td>${fmt(trade.price, 4)}</td></tr>`).join('') : '<tr><td colspan="6" class="empty-state">暂无成交</td></tr>';
}

function renderSettlement() {
  const items = state.match.settlements.slice().reverse();
  $('settlement-list').innerHTML = items.length ? items.slice(0, 12).map((item) => {
    const spotOnly = item.settlement_mode === 'volume_difference' ? item.spot_only_yuan : item.spot_energy_yuan;
    const savings = spotOnly - item.total_yuan;
    return `<div class="settlement-item"><div><strong>${item.delivery_day}</strong><small>演示成本 ${fmt(item.total_yuan, 0)} 元 · 实际负荷 ${fmt(item.actual_load_mwh, 1)} / 合同 ${fmt(item.net_contract_mwh, 1)} MWh</small><small>买多风险 ${fmt(item.over_contract_exposure_mwh, 2)} · 买少风险 ${fmt(item.under_contract_exposure_mwh, 2)} MWh</small></div><strong class="${savings >= 0 ? 'positive' : 'negative'}">${savings >= 0 ? '+' : ''}${fmt(savings, 0)} 元</strong></div>`;
  }).join('') : '<p class="empty-state">推进到交割日后，在这里查看逐日结算。</p>';
}

function renderProduction() {
  const m = state.match;
  $('production-panel').hidden = !m.network?.enabled && !m.production;
  const plan = m.production_by_day?.[state.selectedDay];
  const telemetry = m.production_telemetry;
  const processNames = {flat:'固定负荷', long_reactor_plus_shiftable_auxiliaries:'连续还原炉与可移时辅机', continuous_kiln_plus_shiftable_grinding:'连续熟料窑与可移时粉磨', batch_electric_furnace_and_rolling:'电炉批次与轧机', continuous_electrolysis_with_limited_modulation:'连续电解与有限调节'};
  const zoneNames = {west:'西部', central:'中部', east:'东部'};
  if (plan) $('production-plan-mode').value = plan.mode;
  if (m.price_response) {
    $('price-response-threshold').value = m.price_response.threshold_yuan_per_kwh;
    $('price-response-fraction').value = m.price_response.fraction;
  }
  $('price-response-status').textContent = m.price_response ? `自动响应已开启：上一已公布现货价达到 ${fmt(m.price_response.threshold_yuan_per_kwh, 3)} 元/kWh 时，下一15分钟压减可调设备 ${fmt(m.price_response.fraction * 100, 0)}%。累计触发 ${m.automatic_curtailments} 次。` : '自动响应未开启；只影响物联网企业的可调设备。';
  $('production-summary').innerHTML = plan ? `
    <p><strong>${safe(plan.profile_name)}</strong> · ${safe(processNames[plan.process] || plan.process)} · ${safe(zoneNames[plan.zone] || plan.zone)}区。所选日生产总耗电 ${fmt(plan.gross_energy_mwh, 2)} MWh；厂内光伏自用 ${fmt(plan.onsite_pv_mwh, 2)} MWh，余热发电自用 ${fmt(plan.waste_heat_mwh, 2)} MWh；预计向电网购电 <strong>${fmt(plan.forecast_energy_mwh, 2)} MWh</strong>。可移时工序 ${fmt(plan.shiftable_energy_mwh, 2)} MWh；排产方式：${{normal:'正常',avoid_peak:'避峰',catch_up:'补产'}[plan.mode] || plan.mode}${plan.mode === 'catch_up' ? `，补产目标 ${fmt(plan.recovery_target_mwh, 2)} MWh` : ''}。已发生且未补的欠产 ${fmt(m.production_backlog_mwh, 2)} MWh。</p>
    <p>${telemetry.mode === 'iot' ? '物联网计量：已运行的15分钟电量可见。' : '人工抄报：负荷信息滞后4小时。'} 已看见 ${telemetry.visible_points}/${m.points_per_day} 点，累计生产耗电 ${fmt(telemetry.observed_gross_mwh, 2)} MWh、光伏自用 ${fmt(telemetry.observed_pv_mwh, 2)} MWh、余热自用 ${fmt(telemetry.observed_waste_heat_mwh, 2)} MWh、外购 ${fmt(telemetry.observed_energy_mwh, 2)} MWh；线路限供 ${fmt(telemetry.observed_unserved_grid_mwh, 2)} MWh。${plan.max_realtime_curtail_fraction > 0 ? `可调设备实时最大压减 ${fmt(plan.max_realtime_curtail_fraction * 100, 0)}%。` : '该工艺没有可立即停机的生产设备。'}</p>
    <div class="production-bars" aria-label="所选交割日24小时计划负荷">${plan.hourly_forecast_mwh.map((value, hour) => `<div title="${String(hour).padStart(2,'0')}:00 ${fmt(value, 2)} MWh"><i style="height:${Math.max(4, value / Math.max(...plan.hourly_forecast_mwh, 1) * 100)}%"></i><small>${hour % 3 === 0 ? String(hour).padStart(2,'0') : ''}</small></div>`).join('')}</div>` : '<p>当前席位没有厂内生产计划。售电公司负荷由代理用户组合构成。</p>';
  const grid = m.latest_grid;
  $('grid-summary').innerHTML = `<p>训练线路：西部—中部 ${fmt(m.network.west_central_capacity_mw, 1)} MW，东部—中部 ${fmt(m.network.east_central_capacity_mw, 1)} MW。${grid ? `最近15分钟流向中部：西线 ${fmt(grid.west_to_central_mw, 2)} MW、东线 ${fmt(grid.east_to_central_mw, 2)} MW；${grid.congestion ? '<strong class="negative">出现容量约束</strong>' : '未触发容量约束'}，限供功率 ${fmt(grid.unmet_balance_mw, 2)} MW。火电 ${fmt(grid.generation.thermal_mw, 2)} MW${grid.generation.thermal_on ? '（运行）' : '（停机）'}，水电 ${fmt(grid.generation.hydro_mw, 2)} MW，风电 ${fmt(grid.generation.wind_mw, 2)} MW，光伏 ${fmt(grid.generation.solar_mw, 2)} MW，外购 ${fmt(grid.imports_mw, 2)} MW。` : '推进15分钟后公布线路流量和机组状态。'} 这是三区简化网络，不是青海真实线路潮流。</p>`;
}

function renderStatement() {
  const m = state.match, sheet = m.statement;
  const statementHeaders = $('statement-point-body').closest('table').querySelectorAll('thead th');
  statementHeaders[5].textContent = sheet.settlement_mode === 'volume_difference' ? '实时量差电费' : '现货费';
  statementHeaders[6].textContent = sheet.settlement_mode === 'volume_difference' ? '中长期合同电费' : '合同价差';
  const status = sheet.pending_reference_points ? '待结算（合同参考价缺样本）' : ({unavailable: '交割中', draft: '待核对', queried: '有异议', confirmed: '已确认'}[sheet.status] || sheet.status);
  $('statement-summary').innerHTML = `<p>状态：<strong>${status}</strong>；已计入 ${sheet.daily_rows.length} 个交割日。${sheet.settlement_mode === 'volume_difference' ? 'V6 量差结算' : '演示结算'}：${safe(sheet.line_items[0].label)} ${fmt(sheet.line_items[0].amount_yuan, 2)} 元，${safe(sheet.line_items[1].label)} ${fmt(sheet.line_items[1].amount_yuan, 2)} 元${sheet.line_items[2] ? `，${safe(sheet.line_items[2].label)} ${fmt(sheet.line_items[2].amount_yuan, 2)} 元` : ''}，已建模小计 <strong>${fmt(sheet.known_total_yuan, 2)} 元</strong>。${sheet.reconciles ? '已计金额已对平。' : '逐日金额待核对。'}${sheet.pending_reference_points ? ` 有 ${sheet.pending_reference_points} 个时点回收费用待参考价，当前为已知金额小计。` : ''}</p>
    <p>电网表计购电 ${fmt(sheet.actual_load_mwh, 2)} MWh，净合同 ${fmt(sheet.net_contract_mwh, 2)} MWh。${m.production ? `实际生产耗电 ${fmt(sheet.factory_energy_balance.gross_mwh, 2)} MWh，厂内光伏自用 ${fmt(sheet.factory_energy_balance.onsite_pv_mwh, 2)} MWh，余热自用 ${fmt(sheet.factory_energy_balance.waste_heat_mwh, 2)} MWh。主动压减少生产 ${fmt(sheet.factory_energy_balance.lost_due_curtail_mwh, 2)} MWh，线路限供少生产 ${fmt(sheet.factory_energy_balance.lost_due_grid_mwh, 2)} MWh，后续补产 ${fmt(sheet.factory_energy_balance.recovered_work_mwh, 2)} MWh，尚未补的产出损失估值 ${fmt(sheet.factory_energy_balance.lost_output_value_yuan, 2)} 元；电费加产出损失 ${fmt(m.score.energy_plus_output_loss_yuan, 2)} 元。` : ''}尚未建模：${sheet.pending_external_items.map(safe).join('、')}；这里不是正式电费账单。</p>
    ${sheet.queries.length ? `<p>已提交 ${sheet.queries.length} 条核对异议，等待依据原始计量和结算资料处理。</p>` : ''}`;
  if (!sheet.daily_rows.some((row) => row.delivery_day === state.statementDay)) state.statementDay = sheet.daily_rows.at(-1)?.delivery_day || null;
  $('statement-day').innerHTML = sheet.daily_rows.length ? sheet.daily_rows.map((row) => `<option value="${safe(row.delivery_day)}">${safe(row.delivery_day)}</option>`).join('') : '<option value="">尚无交割日</option>';
  $('statement-day').value = state.statementDay || '';
  const rows = sheet.daily_rows.find((row) => row.delivery_day === state.statementDay)?.point_rows || [];
  $('statement-point-body').innerHTML = rows.length ? rows.map((row) => `<tr><td>${String(Math.floor(row.point / m.rules.points_per_period)).padStart(2, '0')}:${String(row.point % m.rules.points_per_period * 15).padStart(2, '0')}</td><td>${fmt(row.meter_mwh, 3)}</td><td>${fmt(row.spot_price_yuan_per_kwh, 4)}</td><td>${fmt(row.base_contract_mwh, 3)}</td><td>${fmt(row.fusion_contract_mwh, 3)}</td><td>${fmt(row.spot_energy_yuan, 2)}</td><td>${fmt(row.contract_adjustment_yuan, 2)}</td><td>${row.recovery_pending ? '待计' : fmt(row.recovery_charge_yuan || 0, 2)}</td><td>${fmt(row.total_yuan, 2)}</td></tr>`).join('') : '<tr><td colspan="9" class="empty-state">交割后显示96点逐项明细</td></tr>';
}

function renderChart() {
  const item = state.match.latest_spot;
  $('spot-day-label').textContent = item ? `${item.day} · ${item.prices.length}/${state.match.points_per_day} 点` : '';
  if (!item) {
    $('spot-chart').innerHTML = '<p class="empty-state">尚无公开的现货价格。推进15分钟后逐点公布。</p>';
    return;
  }
  const values = item.prices;
  const width = 800, height = 150, padding = 17;
  const min = state.match.rules.spot_price_min, max = state.match.rules.spot_price_max;
  const points = values.map((v, i) => `${padding + i * (width - 2 * padding) / (state.match.points_per_day - 1)},${height - padding - (v - min) / Math.max(max - min, 0.001) * (height - 2 * padding)}`).join(' ');
  const lastX = padding + (values.length - 1) * (width - 2 * padding) / (state.match.points_per_day - 1);
  const lastY = height - padding - (values.at(-1) - min) / Math.max(max - min, 0.001) * (height - 2 * padding);
  const area = `${padding},${height - padding} ${points} ${lastX},${height - padding}`;
  $('spot-chart').innerHTML = `<svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" role="img" aria-label="${item.day} 已公布的 ${values.length} 个合成现货价格点"><defs><linearGradient id="fill" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#2468b4" stop-opacity=".16"/><stop offset="1" stop-color="#2468b4" stop-opacity="0"/></linearGradient></defs><line x1="${padding}" y1="${height - padding}" x2="${width - padding}" y2="${height - padding}" stroke="#cbd9e7"/><line x1="${padding}" y1="${height / 2}" x2="${width - padding}" y2="${height / 2}" stroke="#e0e8f0" stroke-dasharray="4 5"/><polygon points="${area}" fill="url(#fill)"/><polyline points="${points}" fill="none" stroke="#2468b4" stroke-width="2.5" vector-effect="non-scaling-stroke"/><circle cx="${lastX}" cy="${lastY}" r="3.5" fill="#2468b4"/></svg>`;
}

function render() {
  const m = state.match;
  if (!m) return;
  if (!state.selectedDay || state.selectedDay > m.last_day || (m.earliest_delivery && state.selectedDay < m.earliest_delivery)) {
    state.selectedDay = m.earliest_delivery || m.settlements.at(-1)?.delivery_day || m.last_day;
  }
  $('match-id-label').textContent = state.matchId;
  $('day-heading').textContent = m.trading_day;
  $('match-subline').textContent = `${m.human_role === 'retailer' ? '售电公司' : '企业自用'}席位 · ${m.rules.version} · 种子 ${m.seed}${m.finished ? ' · 比赛已结束' : !m.is_trading_day ? ' · 今日休市' : ''}`;
  $('delivery-day').min = m.finished ? m.start_day : (m.earliest_delivery || m.start_day);
  $('delivery-day').max = m.last_day;
  $('delivery-day').value = state.selectedDay || '';
  $('delivery-day').disabled = !m.finished && !m.earliest_delivery;
  $('metric-actions').textContent = `${m.actions_remaining} / ${m.rules.max_monthly_actions}`;
  $('metric-volume').textContent = fmt(m.human_traded_mwh, 3);
  $('metric-cost').textContent = fmt(m.score.energy_plus_output_loss_yuan ?? m.score.arena_cost_yuan, 0);
  $('metric-savings').textContent = `${m.score.illustrative_savings_yuan >= 0 ? '+' : ''}${fmt(m.score.illustrative_savings_yuan, 0)}`;
  $('metric-savings').parentElement.classList.toggle('loss', m.score.illustrative_savings_yuan < 0);
  const time = `${String(Math.floor(m.current_point / m.rules.points_per_period)).padStart(2, '0')}:${String((m.current_point % m.rules.points_per_period) * 60 / m.rules.points_per_period).padStart(2, '0')}`;
  $('rounds-note').textContent = m.finished ? '训练已结束，金额状态见对账单' : `${time} · ${m.is_trading_day ? `AI剩余 ${m.ai_rounds_remaining} 轮` : '今日休市'}`;
  renderHours(); renderBook(); renderOrders(); renderTrades(); renderSettlement(); renderStatement(); renderProduction(); renderChart(); syncButtons();
  window.renderSimulationMarket?.();
}

function setSide(side) {
  state.side = side;
  document.querySelectorAll('.side-toggle button').forEach((button) => button.classList.toggle('active', button.dataset.side === side));
  $('submit-order-button').textContent = side === 'buy' ? '提交买单 →' : '提交卖单 →';
  syncButtons();
}

async function submitOrder(event) {
  event.preventDefault();
  const m = state.match;
  if (!m || !state.selectedDay) return toast('当前没有可交易的交割日', true);
  const price = Number($('order-price').value), quantity = Number($('order-quantity').value);
  if (!Number.isFinite(price) || price < m.rules.fusion_price_min || price > m.rules.fusion_price_max) return toast('报价超出融合交易区间', true);
  if (!Number.isFinite(quantity) || quantity <= 0) return toast('请输入正的交易电量', true);
  if (quantity > m.rules.max_order_quantity_mwh) return toast('电量超过本场单笔上限', true);
  const result = await action('orders', { side: state.side, delivery_day: state.selectedDay, period: state.selectedHour, price, quantity_mwh: quantity });
  if (result) toast('挂单已提交；若与对手报价相交，将即时成交');
}

async function exportMatch() {
  if (!state.matchId) return;
  try {
    const payload = await api(`/api/matches/${state.matchId}/export`);
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url; link.download = `elec-trade-arena-${state.matchId}.json`;
    document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast('比赛记录已导出');
  } catch (error) { toast(error.message, true); }
}

async function boot() {
  try {
    state.meta = await api('/api/meta');
    $('monthly-month').innerHTML = Array.from({ length: 12 }, (_, index) => `<option value="2026-${String(index + 1).padStart(2, '0')}">2026 年 ${index + 1} 月</option>`).join('');
    $('monthly-month').value = '2026-' + String(new Date().getMonth() + 1).padStart(2, '0');
    $('start-day').value = state.meta.default_start_day;
    window.drawSimulationCalendar?.();
    applyMonthPreset();
    initRules(state.meta.default_rules);
    const saved = localStorage.getItem('elec-trade-arena-match');
    if (saved) {
      try {
        state.match = await api(`/api/matches/${saved}`);
        state.matchId = saved;
        state.selectedDay = state.match.earliest_delivery || state.match.settlements.at(-1)?.delivery_day || state.match.last_day;
        showArena(); render();
        window.setSimulationNav?.('fusion');
      } catch { localStorage.removeItem('elec-trade-arena-match'); }
    }
  } catch (error) { toast(`服务不可用：${error.message}`, true); }
}

$('create-form').addEventListener('submit', createMatch);
$('start-day').addEventListener('change', applyMonthPreset);
$('human-role').addEventListener('change', () => {
  $('production-profile').disabled = $('human-role').value === 'retailer';
  $('telemetry-mode').disabled = $('human-role').value === 'retailer';
  $('scenario-onsite-pv').disabled = $('human-role').value === 'retailer';
  $('scenario-waste-heat').disabled = $('human-role').value === 'retailer';
});
$('order-form').addEventListener('submit', submitOrder);
$('new-match-button').addEventListener('click', showSetup);
$('monthly-button').addEventListener('click', showMonthly);
$('monthly-back').addEventListener('click', leaveMonthly);
$('monthly-use').addEventListener('click', useMonthlyScenario);
$('monthly-form').addEventListener('submit', runMonthly);
$('production-plan-button').addEventListener('click', async () => {
  const result = await action('production-plan', {delivery_day: state.selectedDay, mode: $('production-plan-mode').value});
  if (result) toast('排产已保存；对应小时预计负荷和交易额度已更新');
});
$('production-curtail-button').addEventListener('click', async () => {
  const result = await action('production-curtail', {
    duration_points: Number($('production-curtail-points').value),
    fraction: Number($('production-curtail-fraction').value),
  });
  if (result) toast('可调设备压减已安排，从当前15分钟点开始');
});
$('price-response-enable').addEventListener('click', async () => {
  const result = await action('price-response', {
    threshold: Number($('price-response-threshold').value),
    fraction: Number($('price-response-fraction').value),
  });
  if (result) toast('按价自动压减已开启；下一时点开始依据上一已公布价格判断');
});
$('price-response-disable').addEventListener('click', async () => {
  const result = await action('price-response', {threshold: null});
  if (result) toast('按价自动压减已关闭');
});
$('statement-confirm-button').addEventListener('click', async () => {
  const result = await action('statement-confirm');
  if (result) toast('模拟核对单已确认');
});
$('statement-query-button').addEventListener('click', async () => {
  const note = $('statement-query-note').value.trim();
  if (!note) return toast('请写明异议内容', true);
  const result = await action('statement-query', {category: $('statement-query-category').value, note});
  if (result) { $('statement-query-note').value = ''; toast('核对异议已记录'); }
});
$('ai-round-button').addEventListener('click', async () => { const result = await action('ai-round'); if (result) toast(`AI 新增 ${result.ai_orders_placed} 笔挂单`); });
$('tick-button').addEventListener('click', async () => { const result = await action('tick'); if (result) toast(result.finished ? '本月比赛结束，可以导出记录' : `已公布一个15分钟现货点`); });
$('advance-button').addEventListener('click', async () => { const result = await action('advance'); if (result) toast(result.finished ? '本月比赛结束，可以导出记录' : `已进入 ${result.trading_day}`); });
$('export-button').addEventListener('click', exportMatch);
$('delivery-day').addEventListener('change', (event) => { state.selectedDay = event.target.value; render(); });
$('statement-day').addEventListener('change', (event) => { state.statementDay = event.target.value; renderStatement(); });
$('hour-strip').addEventListener('click', (event) => { const button = event.target.closest('[data-hour]'); if (button) { state.selectedHour = Number(button.dataset.hour); renderHours(); renderBook(); syncButtons(); } });
document.querySelector('.side-toggle').addEventListener('click', (event) => { const button = event.target.closest('[data-side]'); if (button) setSide(button.dataset.side); });
document.querySelector('.book-grid').addEventListener('click', (event) => { const row = event.target.closest('[data-price]'); if (row) { setSide(row.dataset.side === 'sell' ? 'buy' : 'sell'); $('order-price').value = row.dataset.price; $('order-quantity').focus(); } });
$('my-orders').addEventListener('click', async (event) => { const button = event.target.closest('[data-cancel]'); if (button) { const result = await action('cancel', { order_id: Number(button.dataset.cancel) }); if (result) toast('委托已撤销，次数已扣除'); } });
setSide('buy');
boot();
