/* Source-style workspaces sharing the room's authenticated simulation data. */
(() => {
  const pages = {
    fusion: ['融合交易', '滚动撮合交易申报'],
    home: ['首页', '首页'],
    profile: ['个人中心','个人主页'],
    information: ['融合交易', '交易信息查询'],
    trades: ['融合交易', '成交信息查询'],
    results: ['融合交易', '融合交易结果查询'],
    announcements: ['中长期交易', '连续竞价交易公告'],
    auction: ['中长期交易', '集中竞价'],
    auctionResults: ['中长期交易', '结果查询'],
    contracts: ['中长期交易', '中长期合同曲线数据查询'],
    weighted: ['中长期交易', '中长期合同曲线数据查询'],
    settlement: ['我的结算', '结算单确认'],
    realtime: ['省内现货交易', '实时出清总量及均价'],
    dayahead: ['省内现货交易', '日前出清总量及均价'],
    realtimeRatio: ['省内现货交易', '实时供需比'],
    dayaheadRatio: ['省内现货交易', '日前供需比'],
  };
  let current = 'home', filter = {}, shown = [], headers = [], auction = null, auctionLoading = false;
  let publicData=null,publicLoading=false,publicError='',publicKey='',publicRetryAt=0;
  let lastResultContent=null;
  const spotPages=['realtime','dayahead','realtimeRatio','dayaheadRatio'];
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
  const navTree=[
    {id:'home',title:'首页'},
    {title:'省内现货交易',children:[{id:'realtimeRatio',title:'实时供需比（新）'},{id:'dayahead',title:'日前出清总量及均价（新）'},{id:'realtime',title:'实时出清总量及均价（新）'}]},
    {title:'中长期交易',children:[
      {title:'融合交易',children:[{id:'announcements',title:'连续竞价交易公告'},{id:'fusion',title:'滚动撮合交易申报'},{id:'trades',title:'成交详情查询'},{id:'results',title:'连续竞价结果查询'}]},
      {id:'contracts',title:'中长期合同曲线数据查询'}
    ]},
    {title:'我的结算',children:[{id:'settlement',title:'结算单确认'}]}
  ];
  function renderNav(nodes,level=0){return nodes.map(node=>node.children?`<details class="source-nav-group" data-level="${level}" open><summary style="padding-left:${12+level*18}px">${safe(node.title)}</summary>${renderNav(node.children,level+1)}</details>`:`<a href="#${node.id}" class="nav-item" data-page="${node.id}" data-level="${level}" style="padding-left:${32+level*18}px">${safe(node.title)}</a>`).join('');}
  nav.innerHTML=renderNav(navTree);


  function go(id) {
    const preserveCurve=['contracts','weighted'].includes(current)&&['contracts','weighted'].includes(id);
    current = pages[id] && !['dayaheadRatio','auction','auctionResults'].includes(id) ? id : 'home'; if(!preserveCurve)filter = {}; auction = null;
    closeFusionModal();
    $('account-menu').open=false;
    $('room-screen').hidden = current !== 'fusion';
    host.hidden = current === 'fusion';
    $('delivery-tabs').hidden = current !== 'fusion';
    document.body.classList.toggle('query-view',current!=='fusion');
    document.querySelectorAll('[data-page]').forEach(a => {const selected=a.dataset.page===current;a.classList.toggle('active',selected);if(selected){let parent=a.parentElement;while(parent&&parent!==nav){if(parent.tagName==='DETAILS')parent.open=true;parent=parent.parentElement;}}});
    document.querySelector('.workspace-tab').textContent = pages[current][1];
    document.querySelector('.breadcrumb').textContent = current==='home'?'当前位置： 首页':`当前位置： 首页 / ${['fusion','announcements','trades','results','information'].includes(current)?'中长期交易 / 融合交易':pages[current][0]} / ${pages[current][1]}`;
    document.querySelector('.workspace-tab').hidden=current==='home';
    document.querySelector('.workspace-home').classList.toggle('active',current==='home');
    document.title = `${pages[current][1]} · 电力交易仿真`;
    draw(true);
    if(!preserveCurve){const shell=document.querySelector('.shell');shell.scrollTop=0;shell.scrollLeft=0;}
  }
  nav.addEventListener('click', e => { const a = e.target.closest('[data-page]'); if (a) { e.preventDefault(); location.hash = a.dataset.page; go(a.dataset.page); } });
  window.addEventListener('hashchange', () => { if (location.hash.slice(1) !== current) go(location.hash.slice(1)); });

  function table(cols, rows, empty = '暂无符合条件的数据', statementActions = false, pointDetail = false) {
    headers = cols; shown = rows;
    return `<p class="table-scroll-hint">${pointDetail?'<span class="point-desktop-hint">左右滑动查看完整逐点字段。</span><span class="point-mobile-hint">上下滚动查看完整逐点字段；每项数值旁标出对应时点。</span>':'左右滑动查看完整表格、状态和右侧操作。'}</p><div class="query-table-scroll"><table class="query-table${statementActions?' statement-list':''}"><thead><tr>${cols.map(c => `<th>${safe(c)}</th>`).join('')}${statementActions?'<th>操作</th>':''}</tr></thead><tbody>${rows.length ? rows.map((row, index) => `<tr>${row.map((c,column) => pointDetail ? `<td data-label="${safe(column?`${row[0]} · ${cols[column]}`:cols[column])}"><span class="point-value">${safe(c)}</span></td>` : `<td>${safe(c)}</td>`).join('')}${statementActions ? `<td><button class="query-link" data-statement="${index}">查看 / 下载</button></td>` : ''}</tr>`).join('') : `<tr><td colspan="${cols.length + (statementActions ? 1 : 0)}" class="query-empty">${safe(empty)}</td></tr>`}</tbody></table></div><div class="query-pagination">共 ${rows.length} 条　每页显示全部记录</div>`;
  }
  const validDate=value=>!value||(/^\d{4}-\d{2}-\d{2}$/.test(value)&&Number.isFinite(Date.parse(`${value}T00:00:00Z`))&&new Date(`${value}T00:00:00Z`).toISOString().slice(0,10)===value);
  function sourceDate(name,value){return `<span class="source-date-field"><button type="button" class="source-date-open source-icon" aria-label="选择日期">&#xe78e;</button><input class="source-date-text" name="${name}" type="text" autocomplete="off" placeholder="选择日期" aria-label="${name==='start'?'开始日期':name==='end'?'结束日期':'日期'}" value="${safe(value)}" maxlength="10"><input class="source-date-native" type="date" tabindex="-1" aria-hidden="true" value="${safe(value)}"></span>`;}
  function frame(content,hint=''){
    const curve=['contracts','weighted'].includes(current),spot=spotPages.includes(current),bill=current==='settlement';
    const start=filter.start||state.room?.start_day||'',end=filter.end||state.room?.training_end_day||state.room?.month_end||'';
    let fields=`<label>交易单元<input readonly value="${safe(name())}"></label><label>开始日期${sourceDate('start',filter.start||'')}</label><label>结束日期${sourceDate('end',filter.end||'')}</label><label>关键词<input name="keyword" placeholder="名称、编号或状态" value="${safe(filter.keyword||'')}"></label><button type="submit" class="el-button el-button--primary el-button--medium">查 询</button>${button('query-reset','重 置')}${button('query-export','下载Excel')}<details class="advanced-export"><summary>高级格式</summary>${button('query-export-csv','CSV')}</details>`;
    if(curve)fields=`<label>开始日期${sourceDate('start',start)}</label><label>结束日期${sourceDate('end',end)}</label><label>电力点数：<select name="points" id="curve-points"><option value="96" ${(Number(filter.points)||96)===96?'selected':''}>96点</option><option value="24" ${Number(filter.points)===24?'selected':''}>24点</option></select></label><div class="source-filter-actions"><button type="submit" class="el-button el-button--primary el-button--medium">查 询</button>${button('query-export','下载Excel',true)}<details class="advanced-export"><summary>高级格式</summary>${button('query-export-csv','CSV')}</details></div>`;
    if(spot)fields=`<label>日期：${sourceDate('date',filter.date||defaultSpotDay())}</label><button type="submit" class="el-button el-button--primary el-button--medium">查 询</button>${current.endsWith('Ratio')?'':'<strong class="spot-unit">单位：MW</strong>'}`;
    if(bill)fields=`<label><span class="required-mark">*</span>结算单类型<select name="kind"><option>${state.room?.own?.kind==='generator'?'发电侧':'用户侧'}日清分核对单</option></select></label><label><span class="required-mark">*</span>日期${sourceDate('date',filter.date||'')}</label><div class="source-filter-actions"><label>文件格式<select id="bill-format"><option value="xlsx">Excel 工作簿</option><option value="pdf">PDF / 打印</option><option value="docx">Word 报告</option></select></label><button type="submit" class="el-button el-button--primary el-button--medium">查 询</button>${button('bill-batch-download','批量下载')}<button type="button" class="el-button el-button--default el-button--medium" disabled title="模拟训练不提供真实数字签章">按关键字批签</button><button type="button" class="el-button el-button--primary el-button--medium" disabled title="模拟训练不连接真实CA">按关键字批签（国网CA）</button></div>`;
    if(['home','profile','announcements'].includes(current))fields='';
    host.innerHTML=`<section class="query-panel ${spot?'source-spot-page':''} ${current==='announcements'?'source-announcements-page':''}">${fields?`<form id="query-filter" class="query-filter ${spot?'source-spot-filter':''}">${fields}</form>`:''}<div id="query-results">${content}</div>${hint?`<p class="query-note source-data-note">${safe(hint)}</p>`:''}</section>`;
  }
  function defaultSpotDay(){const list=current.startsWith('dayahead')?state.room?.query_data?.day_ahead:state.room?.query_data?.realtime;return list?.at(-1)?.day||state.room?.trading_day||'';}
  async function loadPublicData(){
    if(publicLoading||!state.session||Date.now()<publicRetryAt)return;
    const roomId=state.session.id,key=`${roomId}:${state.room?.trading_day}:${state.room?.current_point}`;
    if(key===publicKey)return;
    publicLoading=true;
    try{
      const result=await api(`/api/world?view=public&room_id=${encodeURIComponent(roomId)}`,undefined,sessionStorage.getItem('arena-management-token'));
      if(roomId!==state.session?.id)return;
      if(result.room?.id!==roomId)throw new Error('公开数据房间不匹配');
      publicData=result;publicKey=key;publicError='';publicRetryAt=0;
    }catch(e){if(roomId===state.session?.id){publicError=e.message;publicRetryAt=Date.now()+3000;}}
    finally{publicLoading=false;if(spotPages.includes(current))draw();}
  }
  function sourceChart(series,title,ratio=false){
    const available=series.flatMap(s=>s.values.filter(Number.isFinite)),top=ratio?Math.max(2,Math.ceil(Math.max(0,...available)*2)/2):Math.max(1,Math.ceil(Math.max(0,...available)/1000)*1000);
    const bottom=Math.min(0,Math.floor(Math.min(0,...available)/(ratio?0.5:1000))*(ratio?0.5:1000)),range=top-bottom;
    const W=Math.max(800,host.clientWidth-90),H=556,L=Math.round(W*.1),R=Math.round(W*.9),T=40,B=496;
    const axis=Array.from({length:6},(_,i)=>{const y=T+(B-T)*i/5;return `<path d="M${L} ${y}H${R}" stroke="#ccc"/><text x="${L-8}" y="${y+4}" text-anchor="end">${fmt(bottom+range*(5-i)/5,ratio?1:0)}</text>`;}).join('');
    const lines=series.map(s=>{const points=s.values.map((v,i)=>Number.isFinite(v)?`${L+(R-L)*(i+1)/96},${B-(B-T)*(v-bottom)/range}`:null);let d='',last=false;points.forEach(p=>{if(p){d+=(last?' L':' M')+p;last=true;}else last=false;});return `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="1.5"/>${points.map((p,i)=>p?`<circle cx="${p.split(',')[0]}" cy="${p.split(',')[1]}" r="${ratio?3:2}" stroke="${s.color}" fill="${ratio?s.color:'#fff'}"><title>${safe(s.label)} ${point(i+1)}：${safe(s.values[i])}</title></circle>`:'').join('')}`;}).join('');
    const labels=Array.from({length:9},(_,i)=>`<text x="${L+(R-L)*i/8}" y="522" text-anchor="middle">${String(i*3).padStart(2,'0')}:00</text>`).join('');
    return `<section class="source-spot-chart"><h3>${safe(title)}</h3><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${safe(title)}，仅显示模型已发布数据">${axis}<path d="M${L} ${T}V${B}H${R}" stroke="#333" fill="none"/>${lines}${labels}${!available.length?`<text x="${W/2}" y="268" text-anchor="middle">暂无已发布数据</text>`:''}</svg><div class="source-chart-legend">${series.map(s=>`<span><i style="background:${s.color}"></i>${safe(s.label)}</span>`).join('')}</div></section>`;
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
  function personalProfile(){
    const room=state.room,own=room?.own,orders=own?.orders||[],data=room?.query_data||{},trades=data.trades||[],bills=data.settlements||[];
    const held=(data.contracts||[]).reduce((a,c)=>a+Number(c.quantity_mwh||0),0),known=bills.reduce((a,b)=>a+Number(b.original_total_yuan??b.total_yuan??0)+Number(b.monthly_adjustment_yuan||0),0);
    const sent=orders.reduce((a,o)=>a+Number(o.quantity_mwh||0),0),filled=orders.reduce((a,o)=>a+Math.max(0,Number(o.quantity_mwh||0)-Number(o.remaining_mwh||0)),0);
    const days=Math.max(1,Math.round((Date.parse(room.training_end_day||room.month_end)-Date.parse(room.start_day))/86400000)+1),elapsed=Math.max(0,(Date.parse(room.trading_day)-Date.parse(room.start_day))/86400000)+(Number(room.current_point)||0)/96;
    const used=Number(own?.actions_used||0),limit=used+Number(own?.actions_remaining||0),ratio=(a,b)=>b>0?Math.min(100,Math.max(0,a/b*100)):null;
    const metrics=[
      {label:'委托成交率',value:own?ratio(orders.filter(o=>o.status==='filled').length,orders.length):null,why:'全部成交委托数 / 本场委托数；不代表收益好坏'},
      {label:'电量成交率',value:own?ratio(filled,sent):null,why:'累计成交电量 / 累计申报电量；包括部分成交'},
      {label:'撤单占比',value:own?ratio(orders.filter(o=>o.status==='cancelled').length,orders.length):null,why:'已撤销委托数 / 本场委托数；高低没有统一优劣'},
      {label:'机会使用率',value:own?ratio(used,limit):null,why:'本月已用申报及撤销机会 / 本月总额度'},
      {label:'训练进度',value:ratio(room.finished?days:room.started?elapsed:0,days),why:'已推进训练时间 / 本场计划时间；不是个人出勤率'},
      {label:'最终结算占比',value:own?ratio(bills.filter(statementFinal).length,bills.length):null,why:'已最终结算且参考数据完整的日账单 / 已生成日账单；不是个人能力分'}
    ];
    const center=[210,175],radius=108,xy=(i,r)=>[center[0]+Math.sin(i*Math.PI/3)*r,center[1]-Math.cos(i*Math.PI/3)*r];
    const poly=r=>metrics.map((_,i)=>xy(i,r).join(',')).join(' ');
    const grid=[.25,.5,.75,1].map(v=>`<polygon points="${poly(radius*v)}" fill="none" stroke="#dfe6ee"/>`).join('');
    const axes=metrics.map((m,i)=>{const [x,y]=xy(i,radius),[tx,ty]=xy(i,radius+33);return `<path d="M210 175L${x} ${y}" stroke="#dfe6ee"/><text x="${tx}" y="${ty}" text-anchor="middle">${m.label}<tspan x="${tx}" dy="17">${m.value==null?'待形成':number(m.value,1)+'%'}</tspan></text>`;}).join('');
    const dots=metrics.map((m,i)=>{if(m.value==null)return '';const [x,y]=xy(i,radius*m.value/100);return `<circle cx="${x}" cy="${y}" r="4" fill="#287fba"><title>${safe(m.label)} ${number(m.value,1)}%</title></circle>`;}).join('');
    const shape=metrics.every(m=>m.value!=null)?`<polygon points="${metrics.map((m,i)=>xy(i,radius*m.value/100).join(',')).join(' ')}" stroke="#287fba" fill="#287fba" fill-opacity=".12"/>`:'';
    const title='个人训练画像',scope=`仅统计当前房间 ${state.session.id}，当前主体 ${name()}。`,who=$('account-name').textContent;
    const lines=[`用户：${who}`,scope,`训练日期：${room.start_day} 至 ${room.training_end_day||room.month_end}`,`状态：${marketLabel(room)}；本场训练结束：${room.finished?'是':'否'}`,`委托 ${orders.length} 笔；成交记录 ${trades.length} 笔；成交电量 ${number(filled)} MWh`,`本场净合同电量 ${number(held)} MWh（含初始合同；买入为正、卖出为负）。已出账已知金额 ${bills.length?number(known,2)+' 元':'待出账'}；未完成最终结算时仅为暂计。`,...metrics.map(m=>`${m.label}：${m.value==null?'待形成（尚无统计分母）':number(m.value,1)+'%'}。${m.why}`),'以上为行为与训练状态统计，不是能力评级，不作跨主体排名；样本少时不宜判断稳定习惯。'];
    return {lines,content:`<section class="profile-page"><h1>个人主页</h1><p class="profile-identity">${safe(who)} · ${safe(name())}</p><p class="query-note">${safe(scope)}</p><div class="profile-stats"><div><strong>${own?orders.length:'—'}</strong><span>本场委托</span></div><div><strong>${own?trades.length:'—'}</strong><span>成交记录</span></div><div><strong>${own?number(filled):'—'}</strong><span>成交电量 MWh</span></div><div><strong>${own?number(held):'—'}</strong><span>本场净合同 MWh（含初始）</span></div><div><strong>${own&&bills.length?number(known,2):'待出账'}</strong><span>已出账已知金额 · 元</span></div><div><strong>${room.finished?'已结束':room.started?'进行中':'未开始'}</strong><span>本场状态</span></div></div><p class="query-note">合同买入为正、卖出为负；已出账金额未必最终确认，结算状态和月末调整以结算单为准。</p><div class="profile-portrait"><div><h2>六维训练画像</h2><svg viewBox="0 0 420 355" role="img" aria-label="六维行为与训练状态统计；缺少数据的维度显示待形成">${grid}${shape}${axes}${dots}</svg></div><div><h2>统计口径</h2><p class="query-note">这不是能力评分，各维度不是越高越好。暂无数据的维度不按零分计算，数据不全时不绘制闭合面积。</p>${metrics.map(m=>`<p><strong>${m.label} · ${m.value==null?'待形成':number(m.value,1)+'%'}</strong><br><small>${m.why}</small></p>`).join('')}</div></div><p class="query-note">当前样本：${orders.length} 笔委托、${bills.length} 份日结算单。不同主体承担不同任务，不直接比较画像面积或据此排名。</p><div class="query-actions">${button('profile-word','下载Word报告',true)}${button('profile-pdf','PDF / 打印')}${button('profile-excel','下载Excel')}</div></section>`,metrics};
  }
  function draw(rebuild = false) {
    syncAuctionControls();
    $('room-screen').hidden = current !== 'fusion';
    host.hidden = current === 'fusion';
    $('delivery-tabs').hidden = current !== 'fusion';
    if (current === 'fusion' || !state.room) return;
    if (!rebuild && current==='auction' && $('auction-form')) return;
    if(!rebuild&&current==='settlement'&&(($('bill-download-popover')&&!$('bill-download-popover').hidden)||host.querySelector('.bill-select:checked')))return;
    // Keep in-progress filters and auction inputs intact during the polling refresh.
    if (!rebuild && host.contains(document.activeElement) && document.activeElement.matches('input,select')) return;
    const room = state.room, data = room.query_data || {};
    const ownTrades = data.trades || [], orders = (room.own?.orders || []).filter(o=>o.market_type!=='auction');
    let cols = [], rows = [], content = '', hint = '';
    if(current==='profile'){content=personalProfile().content;} else if(current==='home') {
      const own=room.own, allOrders=own?.orders||[], pending=allOrders.filter(o=>o.status==='open');
      const market=marketLabel(room), user=state.account?.display_name||state.account?.username||$('account-name').textContent||'交易员';
      const nextDelivery=!room.finished&&room.earliest_delivery&&room.earliest_delivery<=(room.training_end_day||room.month_end)?room.earliest_delivery:'暂无';
      const tradingDay=room.trading_day||'—', pointLabel=Number.isFinite(room.current_point)?`${room.current_point}/96`:'—';
      const recent=allOrders.slice().reverse().slice(0,5);
      const links=[['announcements','交易公告'],['fusion','交易申报'],['trades','成交查询'],['contracts','合同曲线'],['settlement','结算单']];
      const day=room.trading_day||room.start_day,month=day.slice(0,7),first=new Date(`${month}-01T00:00:00Z`),offset=(first.getUTCDay()+6)%7;
      first.setUTCDate(1-offset);
      const calendar=Array.from({length:42},(_,i)=>{const d=new Date(first);d.setUTCDate(d.getUTCDate()+i);const v=d.toISOString().slice(0,10);return `<span class="${v===day?'today':''} ${v.slice(0,7)!==month?'outside':''}">${Number(v.slice(8))}</span>`;}).join('');
      content=`<div class="training-home"><section class="home-greeting"><div class="home-avatar" aria-hidden="true">${safe(user.slice(0,1))}</div><div><h1>你好，${safe(user)}</h1><p>${safe(name())} | 青海电力交易仿真训练</p></div></section><div class="home-columns"><section class="home-card"><h2>训练动态</h2><div class="home-card-body"><dl class="home-status"><dt>交易日期</dt><dd>${safe(tradingDay)}</dd><dt>当前状态</dt><dd>${safe(market)}</dd><dt>日内进度</dt><dd>${pointLabel}</dd><dt>训练范围</dt><dd>${safe(room.start_day)} 至 ${safe(room.training_end_day||room.month_end)}</dd><dt>可交易交割日</dt><dd>${safe(nextDelivery)}</dd></dl><p class="home-small">仅展示本场训练已公布的信息</p></div></section><section class="home-card"><h2>我的交易 <a href="#information">全部委托</a></h2><div class="home-card-body"><div class="home-trade-counts"><div><strong>${pending.length}</strong><span>待成交委托</span></div><div><strong>${own?number(own.actions_remaining,0):'—'}</strong><span>剩余申报机会</span></div><div><strong>${ownTrades.length}</strong><span>成交记录</span></div></div><ul class="home-trade-list">${recent.length?recent.map(o=>`<li><a href="#information"><strong>${safe(o.delivery_day)} ${hour(o.period)} · ${o.side==='buy'?'买入':'卖出'}</strong><span>${number(o.quantity_mwh)} MWh · ${number(o.price*1000)} 元/MWh</span><small>${safe(({open:'待成交',filled:'已成交',cancelled:'已撤销',expired:'已到期'})[o.status]||o.status)}</small></a></li>`).join(''):`<li class="home-empty">${own?'暂无委托，可从右侧进入交易申报':'当前为观察视角，无个人委托'}</li>`}</ul></div></section><section class="home-card"><h2>快速开始 / 便捷导航</h2><div class="home-card-body home-shortcuts">${links.map(([id,title])=>`<a href="#${id}">${title}<span>›</span></a>`).join('')}</div></section></div><section class="home-card home-services"><h2>训练日历</h2><div class="home-calendar"><div><strong>${safe(month)} · 当前交易日 ${safe(day)}</strong><p>日历随训练时间推进，不使用真实日期替代仿真日期</p></div><div class="home-calendar-grid">${['一','二','三','四','五','六','日'].map(w=>`<b>${w}</b>`).join('')}${calendar}</div></div></section></div>`;
    } else if (current==='announcements') {
      const selected=filter.calendarDay||room.trading_day,month=filter.month||selected.slice(0,7),first=new Date(`${month}-01T00:00:00Z`),offset=(first.getUTCDay()+6)%7;
      const monday=new Date(first);monday.setUTCDate(1-offset);
      const days=Array.from({length:42},(_,i)=>{const d=new Date(monday);d.setUTCDate(d.getUTCDate()+i);return d.toISOString().slice(0,10);});
      const deliveryOffset=Number(state.meta?.default_rules?.earliest_delivery_offset_days??2);
      const windowEnd=d=>{const monthLast=new Date(Date.UTC(Number(d.slice(0,4)),Number(d.slice(5,7)),0)).toISOString().slice(0,10);return room.training_end_day&&room.training_end_day<monthLast?room.training_end_day:monthLast;};
      const firstDeliveryFor=d=>{const date=new Date(`${d}T00:00:00Z`);date.setUTCDate(date.getUTCDate()+deliveryOffset);return date.toISOString().slice(0,10);};
      const available=d=>d>=room.start_day&&d<=room.trading_day&&firstDeliveryFor(d)<=windowEnd(d)&&(!state.meta?.default_rules?.trading_weekdays_only||![0,6].includes(new Date(`${d}T00:00:00Z`).getUTCDay()));
      const calendar=`<div class="source-calendar"><div class="calendar-eye">护眼模式：<button type="button" id="calendar-eye" role="switch" aria-checked="${filter.eye?'true':'false'}" class="${filter.eye?'on':''}"><i></i></button><span>${filter.eye?'开启':'关闭'}</span></div><div class="calendar-month"><span>${month.slice(0,4)} 年 ${Number(month.slice(5))} 月</span><div><button type="button" data-calendar-month="-1">上个月</button><button type="button" data-calendar-month="0">今天</button><button type="button" data-calendar-month="1">下个月</button></div></div><div class="calendar-week">${['一','二','三','四','五','六','日'].map(d=>`<span>${d}</span>`).join('')}</div><div class="calendar-days ${filter.eye?'eye-on':''}">${days.map(d=>`<button type="button" data-calendar-day="${d}" class="${d===selected?'selected':''} ${d.slice(0,7)!==month?'outside':''}"><span>${d.slice(8)}</span>${available(d)?`<span>${d.slice(0,4)}年${d.slice(5,7)}月${d.slice(8)}日<br>日滚动交易</span>`:''}</button>`).join('')}</div></div>`;
      cols=['序号','交易名称','交易类型','交易周期','标的开始日期','标的结束日期','交易流程','交易限额','准入名单'];
      const start=new Date(`${firstDeliveryFor(selected)}T00:00:00Z`),end=windowEnd(selected);
      const deliveries=[];if(available(selected))for(let d=new Date(start);d.toISOString().slice(0,10)<=end;d.setUTCDate(d.getUTCDate()+1))deliveries.push(d.toISOString().slice(0,10));
      rows=deliveries.map((day,i)=>[i+1,`${selected} 日滚动交易(${day})`,'连续竞价','日交易',day,day,selected===room.trading_day?marketLabel(room):'已结束',`${room.own?(room.own.actions_used+room.own.actions_remaining):'—'}次`,'房间已分配主体']);
      content=calendar+table([...cols,'操作'],rows.map(r=>[...r,''])).replace('<table class="query-table">','<table class="query-table source-announcement-table"><colgroup>'+[50,172,110,110,140,140,140,140,140,120].map(w=>`<col style="width:${w}px">`).join('')+'</colgroup>').replace(/<td><\/td><\/tr>/g,()=>{const day=deliveries.shift();return `<td><button class="query-link" type="button" data-announcement-delivery="${safe(day)}">申报</button></td></tr>`;});
      hint='';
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
      const points=Number(filter.points)||96, days=[...new Set([...grouped.values()].map(g=>g.day))];
      cols=['序号','运行日期','交易单元名称',...Array.from({length:points},(_,i)=>`${i+1}点`)];
      rows=days.map((day,i)=>[i+1,day,name(),...Array.from({length:points},(_,p)=>{const g=grouped.get(`${day}|${Math.floor(p*24/points)}`);return current==='weighted'?(g?.q?number(g.v/g.q,6):'—'):number(g?g.q*24/points:0,6);})]);
      content = `<div class="query-tabs"><button type="button" id="page-contracts" class="${current==='contracts'?'active':''}">电量</button><button type="button" id="page-weighted" class="${current==='weighted'?'active':''}">加权均价</button></div>${table(cols,rows).replace('class="query-table"',`class="query-table curve-table" style="width:${348+80*points}px;min-width:${348+80*points}px"`)}`;
      hint = '包含训练初始合同和已成交合同，按交割日及时段汇总；均价按合同金额 / 净合同电量计算，净量为零时不显示均价。合同电量与加权均价显示6位小数。';
    } else if (current === 'settlement') {
      cols = ['序号','结算单名称','主体类型','结算单详情','发布时间','确认时间','状态','争议内容','争议回复'];
      const settlements=(data.settlements || []).filter(s=>matches(s.delivery_day,name())&&(!filter.date||s.delivery_day===filter.date));
      rows = settlements.map((s,i)=>[i+1,`${s.delivery_day} ${name()} 仿真结算单`,({generator:'发电企业',industrial:'电力用户',retailer:'售电公司',vpp:'虚拟电厂'})[room.own?.kind]||'市场主体',`${settlementStatus(s.settlement_status)}；暂计 ${number(s.original_total_yuan??s.total_yuan,2)} 元；月末调整 ${number(s.monthly_adjustment_yuan??0,2)} 元；${amountLabel(s)} ${number(Number(s.original_total_yuan??s.total_yuan)+Number(s.monthly_adjustment_yuan||0),2)} 元；${Number(s.pending_reference_points||0)?`${s.pending_reference_points} 点待参考价结算`:'参考价样本齐备'}`,s.delivery_day,'—',settlementStatus(s.settlement_status),'—','—']);
      headers=cols;shown=rows;
      content=`<div class="query-table-scroll source-bill-scroll"><table class="query-table source-bill-table"><thead><tr><th><input type="checkbox" id="bill-select-all" aria-label="选择全部结算单"></th>${cols.map(c=>`<th>${safe(c)}</th>`).join('')}<th>操作</th></tr></thead><tbody>${rows.length?rows.map((row,i)=>`<tr><td><input type="checkbox" class="bill-select" value="${safe(settlements[i].delivery_day)}" aria-label="选择 ${safe(settlements[i].delivery_day)} 结算单"></td>${row.map((v,j)=>`<td>${j===1?`<button type="button" class="query-link" data-statement="${i}">${safe(v)}</button>`:j===3?`<button type="button" class="query-link source-icon" data-statement="${i}" title="结算单详情" aria-label="查看 ${safe(settlements[i].delivery_day)} 结算单详情">&#xe77d;</button>`:safe(v)}</td>`).join('')}<td class="bill-actions"><button type="button" data-bill-download="${i}" title="下载" aria-label="下载 ${safe(settlements[i].delivery_day)} 结算单"><i class="source-icon" aria-hidden="true">&#xe77c;</i></button><button type="button" disabled title="模型尚未提供结算签章确认" aria-label="确认（尚未提供）"><i class="source-icon" aria-hidden="true">&#xe6da;</i></button><button type="button" disabled title="模型尚未提供结算单流转信息" aria-label="结算单流转信息（尚未提供）">⟳</button><button type="button" disabled title="模型尚未提供结算争议办理" aria-label="争议（尚未提供）"><i class="source-icon" aria-hidden="true">&#xe72f;</i></button></td></tr>`).join(''):'<tr><td colspan="11" class="query-empty">暂无数据</td></tr>'}</tbody></table></div><div class="query-pagination">共 ${rows.length} 条　20条/页　 ‹　1　›　 前往 1 页</div><div id="bill-download-popover" class="source-download-popover" hidden></div>`;
      hint = `结算口径：${room.spot_settlement_mode==='volume_difference'?'实时量差结算训练':'价差结算示例'}。逐点保留暂计原账；参考样本齐备后月末追加调整，点击查看明细可复核原金额、调整、最终金额与参考价来源。`;
    } else if (spotPages.includes(current)) {
      loadPublicData();
      const day=filter.date||defaultSpotDay(),ahead=current.startsWith('dayahead'),ratio=current.endsWith('Ratio');
      const prices=(ahead?data.day_ahead||[]:data.realtime||[]).find(d=>d.day===day)?.prices||[];
      const history=publicData?.room?.id===state.session?.id?(publicData.history||[]).filter(r=>r.day===day):[];
      const quantities=Array(96).fill(null),ratios=Array(96).fill(null);
      if(ahead){const cleared=(data.day_ahead||[]).find(d=>d.day===day);(cleared?.generation_mw||[]).forEach((v,i)=>{quantities[i]=v;});}
      if(!ahead)for(const r of history){const i=r.point??r.step%96;if(i<0||i>95)continue;const supply=Number(r.total_supply_mwh),demand=Number(r.total_requested_mwh);if(Number.isFinite(supply))quantities[i]=supply*4;if(Number.isFinite(supply)&&demand>0)ratios[i]=supply/demand;}
      const series=ratio?[{label:ahead?'日前供需比':'供需比（已供电量/需求电量）',color:'#1890ff',values:ratios}]:[{label:ahead?'日前出清功率（MW）':'主体净上网功率（MW）',color:'#344e5a',values:quantities},{label:ahead?'日前出清均价（元/MWh）':'出清均价（元/MWh）',color:'#e33',values:Array.from({length:96},(_,i)=>prices[i]==null?null:Number(prices[i])*1000)}];
      cols=['时段',...Array.from({length:96},(_,i)=>point(i+1))];rows=series.map(v=>[v.label,...v.values.map(n=>n==null?'—':number(n,3))]);
      content=sourceChart(series,pages[current][1],ratio)+table(cols,rows).replace('class="query-table"','class="query-table spot-data-table"');
      hint=publicError?`公开数据读取失败：${publicError}`:ahead?'教学日前逐点DC出清：当日零点发布整日96点，未来日期未发布。采用发行时已知机组、水量与储能计划，计入启停和爬坡约束；不预知未来故障，未进行最优机组组合与储能调度。':'总量使用模型主体净上网功率，供需比使用净上网电量/请求需求电量；仅展示已实现并公开的时点，空值不按零处理。';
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
    if (rebuild || !$('query-results')) {frame(content,hint);lastResultContent=content;}
    else if(content!==lastResultContent) {lastResultContent=content; const scrolls=[...host.querySelectorAll('.query-table-scroll')].map(n=>({top:n.scrollTop,left:n.scrollLeft}));$('query-results').innerHTML=content;host.querySelectorAll('.query-table-scroll').forEach((n,i)=>{n.scrollTop=scrolls[i]?.top||0;n.scrollLeft=scrolls[i]?.left||0;});}
    const note=host.querySelector('.source-data-note');if(note)note.textContent=hint;
    syncAuctionControls();
  }
  host.addEventListener('submit',async e=>{
    e.preventDefault(); const values=Object.fromEntries(new FormData(e.target));
    if(e.target.id==='query-filter') { const invalid=[...e.target.querySelectorAll('.source-date-text')].find(n=>!validDate(n.value));if(invalid){invalid.setCustomValidity('请输入有效日期，格式 YYYY-MM-DD');invalid.reportValidity();return;} if(values.start&&values.end&&values.start>values.end) { notice('开始日期不能晚于结束日期',true); return; } filter={...filter,...values}; draw(true); }
    if(e.target.id==='auction-form') { if(!auctionDayOpen(values.day)){notice('当前竞价窗口未开放，请等待合法窗口。',true);return;}const selected=[...e.target.querySelectorAll('[data-auction-period]')].filter(r=>r.querySelector('[name=pick]').checked);if(!selected.length){notice('请选择申报时段',true);return;}const orders=selected.map(r=>({delivery_day:values.day,period:Number(r.dataset.auctionPeriod),side:values.side,price:Number(r.querySelector('.auction-price').value)/1000,quantity_mwh:Number(r.querySelector('.auction-quantity').value)}));if(orders.some(o=>!Number.isFinite(o.price)||o.price<=0||!Number.isFinite(o.quantity_mwh)||o.quantity_mwh<=0)){notice('请填写所选时段的有效电量和价格',true);return;}const submit=e.target.querySelector('[type=submit]'); submit.disabled=true;auctionBusy=true;syncAuctionControls(); try { if(!(await act('auction-submit',{orders})))return; notice(`集中竞价已申报${orders.length}个时段，消耗1次机会`); auction=null;await loadAuction(); await refresh(); } catch(err) { notice(err.message,true); } finally {auctionBusy=false;syncAuctionControls(); } }
  });
  host.addEventListener('click', async e=>{
    const target=e.target.closest('button'); if(!target)return;
    if(target.classList.contains('source-date-open')){e.preventDefault();const field=target.closest('.source-date-field'),native=field.querySelector('.source-date-native'),text=field.querySelector('.source-date-text');native.value=validDate(text.value)?text.value:'';if(native.showPicker)native.showPicker();else text.focus();return;}
    if(target.hasAttribute('data-calendar-month')){const offset=Number(target.dataset.calendarMonth),date=new Date(`${filter.month||state.room.trading_day.slice(0,7)}-01T00:00:00Z`);if(offset)date.setUTCMonth(date.getUTCMonth()+offset);else date.setTime(new Date(`${state.room.trading_day}T00:00:00Z`).getTime());filter.month=date.toISOString().slice(0,7);draw(true);return;}
    if(target.dataset.calendarDay){filter.calendarDay=target.dataset.calendarDay;draw(true);return;}
    if(target.id==='profile-word'){OfficeExport.word('个人训练画像',personalProfile().lines);return;}
    if(target.id==='profile-pdf'){OfficeExport.printReport('个人训练画像',personalProfile().lines);return;}
    if(target.id==='profile-excel'){const profile=personalProfile();OfficeExport.excel('个人训练画像',['指标','数值 / 说明','统计口径'],[...profile.lines.slice(0,6).map((line,i)=>[['用户','统计范围','训练日期','本场状态','交易概况','合同与结算'][i],line,'本场']),[] ,...profile.metrics.map(m=>[m.label,m.value==null?'待形成':number(m.value,1)+'%',m.why])]);return;}
    if(target.id==='calendar-eye'){filter.eye=!filter.eye;draw(true);return;}
    if(target.dataset.announcementDelivery){const day=target.dataset.announcementDelivery;if(day<state.room.start_day||day>(state.room.training_end_day||state.room.month_end)){notice('该标的日期不在本场训练范围内。',true);return;}await selectDeliveryDay(day);location.hash='fusion';go('fusion');return;}
    if(target.hasAttribute('data-bill-download')){
      const s=(state.room.query_data?.settlements||[]).filter(s=>matches(s.delivery_day,name())&&(!filter.date||s.delivery_day===filter.date))[Number(target.dataset.billDownload)];if(!s)return;
      const pop=$('bill-download-popover');pop.innerHTML=`<table class="query-table"><colgroup><col style="width:293px"><col style="width:100px"><col style="width:80px"></colgroup><thead><tr><th>文件名</th><th>文件格式</th><th>下载</th></tr></thead><tbody>${['xlsx','pdf','docx'].map(format=>`<tr><td>${safe(name())}${safe(s.delivery_day)}结算核对单</td><td>${({xlsx:'Excel',pdf:'PDF / 打印',docx:'Word'})[format]||format.toUpperCase()}</td><td><button class="query-link" type="button" data-bill-file="${format}" aria-label="下载 ${safe(s.delivery_day)} ${format.toUpperCase()} 结算单"><i class="source-icon" aria-hidden="true">&#xe77c;</i></button></td></tr>`).join('')}</tbody></table><details class="advanced-export"><summary>高级格式</summary><button type="button" class="query-link" data-bill-file="csv">CSV</button><button type="button" class="query-link" data-bill-file="json">JSON</button></details>`;pop.hidden=false;pop.dataset.day=s.delivery_day;
      const rect=target.getBoundingClientRect();pop.style.left=Math.max(10,Math.min(rect.left,innerWidth-520))+'px';pop.style.top=Math.min(rect.bottom+12,innerHeight-330)+'px';return;
    }
    if(target.dataset.billFile){const s=(state.room.query_data?.settlements||[]).find(s=>s.delivery_day===$('bill-download-popover')?.dataset.day);if(s)exportBill(s,target.dataset.billFile);return;}
    if(target.id==='bill-batch-download'){
      const chosen=[...host.querySelectorAll('.bill-select:checked')].map(n=>n.value),bills=(state.room.query_data?.settlements||[]).filter(s=>matches(s.delivery_day,name())&&(!filter.date||s.delivery_day===filter.date));
      if(!chosen.length){notice('请选择需要下载的结算单。',true);return;}const format=$('bill-format').value||'xlsx';const selected=bills.filter(s=>chosen.includes(s.delivery_day));
      exportBillRows(selected,format);return;
    }
    if(target.id.startsWith('page-')) { location.hash=target.id.slice(5); go(target.id.slice(5)); }
    if(target.id==='my-orders')openMyTrades();
    if(target.id==='auction-announcement')showFusionModal('集中竞价 · 交易公告',`<div class="query-detail"><h3>基本信息</h3>交易名称：${safe(state.room.trading_day)} 集中竞价（仿真）<br>交易主体：培训房间已分配主体<br>交易方式：集中申报、由组织者统一出清<br>执行日期：${safe(state.room.earliest_delivery||'无')} 至 ${safe(state.room.month_end)}<br>分时段：每日24个小时段<br>其他事宜：与融合交易共用申报机会和电量约束，未出清申报不会立即成交。<div class="modal-actions"><button id="enter-auction" class="primary">进入申报</button><button data-modal-close>关闭</button></div></div>`);
    if(target.id==='auction-announcement')$('enter-auction').onclick=()=>{location.hash='auction';go('auction');};
    if(target.id==='query-reset'){filter={};draw(true);}
    if(target.id==='auction-init'&&auctionDayOpen($('auction-form')?.elements.day?.value)){$('auction-form').reset();syncAuctionControls();}
    if(target.id==='auction-template')downloadFile('集中竞价模板.csv','\ufeff时段,电量MWh,价格元每MWh\r\n'+Array.from({length:24},(_,p)=>`${p},,`).join('\r\n'),'text/csv;charset=utf-8');
    if(target.id==='auction-import'&&auctionDayOpen($('auction-form')?.elements.day?.value))$('auction-file').click();
    if(target.id==='query-export'){OfficeExport.excel(pages[current][1],headers,shown);return;}
    if(target.id==='query-export-csv'){const csv='\ufeff'+[headers,...shown].map(r=>r.map(v=>'"'+String(v??'').replaceAll('"','""')+'"').join(',')).join('\r\n');downloadFile(`${pages[current][1]}.csv`,csv,'text/csv;charset=utf-8');}
    if(target.dataset.auctionCancel){const order=auction?.orders?.find(o=>String(o.id)===target.dataset.auctionCancel);if(!auctionDayOpen(order?.delivery_day||target.dataset.auctionDay)){notice('当前撤销窗口未开放。',true);return;}auctionBusy=true;syncAuctionControls();try { await api(`/api/rooms/${state.session.id}/auction-cancel`,{order_ids:[Number(target.dataset.auctionCancel)]}); notice('竞价申报已撤销'); auction=null;await refresh();await loadAuction(); }catch(err){notice(err.message,true);}finally{auctionBusy=false;syncAuctionControls();} }
    if(target.dataset.statement){
      const s=(state.room.query_data?.settlements||[]).filter(s=>matches(s.delivery_day,name())&&(!filter.date||s.delivery_day===filter.date))[Number(target.dataset.statement)]; if(!s)return;
      const savedHeaders=headers,savedRows=shown;
      showFusionModal(`${s.delivery_day} 结算单明细`, `<div class="statement-detail"><p class="query-note">${settlementStatus(s.settlement_status)}；原账 ${number(s.original_total_yuan??s.total_yuan,2)} 元 + 月末调整 ${number(s.monthly_adjustment_yuan??0,2)} 元 = ${amountLabel(s)} ${number(Number(s.original_total_yuan??s.total_yuan)+Number(s.monthly_adjustment_yuan||0),2)} 元　${Number(s.pending_reference_points||0)?`${s.pending_reference_points} 点缺少参考样本，回收暂未完整确认`:`回收费用 ${number(s.recovery_charge_yuan,2)} 元`}</p><p class="query-note">金额展示各自四舍五入，汇总先累加原始逐点金额再舍入，不能用已显示的日金额代替精确账本。逐点保留原账与调整。封账并补齐参考价后才确认最终金额；合同参考价和来源可追溯。待样本点的回收费用显示“待结算”，不按零视为完整回收。</p><details class="statement-points"><summary>完整逐点明细（${(s.point_rows||[]).length} 条）</summary>${table(['时点','状态','表计电量（MWh）','现货价（元/MWh）','净合同电量（MWh）','合同参考价（元/kWh）','参考价来源','现货电费（元）','合同结算项（元）','回收费（元）','原账（元）','调整（元）','最终（元）'],(s.point_rows||[]).map(r=>[point(r.point),settlementStatus(r.settlement_status),number(r.meter_mwh,6),number(Number(r.spot_price_yuan_per_kwh)*1000,3),number(r.net_contract_mwh,6),number(r.contract_price_yuan_per_kwh,6),contractPriceSource(r.contract_price_source),number(r.spot_energy_yuan,4),number(r.contract_adjustment_yuan,4),r.recovery_pending?'待结算':number(r.recovery_charge_yuan,4),number(r.original_cash_yuan??r.total_yuan,4),number(r.settlement_adjustment_yuan??0,4),number(finalPoint(s,r),4)]),undefined,false,true)}</details><div class="modal-actions">${button('statement-excel','下载Excel',true)}${button('statement-pdf','PDF / 打印')}${button('statement-word','下载Word')}<details class="advanced-export"><summary>高级格式</summary>${button('statement-export','CSV')}${button('statement-json','JSON')}</details><button data-modal-close>关闭</button></div></div>`,true);
      const exportRows=(s.point_rows||[]).map(r=>({point:r.point,status:r.settlement_status,meter_mwh:r.meter_mwh,spot_price_yuan_per_mwh:Number(r.spot_price_yuan_per_kwh)*1000,net_contract_mwh:r.net_contract_mwh,contract_price_yuan_per_kwh:r.contract_price_yuan_per_kwh,contract_price_source:r.contract_price_source,spot_energy_yuan:r.spot_energy_yuan,contract_adjustment_yuan:r.contract_adjustment_yuan,recovery_charge_yuan:r.recovery_pending?null:r.recovery_charge_yuan,recovery_pending:!!r.recovery_pending,original_cash_yuan:r.original_cash_yuan??r.total_yuan,settlement_adjustment_yuan:r.settlement_adjustment_yuan??0,known_cash_yuan:Number(r.original_cash_yuan??r.total_yuan)+Number(r.settlement_adjustment_yuan||0),final_cash_yuan:finalPoint(s,r),reference_scope:r.reference_scope,as_of_trade_count:r.as_of_trade_count}));
      $('statement-excel').onclick=()=>exportBillRows([s],'xlsx');
      $('statement-pdf').onclick=()=>exportBillRows([s],'pdf');
      $('statement-word').onclick=()=>exportBillRows([s],'docx');
      $('statement-export').onclick=()=>{const cols=['时点','结算状态','表计电量MWh','现货价元/MWh','净合同电量MWh','合同参考价元/kWh','参考价来源','现货电费元','合同结算项元','回收费用元','回收待结算','原账元','月末调整元','最终金额元','参考范围','样本点数'];const rows=exportRows.map(r=>[point(r.point),settlementStatus(r.status),r.meter_mwh,r.spot_price_yuan_per_mwh,r.net_contract_mwh,r.contract_price_yuan_per_kwh,contractPriceSource(r.contract_price_source),r.spot_energy_yuan,r.contract_adjustment_yuan,r.recovery_charge_yuan??'',r.recovery_pending?'是':'否',r.original_cash_yuan,r.settlement_adjustment_yuan,r.final_cash_yuan,r.reference_scope??'',r.as_of_trade_count??'']);downloadFile(`结算明细-${s.delivery_day}.csv`,'\ufeff'+[cols,...rows].map(row=>row.map(v=>'"'+String(v??'').replaceAll('"','""')+'"').join(',')).join('\r\n'),'text/csv;charset=utf-8');};
      $('statement-json').onclick=()=>downloadFile(`结算明细-${s.delivery_day}.json`,JSON.stringify({room_id:state.session.id,actor_id:state.room.own?.seat_id,delivery_day:s.delivery_day,status:s.settlement_status,original_total_yuan:s.original_total_yuan??s.total_yuan,monthly_adjustment_yuan:s.monthly_adjustment_yuan??0,known_total_yuan:Number(s.original_total_yuan??s.total_yuan)+Number(s.monthly_adjustment_yuan||0),final_total_yuan:statementFinal(s)?Number(s.original_total_yuan??s.total_yuan)+Number(s.monthly_adjustment_yuan||0):null,pending_reference_points:s.pending_reference_points??0,point_rows:exportRows},null,2),'application/json;charset=utf-8');
      headers=savedHeaders;shown=savedRows;
    }
  });
  host.addEventListener('input',e=>{if(e.target.classList.contains('source-date-text'))e.target.setCustomValidity('');});
  host.addEventListener('change',async e=>{
    if(e.target.classList.contains('source-date-native')){const text=e.target.closest('.source-date-field').querySelector('.source-date-text');text.value=e.target.value;text.setCustomValidity('');return;}
    if(e.target.id==='bill-select-all'){host.querySelectorAll('.bill-select').forEach(n=>n.checked=e.target.checked);return;}
    if(e.target.closest('#auction-form')&&e.target.name==='day'){syncAuctionControls();return;}
    if(e.target.id==='curve-points'){filter.points=e.target.value;draw(true);}
    if(e.target.id==='auction-file'){if(!auctionDayOpen($('auction-form')?.elements.day?.value))return;const file=e.target.files[0];if(!file)return;const rows=(await file.text()).replace(/^\uFEFF/,'').trim().split(/\r?\n/).slice(1).map(r=>r.split(',')).filter(r=>r[1]||r[2]);if(!rows.length||rows.length>24||new Set(rows.map(r=>r[0])).size!==rows.length||rows.some(([p,q,v])=>!/^\d+$/.test(p)||Number(p)>23||!Number.isFinite(Number(q))||Number(q)<=0||!Number.isFinite(Number(v))||Number(v)<=0)){notice('CSV无效，请按模板填写0–23时段、电量和价格',true);return;}for(const[p,q,v]of rows){const row=host.querySelector(`[data-auction-period="${Number(p)}"]`);row.querySelector('[name=pick]').checked=true;row.querySelector('.auction-quantity').value=q;row.querySelector('.auction-price').value=v;}notice(`已导入${rows.length}个时段，点击申报提交`);}
  });
  function exportBill(s,format){if(format==='json')downloadFile(`结算核对单-${s.delivery_day}.json`,JSON.stringify({room_id:state.session.id,actor_id:state.room.own?.seat_id,...s},null,2),'application/json;charset=utf-8');else exportBillRows([s],format);}
  function exportBillRows(bills,format='csv'){
    const cols=['交割日期','时点','结算状态','表计电量MWh','现货价元/MWh','净合同电量MWh','现货电费元','合同结算项元','回收费用元','回收待结算','原账元','月末调整元','最终金额元'];
    const rows=bills.flatMap(s=>(s.point_rows||[]).map(r=>[s.delivery_day,point(r.point),settlementStatus(r.settlement_status),r.meter_mwh,Number(r.spot_price_yuan_per_kwh)*1000,r.net_contract_mwh,r.spot_energy_yuan,r.contract_adjustment_yuan,r.recovery_pending?'':r.recovery_charge_yuan,r.recovery_pending?'是':'否',r.original_cash_yuan??r.total_yuan,r.settlement_adjustment_yuan??0,finalPoint(s,r)]));
    const title='仿真结算核对单';
    if(format==='xlsx'){OfficeExport.excel(title,cols,rows);return;}
    if(['pdf','docx'].includes(format)){const lines=[`主体：${name()}；房间：${state.session.id}。仅供模拟训练。`,...bills.flatMap(s=>[`${s.delivery_day} · ${settlementStatus(s.settlement_status)}`,`原账 ${number(s.original_total_yuan??s.total_yuan,2)} 元；月末调整 ${number(s.monthly_adjustment_yuan??0,2)} 元；${amountLabel(s)} ${number(Number(s.original_total_yuan??s.total_yuan)+Number(s.monthly_adjustment_yuan||0),2)} 元。`,`待参考样本点 ${Number(s.pending_reference_points||0)}；未最终结算的金额不能视为最终金额。`]),'完整96点明细及原始精度数值请下载对应Excel工作簿。'];if(format==='docx')OfficeExport.word(title,lines);else OfficeExport.printReport(title,lines);return;}
    downloadFile('结算核对单.csv','\ufeff'+[cols,...rows].map(row=>row.map(v=>'"'+String(v??'').replaceAll('"','""')+'"').join(',')).join('\r\n'),'text/csv;charset=utf-8');
  }
  document.addEventListener('click',e=>{if(!e.target.closest('[data-bill-download],#bill-download-popover')){const pop=$('bill-download-popover');if(pop)pop.hidden=true;}});
  let chartResizeFrame=0;window.addEventListener('resize',()=>{if(!spotPages.includes(current))return;cancelAnimationFrame(chartResizeFrame);chartResizeFrame=requestAnimationFrame(()=>draw());});
  window.renderRoomPage = () => draw();
  go(location.hash.slice(1));
})();
