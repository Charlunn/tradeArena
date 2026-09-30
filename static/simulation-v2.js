// Visual layout follows the supplied MHTML pages. Match actions remain in app.js.
(() => {
  const $ = id => document.getElementById(id);
  const shell = document.querySelector('.app-shell');
  const names = {home:'首页',fusion:'滚动融合交易申报',orders:'连续竞价结果查询',trades:'成交详情查询',results:'日融合交易结果查询',notices:'交易公告',contracts:'中长期合同曲线数据查询',settlement:'结算单查询',production:'生产与负荷调节',monthly:'省级月度沙盘'};
  let page='home', monthOffset=0, modal='';
  const n=(x,d=3)=>Number(x||0).toFixed(d);
  const dateName=x=>x?`${x.slice(0,4)}年${x.slice(5,7)}月${x.slice(8,10)}日`:'';
  const slot=h=>`${String(h).padStart(2,'0')}:00-${String(h+1).padStart(2,'0')}:00`;
  const b=(label,act)=>`<button type="button" class="ref-btn" data-action="${act}">${label}</button>`;
  const rows24=fn=>Array.from({length:24},(_,h)=>fn(h)).join('');

  function restoreModal() {
    const content=$('simulation-modal-content');
    if(modal==='order') {
      const book=content.querySelector('.book-panel'), ticket=content.querySelector('.ticket-panel');
      if(book)document.querySelector('.main-column').insertBefore(book,document.querySelector('.chart-panel'));
      if(ticket)document.querySelector('.side-column').prepend(ticket);
    }
    if(modal==='statement') {
      const summary=content.querySelector('#statement-summary');
      if(summary)document.querySelector('.side-column').append(summary.closest('.panel'));
    }
    content.replaceChildren(); $('simulation-modal').hidden=true; modal='';
  }
  function openModal(title,type,html='') { restoreModal(); modal=type; $('simulation-modal').dataset.kind=type; $('simulation-modal-title').textContent=title; $('simulation-modal-content').innerHTML=html; $('simulation-modal').hidden=false; }
  function setNav(name) {
    if(!names[name])return;
    page=name; shell.dataset.page=name;
    let marked=false;document.querySelectorAll('.system-sidebar [data-view]').forEach(item=>{const active=item.dataset.view===name&&!marked;item.classList.toggle('active',active);if(active)marked=true;});
    $('workspace-tab').textContent=names[name];
    $('workspace-breadcrumb').textContent=name==='home'?'当前位置： 首页':`当前位置： 首页 / ${name==='settlement'?'我的结算':name==='monthly'||name==='production'?'模拟训练':'中长期交易'} / ${names[name]}`;
    $('create-dialog').hidden=true; restoreModal();
    if(state.match)renderPage();
  }
  window.setSimulationNav=setNav;
  function activate(name) {
    if(name==='monthly')showMonthly();
    else if(name==='home'){$('setup-screen').hidden=false;$('arena-screen').hidden=true;$('monthly-screen').hidden=true;}
    else if(state.match){showArena();render();}
    else {$('setup-screen').hidden=false;$('arena-screen').hidden=true;$('monthly-screen').hidden=true;toast('请先创建模拟场次');name='home';}
    setNav(name);window.scrollTo(0,0);
  }
  document.querySelector('.system-sidebar').addEventListener('click',e=>{const item=e.target.closest('[data-view]');if(item)activate(item.dataset.view);});
  $('monthly-button').addEventListener('click',()=>activate('monthly'));
  $('new-match-button').addEventListener('click',()=>setTimeout(()=>activate('home'),0));
  const clock=()=>{$('system-clock').textContent=new Intl.DateTimeFormat('zh-CN',{dateStyle:'short',timeStyle:'medium'}).format(new Date());};clock();setInterval(clock,1000);

  function calendar() {
    const chosen=$('start-day').value||'2026-09-29', source=new Date(`${chosen}T12:00:00`), date=new Date(source.getFullYear(),source.getMonth()+monthOffset,1);
    const y=date.getFullYear(),m=date.getMonth(),offset=(date.getDay()+6)%7,days=new Date(y,m+1,0).getDate();
    $('calendar-month').textContent=`${y}年${String(m+1).padStart(2,'0')}月`;
    $('calendar-grid').innerHTML=['一','二','三','四','五','六','日'].map(x=>`<b class="calendar-weekday">${x}</b>`).join('')+Array.from({length:offset},()=>'<span class="calendar-empty"></span>').join('')+Array.from({length:days},(_,i)=>{const day=i+1,value=`${y}-${String(m+1).padStart(2,'0')}-${String(day).padStart(2,'0')}`,weekday=new Date(y,m,day).getDay();return `<button type="button" class="calendar-day ${value===chosen?'selected':''}" data-date="${value}"><strong>${day}</strong>${weekday>0&&weekday<6?'<small>日滚动交易</small>':''}</button>`;}).join('');
    $('home-event-body').innerHTML=`<tr><td>1</td><td>${dateName(chosen)}日滚动交易</td><td>09:00-17:00</td><td>滚动撮合</td><td>模拟训练</td><td><button type="button" class="ref-link" id="home-enter">${state.match?'进入交易':'创建场次'}</button></td></tr>`;
  }
  window.drawSimulationCalendar=calendar;
  $('calendar-prev').onclick=()=>{monthOffset--;calendar();};$('calendar-next').onclick=()=>{monthOffset++;calendar();};
  $('calendar-grid').onclick=e=>{const item=e.target.closest('[data-date]');if(item){$('start-day').value=item.dataset.date;$('start-day').dispatchEvent(new Event('change',{bubbles:true}));calendar();}};
  $('start-day').addEventListener('change',()=>{monthOffset=0;calendar();});
  $('open-create').onclick=()=>{$('create-dialog').hidden=false;};$('close-create').onclick=()=>{$('create-dialog').hidden=true;};
  $('home-event-body').onclick=e=>{if(e.target.id==='home-enter'){if(state.match)activate('fusion');else $('create-dialog').hidden=false;}};
  setTimeout(calendar,0);

  function renderMarket() {
    const m=state.match;if(!m)return;
    const days=Object.keys(m.positions_by_day||{}).filter(x=>x>=m.trading_day).slice(0,6), current=state.selectedDay;
    $('trade-day-tabs').innerHTML=(days.length?days:[current]).map(x=>`<button type="button" data-day="${x}" class="${x===current?'active':''}">${dateName(m.trading_day)}日滚动交易(${x})</button>`).join('');
    $('action-limit').textContent=m.rules.max_monthly_actions;
    $('action-used').textContent=m.rules.max_monthly_actions-m.actions_remaining;
    $('action-left').textContent=m.actions_remaining;
    const positions=m.positions_by_day?.[current]||[],forecast=m.forecast_hourly_load_by_day?.[current]||[];
    const depth=(order,type)=>`<td class="${type}-cell">${order?n(order.price*1000):'-'}<small>${order?n(order.remaining_mwh):'-'}</small></td>`;
    $('market-period-body').innerHTML=rows24(h=>{
      const book=m.book.filter(o=>o.delivery_day===current&&o.period===h&&o.agent_id!=='you');
      const buys=book.filter(o=>o.side==='buy').sort((a,b)=>b.price-a.price),sells=book.filter(o=>o.side==='sell').sort((a,b)=>a.price-b.price);
      const held=Number(positions[h]||0),load=Number(forecast[h]??m.forecast_hourly_load_mwh??0),unfilled=m.human_orders.filter(o=>o.delivery_day===current&&o.period===h&&o.status==='open').reduce((sum,o)=>sum+Number(o.remaining_mwh||0),0),last=m.recent_trades.filter(t=>t.delivery_day===current&&t.period===h).at(-1);
      return `<tr data-period="${h}" tabindex="0" class="${h===state.selectedHour?'selected-row':''}"><td><span class="period-tag">${slot(h)}</span></td><td>${last?n(last.price*1000):'-'}</td>${[0,1,2].map(i=>depth(buys[i],'bid')).join('')}${[0,1,2].map(i=>depth(sells[i],'ask')).join('')}<td>${n(held)}<small>${n(held)}</small></td><td>${n(unfilled)}</td><td>${n(Math.max(0,load*m.rules.max_user_contract_to_forecast_ratio-held))}</td><td>${n(held)}</td><td class="quick-action-cell"><button type="button" class="quick-trade-button" data-quick="trade" data-hour="${h}" aria-label="${slot(h)} 快速交易">＋</button><button type="button" class="quick-cancel-button" data-quick="cancel" data-hour="${h}" aria-label="${slot(h)} 快速撤销">−</button></td></tr>`;
    });
    if(page!=='fusion'&&page!=='home')renderPage();
  }
  window.renderSimulationMarket=renderMarket;
  $('trade-day-tabs').onclick=e=>{const item=e.target.closest('[data-day]');if(item){state.selectedDay=item.dataset.day;render();}};
  $('market-period-body').onclick=e=>{const quick=e.target.closest('[data-quick]');if(quick){state.selectedHour=Number(quick.dataset.hour);render();if(quick.dataset.quick==='trade')quickTradeModal();else quickCancelModal();return;}const row=e.target.closest('[data-period]');if(row){state.selectedHour=Number(row.dataset.period);render();}};
  $('market-period-body').onkeydown=e=>{if(e.key==='Enter'&&e.target.matches('[data-period]'))quickTradeModal();};
  function orderModal(){openModal(`${dateName(state.selectedDay)} ${slot(state.selectedHour)} 申报`,'order','<div class="ref-order-layout"></div>');$('simulation-modal-content').firstElementChild.append(document.querySelector('.book-panel'),document.querySelector('.ticket-panel'));}
  $('detail-open').onclick=orderModal;
  function quickTradeModal(){
    const m=state.match,h=state.selectedHour,day=state.selectedDay,held=Number(m.positions_by_day?.[day]?.[h]||0),load=Number(m.forecast_hourly_load_by_day?.[day]?.[h]||m.forecast_hourly_load_mwh||0),canBuy=Math.max(0,load*m.rules.max_user_contract_to_forecast_ratio-held),min=n(m.rules.fusion_price_min*1000,0),max=n(m.rules.fusion_price_max*1000,0);
    openModal(`${day} ${slot(h)}申报`,'quick-trade',`<form id="quick-form"><div class="quick-form-row"><label>交易方向：</label><div class="quick-direction"><button type="button" class="active" data-side="buy">◉　买入</button><button type="button" data-side="sell">◯　卖出</button></div></div><div class="quick-form-row"><label>日电量：</label><div class="quick-field"><input id="quick-qty" type="number" min="0.001" step="0.001" placeholder="可买 ${n(canBuy)}"><span>MWh</span></div><button class="quick-step" type="button" data-step="qty-down">-</button><button class="quick-step" type="button" data-step="qty-up">+</button><em>x 1 天</em></div><div class="quick-form-row"><label>总电量：</label><div class="quick-field"><input id="quick-total" type="text" readonly><span>MWh</span></div></div><div class="quick-form-row"><label>电价：</label><div class="quick-field"><input id="quick-price" type="number" min="${min}" max="${max}" step="0.001" placeholder="${min}-${max}"><span>元/MWh</span></div><button class="quick-step" type="button" data-step="price-down">-</button><button class="quick-step" type="button" data-step="price-up">+</button></div><div class="quick-form-actions"><button type="button" data-action="quick-close">取消</button><button type="submit">确定</button></div></form>`);
  }
  function quickCancelModal(){
    const orders=state.match.human_orders.filter(o=>o.status==='open'&&o.delivery_day===state.selectedDay&&o.period===state.selectedHour);
    openModal('撤销','quick-cancel',`<div class="quick-cancel-actions"><button type="button" class="ref-btn" data-action="cancel-confirm" ${orders.length?'':'disabled'}>撤 销</button></div><div class="quick-cancel-scroll"><table class="ref-table"><thead><tr><th>交易单元名称</th><th>时段类型</th><th>交易方向</th><th>电量</th><th>报价</th><th>未成交电量</th><th>申报状态</th><th>申报时间</th></tr></thead><tbody>${orders.length?orders.map(o=>`<tr><td>模拟交易单元</td><td><span class="period-tag">${slot(o.period)}</span></td><td>${o.side==='buy'?'买入':'卖出'}</td><td>${n(o.quantity_mwh)}</td><td>${n(o.price*1000)}</td><td>${n(o.remaining_mwh)}</td><td>未成交</td><td>模拟训练</td></tr>`).join(''):'<tr><td colspan="8">当前时段没有可撤销的委托</td></tr>'}</tbody></table></div>`);
  }
  $('training-open').onclick=()=>{
    const m=state.match;
    openModal('模拟训练控制','training',`<div class="training-summary"><div><span>当前交易日</span><strong>${m.trading_day}</strong></div><div><span>本月剩余操作</span><strong>${m.actions_remaining} / ${m.rules.max_monthly_actions}</strong></div><div><span>已成交电量</span><strong>${n(m.human_traded_mwh)} MWh</strong></div><div><span>交割进度</span><strong>${m.current_point} / ${m.points_per_day}</strong></div></div><div class="ref-operations training-actions">${b('运行一轮 AI','train-ai')}${b('推进15分钟','train-tick')}${b('推进至下一天','train-day')}${b('查看结算单','train-statement')}${b('导出记录','train-export')}</div>`);
  };

  function ordersModal(kind='orders') {
    openModal('我的交易信息','orders',`<div class="ref-tabs"><button data-tab="orders" class="${kind==='orders'?'active':''}">委托单</button><button data-tab="trades" class="${kind==='trades'?'active':''}">成交信息</button></div><div class="ref-filter">交易时段 <select id="modal-hour"><option value="">全部</option>${rows24(h=>`<option value="${h}">${slot(h)}</option>`)}</select>${b('查询','modal-search')}${b('重置','modal-reset')}</div><div id="modal-results"></div>`);
    renderModalResults(kind);
  }
  function renderModalResults(kind) {
    const hour=$('modal-hour')?.value||'',m=state.match;
    if(kind==='orders'){
      const list=m.human_orders.slice().reverse().filter(o=>hour===''||String(o.period)===hour);
      $('modal-results').innerHTML=`<table class="ref-table"><thead><tr><th>序号</th><th>交易单元</th><th>交易时段</th><th>方向</th><th>申报电量(MWh)</th><th>申报价格(元/MWh)</th><th>剩余电量</th><th>状态</th><th>操作</th></tr></thead><tbody>${list.length?list.map((o,i)=>`<tr><td>${i+1}</td><td>模拟交易单元</td><td>${o.delivery_day} ${slot(o.period)}</td><td>${o.side==='buy'?'买入':'卖出'}</td><td>${n(o.quantity_mwh)}</td><td>${n(o.price*1000)}</td><td>${n(o.remaining_mwh)}</td><td>${o.status}</td><td>${o.status==='open'?`<button class="ref-link" data-cancel="${o.id}">撤单</button>`:'-'}</td></tr>`).join(''):'<tr><td colspan="9">暂无委托信息</td></tr>'}</tbody></table>`;
    }else{
      const list=m.recent_trades.slice().reverse().filter(t=>hour===''||String(t.period)===hour);
      $('modal-results').innerHTML=`<table class="ref-table"><thead><tr><th>序号</th><th>交割日期</th><th>交易时段</th><th>买方</th><th>卖方</th><th>成交电量(MWh)</th><th>成交价格(元/MWh)</th></tr></thead><tbody>${list.length?list.map((t,i)=>`<tr><td>${i+1}</td><td>${t.delivery_day}</td><td>${slot(t.period)}</td><td>${t.buyer_id}</td><td>${t.seller_id}</td><td>${n(t.quantity_mwh)}</td><td>${n(t.price*1000)}</td></tr>`).join(''):'<tr><td colspan="7">暂无成交信息</td></tr>'}</tbody></table>`;
    }
  }
  $('orders-open').onclick=()=>ordersModal();
  $('market-refresh').onclick=()=>{render();toast('行情已刷新');};
  $('simulation-modal-close').onclick=restoreModal;
  $('simulation-modal').onclick=e=>{if(e.target===$('simulation-modal'))restoreModal();};
  document.addEventListener('keydown',e=>{if(e.key==='Escape')restoreModal();});

  function batchModal(){
    const m=state.match,day=state.selectedDay;
    openModal(`批量上报 - ${dateName(m.trading_day)}日滚动交易(${day})`,'batch',`<div class="ref-operations">${b('导入','batch-import')}${b('导出','batch-export')}${b('申报','batch-submit')}</div><div class="ref-scroll"><table class="ref-table"><thead><tr><th><input type="checkbox" id="batch-all"></th><th>时段</th><th>可买电量</th><th>可卖电量</th><th>剩余次数</th><th>买卖方向</th><th>申报电量(MWh)</th><th>申报总电量</th><th>申报价格(元/MWh)</th></tr></thead><tbody>${rows24(h=>`<tr><td><input class="batch-check" type="checkbox" data-hour="${h}"></td><td>${slot(h)}</td><td>${n(Math.max(0,(m.forecast_hourly_load_by_day?.[day]?.[h]||0)*m.rules.max_user_contract_to_forecast_ratio-(m.positions_by_day?.[day]?.[h]||0)))}</td><td>${n(m.positions_by_day?.[day]?.[h])}</td><td>${m.actions_remaining}</td><td><select class="batch-side"><option value="buy">买入</option><option value="sell">卖出</option></select></td><td><input class="batch-qty" type="number" min="0.001" step="0.001"></td><td>—</td><td><input class="batch-price" type="number" min="0" step="0.001"></td></tr>`)}</tbody></table></div>`);
  }
  $('batch-open').onclick=batchModal;
  async function submitBatch(){
    const checks=[...$('simulation-modal-content').querySelectorAll('.batch-check:checked')];if(!checks.length)return toast('请勾选申报时段',true);
    for(const check of checks){const row=check.closest('tr'),qty=Number(row.querySelector('.batch-qty').value),price=Number(row.querySelector('.batch-price').value)/1000;if(!qty||!price)return toast(`${slot(Number(check.dataset.hour))} 请填写电量和价格`,true);const result=await action('orders',{side:row.querySelector('.batch-side').value,delivery_day:state.selectedDay,period:Number(check.dataset.hour),price,quantity_mwh:qty});if(!result)return;}
    toast(`已提交 ${checks.length} 个时段的申报`);restoreModal();render();
  }
  $('simulation-modal-content').addEventListener('change',e=>{if(e.target.id==='batch-all')$('simulation-modal-content').querySelectorAll('.batch-check').forEach(x=>x.checked=e.target.checked);});
  $('simulation-modal-content').addEventListener('click',async e=>{
    const side=e.target.closest('.quick-direction [data-side]');if(side){$('simulation-modal-content').querySelectorAll('.quick-direction button').forEach(x=>x.classList.toggle('active',x===side));const m=state.match,h=state.selectedHour,day=state.selectedDay,held=Number(m.positions_by_day?.[day]?.[h]||0),load=Number(m.forecast_hourly_load_by_day?.[day]?.[h]||m.forecast_hourly_load_mwh||0);$('quick-qty').placeholder=side.dataset.side==='buy'?`可买 ${n(Math.max(0,load*m.rules.max_user_contract_to_forecast_ratio-held))}`:`可卖 ${n(held)}`;return;}
    const step=e.target.closest('[data-step]');if(step){const input=$(step.dataset.step.startsWith('qty')?'quick-qty':'quick-price'),delta=step.dataset.step.startsWith('qty')?1:1;input.value=n(Math.max(0,Number(input.value||0)+(step.dataset.step.endsWith('up')?delta:-delta)),step.dataset.step.startsWith('qty')?3:3);input.dispatchEvent(new Event('input',{bubbles:true}));return;}
    const tab=e.target.closest('[data-tab]');if(tab){const old=$('modal-hour').value;ordersModal(tab.dataset.tab);$('modal-hour').value=old;renderModalResults(tab.dataset.tab);return;}
    const act=e.target.closest('[data-action]')?.dataset.action;
    if(act==='quick-close')restoreModal();
    if(act==='cancel-confirm'){
      const orders=state.match.human_orders.filter(o=>o.status==='open'&&o.delivery_day===state.selectedDay&&o.period===state.selectedHour);
      openModal('提示','quick-confirm',`<div class="quick-confirm-message">确定撤销 ${slot(state.selectedHour)} 的 ${orders.length} 笔未成交委托吗？</div><div class="quick-form-actions"><button type="button" data-action="quick-close">取消</button><button type="button" data-action="cancel-execute">确定</button></div>`);
    }
    if(act==='cancel-execute'){
      const orders=state.match.human_orders.filter(o=>o.status==='open'&&o.delivery_day===state.selectedDay&&o.period===state.selectedHour);
      for(const order of orders){const result=await action('cancel',{order_id:Number(order.id)});if(!result)return;}
      restoreModal();toast(`已撤销 ${orders.length} 笔委托`);render();
    }
    if(act==='modal-search')renderModalResults($('simulation-modal-content').querySelector('[data-tab].active').dataset.tab);
    if(act==='modal-reset'){$('modal-hour').value='';renderModalResults($('simulation-modal-content').querySelector('[data-tab].active').dataset.tab);}
    if(act==='batch-submit')await submitBatch();
    if(act==='batch-import')toast('请在表格填写并勾选申报时段');
    if(act==='batch-export')toast('申报表显示在当前页面');
    if(act==='train-statement'){restoreModal();activate('settlement');return;}
    const training={"train-ai":"ai-round-button","train-tick":"tick-button","train-day":"advance-button","train-export":"export-button"};
    if(training[act]){restoreModal();$(training[act]).click();}
    const cancel=e.target.closest('[data-cancel]');if(cancel){const result=await action('cancel',{order_id:Number(cancel.dataset.cancel)});if(result){toast('委托已撤销');ordersModal();}}
  });
  $('simulation-modal-content').addEventListener('input',e=>{if(e.target.id==='quick-qty')$('quick-total').value=e.target.value?n(Number(e.target.value)):'';});
  $('simulation-modal-content').addEventListener('submit',async e=>{if(e.target.id!=='quick-form')return;e.preventDefault();const qty=Number($('quick-qty').value),price=Number($('quick-price').value)/1000,side=$('simulation-modal-content').querySelector('.quick-direction .active').dataset.side;if(!qty||!price)return toast('请填写日电量和电价',true);const result=await action('orders',{side,delivery_day:state.selectedDay,period:state.selectedHour,price,quantity_mwh:qty});if(result){restoreModal();toast('申报已提交');render();}});

  function renderPage(){
    const m=state.match,el=$('reference-page');if(!m)return;
    el.hidden=!['orders','trades','results','notices','contracts','settlement'].includes(page);if(el.hidden)return;
    const filter=`<div class="ref-filter"><label>交易日期 <input id="ref-date" type="date" value="${state.selectedDay||m.trading_day}"></label><label>交易单元 <select><option>模拟交易单元</option></select></label>${b('查询','query')}${b('导出','export')}</div>`;
    if(page==='orders'||page==='trades'){
      const order=page==='orders',list=order?m.human_orders.slice().reverse():m.recent_trades.slice().reverse();
      const headers=order?['序号','交易日期','时段','交易方向','委托电量(MWh)','委托价格(元/MWh)','剩余电量(MWh)','状态','操作']:['序号','交易日期','时段','买方','卖方','成交电量(MWh)','成交价格(元/MWh)'];
      el.innerHTML=`${filter}<div class="ref-scroll"><table class="ref-table"><thead><tr>${headers.map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${list.length?list.map((o,i)=>order?`<tr><td>${i+1}</td><td>${o.delivery_day}</td><td>${slot(o.period)}</td><td>${o.side==='buy'?'买入':'卖出'}</td><td>${n(o.quantity_mwh)}</td><td>${n(o.price*1000)}</td><td>${n(o.remaining_mwh)}</td><td>${o.status}</td><td>${o.status==='open'?`<button class="ref-link" data-cancel="${o.id}">撤单</button>`:'-'}</td></tr>`:`<tr><td>${i+1}</td><td>${o.delivery_day}</td><td>${slot(o.period)}</td><td>${o.buyer_id}</td><td>${o.seller_id}</td><td>${n(o.quantity_mwh)}</td><td>${n(o.price*1000)}</td></tr>`).join(''):`<tr><td colspan="${headers.length}">暂无查询结果</td></tr>`}</tbody></table></div>`;
    }else if(page==='results'){
      const held=m.positions_by_day?.[state.selectedDay]||[],base=m.base_contract_by_day?.[state.selectedDay]||[];
      el.innerHTML=`${filter}<div class="ref-scroll"><table class="ref-table"><thead><tr><th rowspan="2">时段</th><th colspan="3">集中竞价</th><th colspan="3">滚动撮合</th><th colspan="3">合计</th></tr><tr>${Array.from({length:3},()=>'<th>买入电量</th><th>卖出电量</th><th>持有电量</th>').join('')}</tr></thead><tbody>${rows24(h=>{const diff=Number(held[h]||0)-Number(base[h]||0);return `<tr><td>${slot(h)}</td><td>-</td><td>-</td><td>-</td><td>${n(Math.max(diff,0))}</td><td>${n(Math.max(-diff,0))}</td><td>${n(diff)}</td><td>${n(Math.max(diff,0))}</td><td>${n(Math.max(-diff,0))}</td><td>${n(held[h])}</td></tr>`;})}</tbody></table></div>`;
    }else if(page==='contracts'){
      const held=m.positions_by_day?.[state.selectedDay]||[];
      el.innerHTML=`${filter}<div class="ref-tabs"><button class="active" data-curve="volume">电量</button><button data-curve="price">加权均价</button></div><div class="ref-scroll"><table class="ref-table curve-table"><thead><tr><th>序号</th><th>交易单元名称</th><th>数据类型</th>${rows24(h=>`<th>${String(h).padStart(2,'0')}:00</th>`)}</tr></thead><tbody><tr><td>1</td><td>模拟交易单元</td><td id="curve-type">合同电量(MWh)</td>${rows24(h=>`<td data-hour="${h}">${n(held[h])}</td>`)}</tr></tbody></table></div>`;
    }else if(page==='settlement'){
      el.innerHTML=`<div class="ref-filter"><label>结算单类型 <select><option>日结算单</option><option>月结算单</option></select></label><label>日期 <input type="month" value="${m.trading_day.slice(0,7)}"></label><label>文件格式 <select><option>全部</option><option>网页</option></select></label>${b('查询','query')}${b('批量下载','export')}</div><div class="ref-operations">${b('按关键字批签','statement')}${b('查看结算明细','statement')}</div><div class="ref-scroll"><table class="ref-table"><thead><tr><th>序号</th><th>结算单名称</th><th>结算日期</th><th>结算电量(MWh)</th><th>结算金额(元)</th><th>状态</th><th>操作</th></tr></thead><tbody>${m.settlements.length?m.settlements.slice().reverse().map((s,i)=>`<tr><td>${i+1}</td><td>${s.delivery_day} 模拟日结算单</td><td>${s.delivery_day}</td><td>${n(s.actual_load_mwh)}</td><td>${n(s.total_yuan,2)}</td><td>待核对</td><td>${b('查看','statement')}</td></tr>`).join(''):'<tr><td colspan="7">交割后生成模拟结算单</td></tr>'}</tbody></table></div>`;
    }else if(page==='notices'){
      el.innerHTML=`${filter}<div class="ref-scroll"><table class="ref-table"><thead><tr><th>序号</th><th>交易名称</th><th>交易日期</th><th>交易方式</th><th>交易状态</th><th>操作</th></tr></thead><tbody><tr><td>1</td><td>${dateName(m.trading_day)}日滚动交易</td><td>${m.trading_day}</td><td>滚动撮合</td><td>进行中</td><td>${b('进入申报','fusion')}</td></tr></tbody></table></div>`;
    }
  }
  $('reference-page').addEventListener('click',async e=>{
    const curve=e.target.closest('[data-curve]');if(curve){$('reference-page').querySelectorAll('[data-curve]').forEach(x=>x.classList.toggle('active',x===curve));const prices=curve.dataset.curve==='price';$('curve-type').textContent=prices?'加权均价(元/MWh)':'合同电量(MWh)';$('reference-page').querySelectorAll('[data-hour]').forEach(cell=>cell.textContent=prices?n((state.match.rules.base_contract_price_yuan_per_kwh||0.28)*1000):n(state.match.positions_by_day?.[state.selectedDay]?.[Number(cell.dataset.hour)]));return;}
    const act=e.target.closest('[data-action]')?.dataset.action;
    if(act==='fusion')activate('fusion');
    if(act==='statement'){openModal('模拟结算单明细','statement');$('simulation-modal-content').append($('statement-summary').closest('.panel'));}
    if(act==='query'){const date=$('ref-date')?.value;if(date){state.selectedDay=date;render();}else renderPage();}
    if(act==='export')toast('查询结果显示在当前页面');
    const cancel=e.target.closest('[data-cancel]');if(cancel){const result=await action('cancel',{order_id:Number(cancel.dataset.cancel)});if(result)toast('委托已撤销');}
  });
})();
