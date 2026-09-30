// Visual shell for the training platform. Market actions remain in app.js.
(() => {
  const menu = document.querySelector('.system-sidebar');
  const sections = {
    home: {label: '首页'},
    fusion: {label: '融合交易申报', target: 'fusion-market-table'},
    orders: {label: '我的交易信息', target: 'my-orders'},
    trades: {label: '成交详情查询', target: 'trades-body'},
    contracts: {label: '中长期合同曲线', target: 'fusion-market-table'},
    settlement: {label: '仿真结算单查询', target: 'statement-summary'},
    production: {label: '生产与负荷调节', target: 'production-panel'},
    monthly: {label: '省级月度沙盘'},
  };
  let view = 'home';

  function setNav(name) {
    if (!sections[name]) return;
    view = name;
    menu.querySelectorAll('[data-view]').forEach(button => button.classList.toggle('active', button.dataset.view === name));
    document.getElementById('workspace-tab').textContent = sections[name].label;
    document.getElementById('workspace-breadcrumb').textContent = name === 'home' ? '当前位置： 首页' : `当前位置： 首页 / ${name === 'settlement' ? '我的结算' : name === 'monthly' || name === 'production' ? '训练功能' : '中长期交易'} / ${sections[name].label}`;
  }
  window.setSimulationNav = setNav;

  function activate(name) {
    const item = sections[name];
    if (!item) return;
    if (name === 'monthly') {
      showMonthly();
    } else if (name === 'home') {
      document.getElementById('setup-screen').hidden = false;
      document.getElementById('arena-screen').hidden = true;
      document.getElementById('monthly-screen').hidden = true;
    } else if (state.match) {
      showArena();
      render();
      requestAnimationFrame(() => document.getElementById(item.target)?.scrollIntoView({block: 'start', behavior: 'smooth'}));
    } else {
      document.getElementById('setup-screen').hidden = false;
      document.getElementById('arena-screen').hidden = true;
      document.getElementById('monthly-screen').hidden = true;
      toast('请先创建仿真比赛，再查看交易与结算页面');
      name = 'home';
    }
    setNav(name);
    window.scrollTo({top: name === 'fusion' ? 0 : window.scrollY, behavior: 'smooth'});
  }

  menu.addEventListener('click', event => {
    const button = event.target.closest('[data-view]');
    if (button) activate(button.dataset.view);
  });

  const clock = document.getElementById('system-clock');
  function updateClock() {
    clock.textContent = new Intl.DateTimeFormat('zh-CN', {dateStyle: 'short', timeStyle: 'medium'}).format(new Date());
  }
  updateClock(); setInterval(updateClock, 1000);

  function drawCalendar() {
    const input = document.getElementById('start-day');
    const date = new Date(`${input.value || '2026-09-29'}T12:00:00`);
    const year = date.getFullYear(), month = date.getMonth();
    document.getElementById('calendar-month').textContent = `${year} 年 ${month + 1} 月`;
    const start = (new Date(year, month, 1).getDay() + 6) % 7;
    const count = new Date(year, month + 1, 0).getDate();
    let html = ['一','二','三','四','五','六','日'].map(day => `<b class="calendar-weekday">${day}</b>`).join('');
    html += Array.from({length: start}, () => '<span class="calendar-empty"></span>').join('');
    for (let day = 1; day <= count; day++) {
      const value = `${year}-${String(month + 1).padStart(2,'0')}-${String(day).padStart(2,'0')}`;
      html += `<button type="button" class="calendar-day ${value === input.value ? 'selected' : ''}" data-date="${value}"><strong>${day}</strong><small>${new Date(year,month,day).getDay() === 0 || new Date(year,month,day).getDay() === 6 ? '休市观察' : '模拟交易'}</small></button>`;
    }
    document.getElementById('calendar-grid').innerHTML = html;
  }
  window.drawSimulationCalendar = drawCalendar;
  document.getElementById('calendar-grid').addEventListener('click', event => {
    const button = event.target.closest('[data-date]');
    if (!button) return;
    const input = document.getElementById('start-day');
    input.value = button.dataset.date;
    input.dispatchEvent(new Event('change', {bubbles: true}));
    drawCalendar();
  });
  document.getElementById('start-day').addEventListener('change', drawCalendar);
  setTimeout(drawCalendar, 0);

  window.renderSimulationMarket = function renderSimulationMarket() {
    const m = state.match;
    if (!m) return;
    const day = state.selectedDay;
    const positions = m.positions_by_day[day] || [];
    const baseline = m.base_contract_by_day?.[day] || [];
    const forecast = m.forecast_hourly_load_by_day?.[day] || [];
    const price = order => order ? (Number(order.price) * 1000).toFixed(2) : '—';
    const qty = order => order ? Number(order.remaining_mwh).toFixed(3) : '—';
    document.getElementById('market-period-body').innerHTML = Array.from({length: m.rules.periods_per_day}, (_, hour) => {
      const periodOrders = m.book.filter(order => order.delivery_day === day && order.period === hour && order.agent_id !== 'you');
      const buys = periodOrders.filter(order => order.side === 'buy').sort((a,b) => b.price-a.price);
      const sells = periodOrders.filter(order => order.side === 'sell').sort((a,b) => a.price-b.price);
      const held = Number(positions[hour] || 0), load = Number(forecast[hour] ?? m.forecast_hourly_load_mwh ?? 0);
      return `<tr class="${hour === state.selectedHour ? 'selected-row' : ''}" data-period="${hour}" tabindex="0" aria-label="选择 ${periodLabel(hour)}"><td><span class="period-tag">${periodLabel(hour)}</span></td><td class="bid-cell">${price(buys[0])}<small>${qty(buys[0])}</small></td><td class="bid-cell">${price(buys[1])}<small>${qty(buys[1])}</small></td><td class="ask-cell">${price(sells[0])}<small>${qty(sells[0])}</small></td><td class="ask-cell">${price(sells[1])}<small>${qty(sells[1])}</small></td><td>${Number(baseline[hour] || 0).toFixed(3)}</td><td>${held.toFixed(3)}</td><td>${Math.max(0, load * m.rules.max_user_contract_to_forecast_ratio - held).toFixed(3)}</td><td>${Math.max(0, held).toFixed(3)}</td></tr>`;
    }).join('');
  };
  document.getElementById('market-period-body').addEventListener('click', event => {
    const row = event.target.closest('[data-period]');
    if (!row) return;
    state.selectedHour = Number(row.dataset.period);
    render();
    document.querySelector('.book-panel').scrollIntoView({block:'nearest',behavior:'smooth'});
  });
  document.getElementById('market-period-body').addEventListener('keydown', event => {
    if (event.key === 'Enter' && event.target.matches('[data-period]')) event.target.click();
  });

  // Existing buttons keep their original actions; reflect the active section in the menu.
  document.getElementById('monthly-button').addEventListener('click', () => activate('monthly'));
  document.getElementById('new-match-button').addEventListener('click', () => setTimeout(() => activate('home'), 0));
})();
