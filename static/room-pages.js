/* Source-style workspaces sharing the room's authenticated simulation data. */
(() => {
  const pages = {
    fusion: ['融合交易', '连续竞价交易申报'],
    home: ['融合交易', '融合交易首页'],
    information: ['融合交易', '交易信息查询'],
    trades: ['融合交易', '成交信息查询'],
    results: ['融合交易', '融合交易结果查询'],
    announcements: ['中长期交易', '交易公告'],
    auction: ['中长期交易', '集中竞价'],
    auctionResults: ['中长期交易', '结果查询'],
    contracts: ['合同管理', '中长期合同曲线查询'],
    weighted: ['合同管理', '中长期合同曲线查询-加权均价'],
    settlement: ['结算管理', '结算单查询'],
    realtime: ['现货查询', '实时出清查询'],
    dayahead: ['现货查询', '日前出清查询'],
  };
  let current = 'fusion', filter = {}, shown = [], headers = [], auction = null, auctionLoading = false;
  const host = $('query-screen');
  const button = (id, text, primary = false) => `<button type="button" id="${id}" class="el-button el-button--${primary ? 'primary' : 'default'} el-button--medium">${text}</button>`;
  const hour = p => `${String(p).padStart(2, '0')}:00-${String(p + 1).padStart(2, '0')}:00`;
  const point = p => `${String(Math.floor(p / 4)).padStart(2, '0')}:${String(p % 4 * 15).padStart(2, '0')}`;
  const number = (v, digits = 3) => v == null ? '—' : fmt(v, digits);
  const settlementStatus=value=>({provisional:'暂计',final:'已最终结算',pending_reference:'待参考价结算',not_required:'无需调整',not_started:'尚未交割'})[value]||value||'状态待核实';
  const statementFinal=s=>s.settlement_status==='final'&&!Number(s.pending_reference_points||0);
  const amountLabel=s=>statementFinal(s)?'最终金额':Number(s.pending_reference_points||0)?'已知小计（回收未完整）':'当前暂计金额';
  const finalPoint=(s,r)=>statementFinal(s)&&!r.recovery_pending?Number(r.original_cash_yuan??r.total_yuan)+Number(r.settlement_adjustment_yuan||0):null;
  const contractPriceSource=value=>({initial_contract:'初始合同',opening_contract:'初始合同',opening_unsigned_forecast_synthetic:'已确认合成初始合同',trade:'成交合同',market_trade:'市场成交',own_contract:'本人合同价',reference:'合同参考价',missing:'缺少合同参考价',missing_reference:'缺少合同参考价'})[value]||value||'未提供';
  const name = () => state.room?.seats.find(s => s.id === state.room.own?.seat_id)?.name || '观察席位';
  function downloadFile(filename, content, type) {
    if(!state.session?.id||!state.room){notice('正在同步房间，请稍后导出。',true);return;}
    const url=URL.createObjectURL(new Blob([content],{type}));
    const link=document.createElement('a'); link.href=url;link.download=filename.replace(/(\.[^.]+)$/,(ext)=>`-${state.session.id}-${state.room.own?.seat_id||'public'}${ext}`);link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const nav = document.querySelector('.system-sidebar nav');
  nav.innerHTML = Object.entries(pages).map(([id, [group, title]], i, all) => `${i === 0 || all[i-1][1][0] !== group ? `<div class="nav-group">${group}</div>` : ''}<a href="#${id}" class="nav-item" data-page="${id}">${title}</a>`).join('') + '<div class="nav-group">训练世界</div><a id="nav-enterprise" class="nav-item" href="/enterprise">企业工作台与公开信息</a>';

  function go(id) {
    const preserveCurve=['contracts','weighted'].includes(current)&&['contracts','weighted'].includes(id);
    current = pages[id] ? id : 'fusion'; if(!preserveCurve)filter = {}; auction = null;
    closeFusionModal();
    $('room-screen').hidden = current !== 'fusion';
    host.hidden = current === 'fusion';
    $('delivery-tabs').hidden = current !== 'fusion';
    document.body.classList.toggle('query-view',current!=='fusion');
    document.querySelectorAll('[data-page]').forEach(a => a.classList.toggle('active', a.dataset.page === current));
    document.querySelector('.workspace-tab').textContent = pages[current][1];
    document.querySelector('.breadcrumb').textContent = `当前位置： 首页 / ${pages[current][0]} / ${pages[current][1]}`;
    document.title = `${pages[current][1]} · 电力交易仿真`;
    draw(true);
  }
  nav.addEventListener('click', e => { const a = e.target.closest('[data-page]'); if (a) { e.preventDefault(); location.hash = a.dataset.page; go(a.dataset.page); } });
  window.addEventListener('hashchange', () => { if (location.hash.slice(1) !== current) go(location.hash.slice(1)); });

  function table(cols, rows, empty = '暂无符合条件的数据', statementActions = false, pointDetail = false) {
    headers = cols; shown = rows;
    return `<p class="table-scroll-hint">${pointDetail?'<span class="point-desktop-hint">左右滑动查看完整逐点字段。</span><span class="point-mobile-hint">上下滚动查看完整逐点字段；每项数值旁标出对应时点。</span>':'左右滑动查看完整表格、状态和右侧操作。'}</p><div class="query-table-scroll"><table class="query-table${statementActions?' statement-list':''}"><thead><tr>${cols.map(c => `<th>${safe(c)}</th>`).join('')}${statementActions?'<th>操作</th>':''}</tr></thead><tbody>${rows.length ? rows.map((row, index) => `<tr>${row.map((c,column) => pointDetail ? `<td data-label="${safe(column?`${row[0]} · ${cols[column]}`:cols[column])}"><span class="point-value">${safe(c)}</span></td>` : `<td>${safe(c)}</td>`).join('')}${statementActions ? `<td><button class="query-link" data-statement="${index}">查看 / 下载</button></td>` : ''}</tr>`).join('') : `<tr><td colspan="${cols.length + (statementActions ? 1 : 0)}" class="query-empty">${safe(empty)}</td></tr>`}</tbody></table></div><div class="query-pagination">共 ${rows.length} 条　每页显示全部记录</div>`;
  }
  function frame(content, hint = '') {
    host.innerHTML = `<section class="query-panel"><div class="query-title">${pages[current][1]}</div><form id="query-filter" class="query-filter"><label>交易单元<input readonly value="${safe(name())}"></label><label>开始日期<input name="start" type="date" value="${safe(filter.start || '')}"></label><label>结束日期<input name="end" type="date" value="${safe(filter.end || '')}"></label><label>关键词<input name="keyword" placeholder="名称、编号或状态" value="${safe(filter.keyword || '')}"></label><button type="submit" class="el-button el-button--primary el-button--medium">查 询</button>${button('query-reset','重 置')}${button('query-export','导 出')}</form>${hint ? `<p class="query-note">${safe(hint)}</p>` : ''}<div id="query-results">${content}</div></section>`;
  }
  function matches(day, text = '') { return (!filter.start || day >= filter.start) && (!filter.end || day <= filter.end) && (!filter.keyword || String(text).includes(filter.keyword)); }
  function chart(rows, index, unit) {
    const values = rows.map(r => Number(String(r[index]).replaceAll(',', '')));
    if (!rows.length || !values.every(Number.isFinite)) return '';
    const low = Math.min(0, ...values), high = Math.max(1, ...values), range = high-low || 1;
    const coordinates = values.map((v,i) => `${55+i*900/Math.max(1,values.length-1)},${200-(v-low)/range*160}`).join(' ');
    return `<figure class="query-chart"><figcaption>${safe(unit)}</figcaption><svg viewBox="0 0 1000 245" role="img" aria-label="${safe(pages[current][1])}曲线"><path d="M55 25V200H955" fill="none" stroke="#dfe6ec"/><text x="0" y="35">${number(high,1)}</text><text x="0" y="200">${number(low,1)}</text><polyline points="${coordinates}" fill="none" stroke="#1890ff" stroke-width="2"/><text x="55" y="228">${safe(rows[0][0])}</text><text x="830" y="228">${safe(rows.at(-1)[0])}</text></svg></figure>`;
  }
  async function loadAuction() {
    if (auctionLoading || !state.session) return;
    auctionLoading = true;
    try { auction = await api(`/api/rooms/${state.session.id}/auction`); if (current === 'auction' || current === 'auctionResults') draw(true); }
    catch (e) { notice(e.message, true); } finally { auctionLoading = false; }
  }
  let auctionBusy=false;
  function auctionDayOpen(day){const room=state.room;return !!room&&!state.busy&&!auctionBusy&&!state.syncUnavailable&&!state.pendingAttempt&&marketState(room)==='open'&&day>=room.earliest_delivery&&day<=room.month_end;}
  function syncAuctionControls(){
    const form=$('auction-form'),open=auctionDayOpen(form?.elements.day?.value||state.selectedDay);
    if(form){const canEditDay=!!state.room?.own&&!state.busy&&!auctionBusy&&!state.syncUnavailable&&!state.pendingAttempt&&marketState(state.room)==='open';for(const node of form.querySelectorAll('input,select,button'))if(node.id!=='auction-template')node.disabled=node.name==='day'?!canEditDay:!open;
      let note=$('auction-window-status');if(!note){note=document.createElement('p');note.id='auction-window-status';note.className='query-note';note.setAttribute('role','status');form.prepend(note);}note.textContent=open?'当前交易窗口开放。':canEditDay?'所选交割日不可申报，请在下方选择合法交割日；草稿保留。':'当前交易窗口已关闭或正在同步，草稿保留；请等待合法窗口。';}
    for(const button of host.querySelectorAll('[data-auction-cancel]')){const order=auction?.orders?.find(o=>String(o.id)===button.dataset.auctionCancel);button.disabled=!auctionDayOpen(order?.delivery_day||button.dataset.auctionDay);}
  }
  function draw(rebuild = false) {
    syncAuctionControls();
    $('room-screen').hidden = current !== 'fusion';
    host.hidden = current === 'fusion';
    $('delivery-tabs').hidden = current !== 'fusion';
    if (current === 'fusion' || !state.room) return;
    if (!rebuild && current==='auction' && $('auction-form')) return;
    // Keep in-progress filters and auction inputs intact during the polling refresh.
    if (!rebuild && host.contains(document.activeElement) && document.activeElement.matches('input,select')) return;
    const room = state.room, data = room.query_data || {};
    const ownTrades = data.trades || [], orders = (room.own?.orders || []).filter(o=>o.market_type!=='auction');
    let cols = [], rows = [], content = '', hint = '';
    if (['home','announcements'].includes(current)) {
      cols = ['序号','交易名称','交易方式','申报开始日期','交割结束日期','状态'];
      rows = [[1, `${room.trading_day} 融合交易（仿真）`, '连续竞价', room.start_day, room.month_end, marketLabel(room)],[2, `${room.trading_day} 集中竞价（仿真）`, '集中竞价',room.start_day,room.month_end,marketLabel(room)]].filter(r => matches(r[3],r.join(' ')));
      const date=new Date(`${room.trading_day}T00:00:00Z`), first=new Date(Date.UTC(date.getUTCFullYear(),date.getUTCMonth(),1)), count=new Date(Date.UTC(date.getUTCFullYear(),date.getUTCMonth()+1,0)).getUTCDate();
      const calendar=current==='home'?`<div class="query-calendar">${['日','一','二','三','四','五','六'].map(d=>`<div>星期${d}</div>`).join('')}${'<div></div>'.repeat(first.getUTCDay())}${Array.from({length:count},(_,i)=>`<div class="${i+1===date.getUTCDate()?'today':''}">${i+1}${i+1===date.getUTCDate()?'<small>当前交易日</small>':''}</div>`).join('')}</div>`:'';
      if(current==='home') {cols=['序号','交易名称','交易类型','交易周期','标的开始日期','标的结束日期','交易流程','交易限额','准入名单'];rows=rows.map(r=>[r[0],r[1],r[2],'日交易',room.earliest_delivery||'—',room.month_end,r[5],`${room.own?room.own.actions_remaining:'—'}次剩余机会`,'房间已分配主体']);}
      else {cols=['序号','交易名称','交易方式','交易状态','交易发布','申报开始时间','申报截止时间','附件'];rows=rows.map(r=>[r[0],r[1],r[2],r[5],room.start_day,room.trading_day,'组织者出清 / 房间结束','训练规则公告']);}
      content = calendar + table(cols, rows) + `<div class="query-actions">${button('page-fusion','融合交易申报',true)}${button('auction-announcement','集中竞价公告',true)}${button('page-trades','成交查询')}</div>`;
      hint = '公告由本培训房间的交易日历生成；点击下方按钮进入对应交易。';
    } else if (current === 'information') {
      cols = ['申报编号','交易单元名称','交割日期','时段类型','交易方向','挂牌价格（元/MWh）','挂牌电量（MWh）','成交电量（MWh）','未成交电量（MWh）','申报状态','申报日期'];
      rows = orders.filter(o=>matches(o.delivery_day,`${o.id} ${name()} ${o.status}`)).map(o => [o.id,name(),o.delivery_day,hour(o.period),o.side==='buy'?'买入':'卖出',number(o.price*1000),number(o.quantity_mwh),number(o.quantity_mwh-o.remaining_mwh),number(o.status==='open'?o.remaining_mwh:0),o.status==='expired'?`已到期\n未执行 ${number(o.remaining_mwh)} MWh`:({open:'待成交',filled:'已成交',cancelled:'已撤销'})[o.status]||o.status,o.submitted_day]);
      hint = '挂牌量为原委托量，成交量为累计成交量；未成交电量仅指当前在途，到期或撤销后为0，不代表全部成交。到期未执行量见申报状态。';
      content = `<div class="order-information-table">${table(cols,rows)}</div>` + `<div class="query-actions">${button('my-orders','我的交易信息 / 撤销')}</div>`;
    } else if (current === 'results') {
      cols=['时段类型','标的日期范围','集中竞价持有量（MWh）','集中竞价买入量（MWh）','集中竞价卖出量（MWh）','滚动撮合买入量（MWh）','滚动撮合卖出量（MWh）','合计持有量（MWh）'];
      const byPeriod=Array.from({length:24},()=>({ab:0,as:0,cb:0,cs:0,q:0}));
      for(const c of data.contracts||[]) if(matches(c.delivery_day,name()))byPeriod[c.period].q+=c.quantity_mwh;
      for(const t of ownTrades)if(matches(t.delivery_day,name())){const p=byPeriod[t.period],buy=t.buyer_id===room.own?.seat_id;p[`${t.market_type==='auction'?'a':'c'}${buy?'b':'s'}`]+=t.quantity_mwh;}
      rows=room.own?byPeriod.map((p,i)=>[hour(i),`${filter.start||room.start_day} ~ ${filter.end||room.month_end}`,number(p.ab-p.as,6),number(p.ab,6),number(p.as,6),number(p.cb,6),number(p.cs,6),number(p.q,6)]):[];
      content=table(cols,rows);
    } else if (current === 'trades') {
      cols = ['成交编号','交易名称','交割日期','时段类型','买方主体','卖方主体','成交电量（MWh）','成交价格（元/MWh）','成交金额（元）'];
      rows = ownTrades.filter(t=>matches(t.delivery_day,`${t.id} ${t.buyer_id} ${t.seller_id}`)).map(t=>[t.id,t.market_type==='auction'?'集中竞价（仿真）':'融合交易（仿真）',t.delivery_day,hour(t.period),room.seats.find(s=>s.id===t.buyer_id)?.name||t.buyer_id,room.seats.find(s=>s.id===t.seller_id)?.name||t.seller_id,number(t.quantity_mwh),number(t.price*1000),number(t.quantity_mwh*t.price*1000,2)]);
      content = table(cols,rows,room.own?'当前主体尚无成交记录':'观察席位无个人成交；请使用成员账号查询');
    } else if (['contracts','weighted'].includes(current)) {
      const grouped = new Map();
      for (const c of data.contracts || []) { if (!matches(c.delivery_day,name())) continue; const key=`${c.delivery_day}|${c.period}`, g=grouped.get(key)||{day:c.delivery_day,period:c.period,q:0,v:0}; g.q+=c.quantity_mwh; g.v+=c.contract_value_yuan ?? c.quantity_mwh*(c.price_yuan_per_mwh||0); grouped.set(key,g); }
      cols = ['交割日期','时段类型','交易单元名称','合同电量（MWh）','加权均价（元/MWh）','合同金额（元）'];
      rows = [...grouped.values()].map(g=>[g.day,hour(g.period),name(),number(g.q),g.q?number(g.v/g.q):'—',number(g.v,2)]);
      const points=Number(filter.points)||24, days=[...new Set([...grouped.values()].map(g=>g.day))];
      cols=['序号','运行日期','交易单元名称',...Array.from({length:points},(_,i)=>`${i+1}点`)];
      rows=days.map((day,i)=>[i+1,day,name(),...Array.from({length:points},(_,p)=>{const g=grouped.get(`${day}|${Math.floor(p*24/points)}`);return current==='weighted'?(g?.q?number(g.v/g.q,6):'—'):number(g?g.q*24/points:0,6);})]);
      content = `<div class="query-tabs">${button('page-contracts','电 量')}${button('page-weighted','加权均价')}<label>电力点数 <select id="curve-points"><option value="24" ${points===24?'selected':''}>24点</option><option value="96" ${points===96?'selected':''}>96点</option></select></label></div>${table(cols,rows)}`;
      hint = '包含训练初始合同和已成交合同，按交割日及时段汇总；均价按合同金额 / 净合同电量计算，净量为零时不显示均价。合同电量与加权均价显示6位小数。';
    } else if (current === 'settlement') {
      cols = ['序号','结算单名称','主体类型','结算单详情','发布时间','确认时间','状态','争议内容','争议回复'];
      const settlements=(data.settlements || []).filter(s=>matches(s.delivery_day,name()));
      rows = settlements.map((s,i)=>[i+1,`${s.delivery_day} ${name()} 仿真结算单`,({generator:'发电企业',industrial:'电力用户',retailer:'售电公司',vpp:'虚拟电厂'})[room.own?.kind]||'市场主体',`${settlementStatus(s.settlement_status)}；暂计 ${number(s.original_total_yuan??s.total_yuan,2)} 元；月末调整 ${number(s.monthly_adjustment_yuan??0,2)} 元；${amountLabel(s)} ${number(Number(s.original_total_yuan??s.total_yuan)+Number(s.monthly_adjustment_yuan||0),2)} 元；${Number(s.pending_reference_points||0)?`${s.pending_reference_points} 点待参考价结算`:'参考价样本齐备'}`,s.delivery_day,'—',settlementStatus(s.settlement_status),'—','—']);
      content=table(cols,rows,'交割后生成结算单；未交割日期尚无结算单',true);
      hint = `结算口径：${room.spot_settlement_mode==='volume_difference'?'实时量差结算训练':'价差结算示例'}。逐点保留暂计原账；参考样本齐备后月末追加调整，点击查看明细可复核原金额、调整、最终金额与参考价来源。`;
    } else if (['realtime','dayahead'].includes(current)) {
      const prices = current==='realtime' ? data.realtime || [] : data.day_ahead || [];
      cols=['交割日期','时点','出清价格（元/MWh）','发布口径'];
      rows=prices.flatMap(d=>matches(d.day,d.day)?d.prices.map((p,i)=>[d.day,point(i),number(p*1000),d.forecast?'日前预测（仿真）':'已发布实时出清（仿真）']):[]);
      content=chart(rows.map(r=>[`${r[0]} ${r[1]}`,r[2]]),1,'元/MWh')+table(cols,rows,room.started?'所选日期尚未发布价格':'房间开赛后发布价格');
      hint=current==='realtime'?'15分钟粒度；仅查询已经推进并公开的实时价格点。':'先行版：当前引擎提供日前预测训练曲线，页面明确显示预测口径；后续按你提供的样本校正布局。';
    } else if (['auction','auctionResults'].includes(current)) {
      if (!auction) { loadAuction(); frame('<p class="query-empty">正在读取集中竞价…</p>'); return; }
      hint=(auction.rule_label || '集中竞价仿真训练')+'；申报后等待组织者统一出清，不按连续盘口立即成交。';
      if(current==='auctionResults') {
        cols=['交割日期','时段类型','统一出清价格（元/MWh）','成交电量（MWh）'];
        rows=(auction.results||[]).filter(r=>matches(r.delivery_day,r.delivery_day)).map(r=>[r.delivery_day,hour(r.period),r.price==null?'—':number(r.price*1000),number(r.quantity_mwh)]);
        content=table(cols,rows,'尚无集中竞价出清结果');
      } else {
        cols=['申报编号','交割日期','时段类型','方向','申报电量（MWh）','报价（元/MWh）','状态'];
        rows=(auction.orders||[]).filter(o=>matches(o.delivery_day,`${o.id} ${o.status}`)).map(o=>[o.id,o.delivery_day,hour(o.period),o.side==='buy'?'买入':'卖出',number(o.quantity_mwh),number(o.price*1000),o.status]);
        const form=room.own?`<form id="auction-form" class="auction-form"><div class="query-filter"><label>交割日<input name="day" type="date" min="${room.earliest_delivery||room.month_end}" max="${room.month_end}" value="${state.selectedDay}" required></label><label>方向<select name="side">${['buy','sell'].filter(s=>room.own.side==='both'||s===room.own.side).map(s=>`<option value="${s}">${s==='buy'?'买入':'卖出'}</option>`).join('')}</select></label><button class="el-button el-button--primary el-button--medium" type="submit" ${!room.started||room.finished?'disabled':''}>申 报</button>${button('auction-template','导出模板')}${button('auction-import','导入CSV')}${button('auction-init','申报初始化')}<input id="auction-file" type="file" accept=".csv" hidden></div><p class="query-note">选择1–24个时段，整批申报消耗1次机会。已报内容请先按时段撤销，再重新申报。</p><p class="table-scroll-hint">左右滑动查看完整表格、状态和右侧操作。</p><div class="query-table-scroll"><table class="query-table auction-entry"><thead><tr><th>选择</th><th>序号</th><th>交易单元名称</th><th>交易时间段</th><th>分时段编号</th><th>时段范围</th><th>阶梯段</th><th>电量（MWh）</th><th>电价（元/MWh）</th><th>申报状态</th></tr></thead><tbody>${Array.from({length:24},(_,p)=>`<tr data-auction-period="${p}"><td><input type="checkbox" name="pick" value="${p}" aria-label="选择${p}时段"></td><td>${p+1}</td><td>${safe(name())}</td><td>单日小时段</td><td>${p+1}</td><td>${hour(p)}</td><td>1</td><td><input class="auction-quantity" type="number" min="0.001" step="0.001" aria-label="${p}时段申报电量"></td><td><input class="auction-price" type="number" min="0.001" step="0.001" aria-label="${p}时段申报价"></td><td>待申报</td></tr>`).join('')}</tbody></table></div></form>`:'<p class="query-note">观察席位可查询全场申报。竞价出清由管理后台执行。</p>';
        content = form + '<h3>已申报记录</h3>' + table(cols,rows) + `<div class="auction-cancels">${(auction.orders||[]).filter(o=>o.status==='open' && room.own).map(o=>`<button class="query-link" data-auction-cancel="${o.id}" data-auction-day="${safe(o.delivery_day)}">撤销 ${safe(o.id)} · ${safe(o.delivery_day)} ${hour(o.period)}</button>`).join('')}</div>`;
      }
    }
    if (rebuild || !$('query-results')) frame(content,hint);
    else { const scrolls=[...host.querySelectorAll('.query-table-scroll')].map(n=>({top:n.scrollTop,left:n.scrollLeft}));$('query-results').innerHTML=content;host.querySelectorAll('.query-table-scroll').forEach((n,i)=>{n.scrollTop=scrolls[i]?.top||0;n.scrollLeft=scrolls[i]?.left||0;});const note=host.querySelector('.query-note'); if(note) note.textContent=hint; }
    syncAuctionControls();
  }
  host.addEventListener('submit',async e=>{
    e.preventDefault(); const values=Object.fromEntries(new FormData(e.target));
    if(e.target.id==='query-filter') { if(values.start&&values.end&&values.start>values.end) { notice('开始日期不能晚于结束日期',true); return; } filter={...filter,...values}; draw(true); }
    if(e.target.id==='auction-form') { if(!auctionDayOpen(values.day)){notice('当前竞价窗口未开放，请等待合法窗口。',true);return;}const selected=[...e.target.querySelectorAll('[data-auction-period]')].filter(r=>r.querySelector('[name=pick]').checked);if(!selected.length){notice('请选择申报时段',true);return;}const orders=selected.map(r=>({delivery_day:values.day,period:Number(r.dataset.auctionPeriod),side:values.side,price:Number(r.querySelector('.auction-price').value)/1000,quantity_mwh:Number(r.querySelector('.auction-quantity').value)}));if(orders.some(o=>!Number.isFinite(o.price)||o.price<=0||!Number.isFinite(o.quantity_mwh)||o.quantity_mwh<=0)){notice('请填写所选时段的有效电量和价格',true);return;}const submit=e.target.querySelector('[type=submit]'); submit.disabled=true;auctionBusy=true;syncAuctionControls(); try { if(!(await act('auction-submit',{orders})))return; notice(`集中竞价已申报${orders.length}个时段，消耗1次机会`); auction=null;await loadAuction(); await refresh(); } catch(err) { notice(err.message,true); } finally {auctionBusy=false;syncAuctionControls(); } }
  });
  host.addEventListener('click', async e=>{
    const target=e.target.closest('button'); if(!target)return;
    if(target.id.startsWith('page-')) { location.hash=target.id.slice(5); go(target.id.slice(5)); }
    if(target.id==='my-orders')openMyTrades();
    if(target.id==='auction-announcement')showFusionModal('集中竞价 · 交易公告',`<div class="query-detail"><h3>基本信息</h3>交易名称：${safe(state.room.trading_day)} 集中竞价（仿真）<br>交易主体：培训房间已分配主体<br>交易方式：集中申报、由组织者统一出清<br>执行日期：${safe(state.room.earliest_delivery||'无')} 至 ${safe(state.room.month_end)}<br>分时段：每日24个小时段<br>其他事宜：与融合交易共用申报机会和电量约束，未出清申报不会立即成交。<div class="modal-actions"><button id="enter-auction" class="primary">进入申报</button><button data-modal-close>关闭</button></div></div>`);
    if(target.id==='auction-announcement')$('enter-auction').onclick=()=>{location.hash='auction';go('auction');};
    if(target.id==='query-reset'){filter={};draw(true);}
    if(target.id==='auction-init'&&auctionDayOpen($('auction-form')?.elements.day?.value)){$('auction-form').reset();syncAuctionControls();}
    if(target.id==='auction-template')downloadFile('集中竞价模板.csv','\ufeff时段,电量MWh,价格元每MWh\r\n'+Array.from({length:24},(_,p)=>`${p},,`).join('\r\n'),'text/csv;charset=utf-8');
    if(target.id==='auction-import'&&auctionDayOpen($('auction-form')?.elements.day?.value))$('auction-file').click();
    if(target.id==='query-export'){const csv='\ufeff'+[headers,...shown].map(r=>r.map(v=>'"'+String(v??'').replaceAll('"','""')+'"').join(',')).join('\r\n');downloadFile(`${pages[current][1]}.csv`,csv,'text/csv;charset=utf-8');}
    if(target.dataset.auctionCancel){const order=auction?.orders?.find(o=>String(o.id)===target.dataset.auctionCancel);if(!auctionDayOpen(order?.delivery_day||target.dataset.auctionDay)){notice('当前撤销窗口未开放。',true);return;}auctionBusy=true;syncAuctionControls();try { await api(`/api/rooms/${state.session.id}/auction-cancel`,{order_ids:[Number(target.dataset.auctionCancel)]}); notice('竞价申报已撤销'); auction=null;await refresh();await loadAuction(); }catch(err){notice(err.message,true);}finally{auctionBusy=false;syncAuctionControls();} }
    if(target.dataset.statement){
      const s=(state.room.query_data?.settlements||[]).filter(s=>matches(s.delivery_day,name()))[Number(target.dataset.statement)]; if(!s)return;
      const savedHeaders=headers,savedRows=shown;
      showFusionModal(`${s.delivery_day} 结算单明细`, `<div class="statement-detail"><p class="query-note">${settlementStatus(s.settlement_status)}；原账 ${number(s.original_total_yuan??s.total_yuan,2)} 元 + 月末调整 ${number(s.monthly_adjustment_yuan??0,2)} 元 = ${amountLabel(s)} ${number(Number(s.original_total_yuan??s.total_yuan)+Number(s.monthly_adjustment_yuan||0),2)} 元　${Number(s.pending_reference_points||0)?`${s.pending_reference_points} 点缺少参考样本，回收暂未完整确认`:`回收费用 ${number(s.recovery_charge_yuan,2)} 元`}</p><p class="query-note">金额展示各自四舍五入，汇总先累加原始逐点金额再舍入，不能用已显示的日金额代替精确账本。逐点保留原账与调整。封账并补齐参考价后才确认最终金额；合同参考价和来源可追溯。待样本点的回收费用显示“待结算”，不按零视为完整回收。</p><details class="statement-points"><summary>完整逐点明细（${(s.point_rows||[]).length} 条）</summary>${table(['时点','状态','表计电量（MWh）','现货价（元/MWh）','净合同电量（MWh）','合同参考价（元/kWh）','参考价来源','现货电费（元）','合同结算项（元）','回收费（元）','原账（元）','调整（元）','最终（元）'],(s.point_rows||[]).map(r=>[point(r.point),settlementStatus(r.settlement_status),number(r.meter_mwh,6),number(Number(r.spot_price_yuan_per_kwh)*1000,3),number(r.net_contract_mwh,6),number(r.contract_price_yuan_per_kwh,6),contractPriceSource(r.contract_price_source),number(r.spot_energy_yuan,4),number(r.contract_adjustment_yuan,4),r.recovery_pending?'待结算':number(r.recovery_charge_yuan,4),number(r.original_cash_yuan??r.total_yuan,4),number(r.settlement_adjustment_yuan??0,4),number(finalPoint(s,r),4)]),undefined,false,true)}</details><div class="modal-actions">${button('statement-export','导出CSV')}${button('statement-json','导出JSON')}<button data-modal-close>关闭</button></div></div>`,true);
      const exportRows=(s.point_rows||[]).map(r=>({point:r.point,status:r.settlement_status,meter_mwh:r.meter_mwh,spot_price_yuan_per_mwh:Number(r.spot_price_yuan_per_kwh)*1000,net_contract_mwh:r.net_contract_mwh,contract_price_yuan_per_kwh:r.contract_price_yuan_per_kwh,contract_price_source:r.contract_price_source,spot_energy_yuan:r.spot_energy_yuan,contract_adjustment_yuan:r.contract_adjustment_yuan,recovery_charge_yuan:r.recovery_pending?null:r.recovery_charge_yuan,recovery_pending:!!r.recovery_pending,original_cash_yuan:r.original_cash_yuan??r.total_yuan,settlement_adjustment_yuan:r.settlement_adjustment_yuan??0,known_cash_yuan:Number(r.original_cash_yuan??r.total_yuan)+Number(r.settlement_adjustment_yuan||0),final_cash_yuan:finalPoint(s,r),reference_scope:r.reference_scope,as_of_trade_count:r.as_of_trade_count}));
      $('statement-export').onclick=()=>{const cols=['时点','结算状态','表计电量MWh','现货价元/MWh','净合同电量MWh','合同参考价元/kWh','参考价来源','现货电费元','合同结算项元','回收费用元','回收待结算','原账元','月末调整元','最终金额元','参考范围','样本点数'];const rows=exportRows.map(r=>[point(r.point),settlementStatus(r.status),r.meter_mwh,r.spot_price_yuan_per_mwh,r.net_contract_mwh,r.contract_price_yuan_per_kwh,contractPriceSource(r.contract_price_source),r.spot_energy_yuan,r.contract_adjustment_yuan,r.recovery_charge_yuan??'',r.recovery_pending?'是':'否',r.original_cash_yuan,r.settlement_adjustment_yuan,r.final_cash_yuan,r.reference_scope??'',r.as_of_trade_count??'']);downloadFile(`结算明细-${s.delivery_day}.csv`,'\ufeff'+[cols,...rows].map(row=>row.map(v=>'"'+String(v??'').replaceAll('"','""')+'"').join(',')).join('\r\n'),'text/csv;charset=utf-8');};
      $('statement-json').onclick=()=>downloadFile(`结算明细-${s.delivery_day}.json`,JSON.stringify({room_id:state.session.id,actor_id:state.room.own?.seat_id,delivery_day:s.delivery_day,status:s.settlement_status,original_total_yuan:s.original_total_yuan??s.total_yuan,monthly_adjustment_yuan:s.monthly_adjustment_yuan??0,known_total_yuan:Number(s.original_total_yuan??s.total_yuan)+Number(s.monthly_adjustment_yuan||0),final_total_yuan:statementFinal(s)?Number(s.original_total_yuan??s.total_yuan)+Number(s.monthly_adjustment_yuan||0):null,pending_reference_points:s.pending_reference_points??0,point_rows:exportRows},null,2),'application/json;charset=utf-8');
      headers=savedHeaders;shown=savedRows;
    }
  });
  host.addEventListener('change',async e=>{
    if(e.target.closest('#auction-form')&&e.target.name==='day'){syncAuctionControls();return;}
    if(e.target.id==='curve-points'){filter.points=e.target.value;draw(true);}
    if(e.target.id==='auction-file'){if(!auctionDayOpen($('auction-form')?.elements.day?.value))return;const file=e.target.files[0];if(!file)return;const rows=(await file.text()).replace(/^\uFEFF/,'').trim().split(/\r?\n/).slice(1).map(r=>r.split(',')).filter(r=>r[1]||r[2]);if(!rows.length||rows.length>24||new Set(rows.map(r=>r[0])).size!==rows.length||rows.some(([p,q,v])=>!/^\d+$/.test(p)||Number(p)>23||!Number.isFinite(Number(q))||Number(q)<=0||!Number.isFinite(Number(v))||Number(v)<=0)){notice('CSV无效，请按模板填写0–23时段、电量和价格',true);return;}for(const[p,q,v]of rows){const row=host.querySelector(`[data-auction-period="${Number(p)}"]`);row.querySelector('[name=pick]').checked=true;row.querySelector('.auction-quantity').value=q;row.querySelector('.auction-price').value=v;}notice(`已导入${rows.length}个时段，点击申报提交`);}
  });
  window.renderRoomPage = () => draw();
  go(location.hash.slice(1));
})();
