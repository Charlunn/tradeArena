/* Local-only declaration workbook adapter. No scripts, macros or external links execute. */
(() => {
  'use strict';
  const encoder=new TextEncoder(),decoder=new TextDecoder();
  const headers=['时段','可买量上限','可卖量上限','挂牌日电量','挂牌价格','买卖方向','交易序列','交易单元id','交易单元名称','市场主体id','市场主体名称','市场主体类型','时段类型'];
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[c]));
  const xml=text=>{const doc=new DOMParser().parseFromString(text,'application/xml');if(doc.getElementsByTagName('parsererror').length)throw Error('工作簿 XML 格式错误');return doc;};
  const all=(node,name)=>[...node.getElementsByTagNameNS('*',name)];
  function crc32(bytes){let c=0xffffffff;for(const b of bytes){c^=b;for(let i=0;i<8;i++)c=(c>>>1)^((c&1)?0xedb88320:0);}return(c^0xffffffff)>>>0;}
  function zip(files){
    const chunks=[],central=[];let offset=0;
    for(const [path,text] of Object.entries(files)){
      const name=encoder.encode(path),data=encoder.encode(text),crc=crc32(data);
      const local=new Uint8Array(30+name.length),v=new DataView(local.buffer);
      v.setUint32(0,0x04034b50,true);v.setUint16(4,20,true);v.setUint16(6,0x800,true);v.setUint16(12,33,true);v.setUint32(14,crc,true);v.setUint32(18,data.length,true);v.setUint32(22,data.length,true);v.setUint16(26,name.length,true);local.set(name,30);
      const entry=new Uint8Array(46+name.length),e=new DataView(entry.buffer);
      e.setUint32(0,0x02014b50,true);e.setUint16(4,20,true);e.setUint16(6,20,true);e.setUint16(8,0x800,true);e.setUint16(14,33,true);e.setUint32(16,crc,true);e.setUint32(20,data.length,true);e.setUint32(24,data.length,true);e.setUint16(28,name.length,true);e.setUint32(42,offset,true);entry.set(name,46);
      chunks.push(local,data);central.push(entry);offset+=local.length+data.length;
    }
    const end=new Uint8Array(22),e=new DataView(end.buffer),size=central.reduce((n,c)=>n+c.length,0);
    e.setUint32(0,0x06054b50,true);e.setUint16(8,central.length,true);e.setUint16(10,central.length,true);e.setUint32(12,size,true);e.setUint32(16,offset,true);
    return new Blob([...chunks,...central,end],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
  }
  function create(rows, customHeaders=headers, sheetName="批量申报"){
    const column=n=>{let value="";for(n++;n>0;n=Math.floor((n-1)/26))value=String.fromCharCode(65+(n-1)%26)+value;return value;};
    const data=[customHeaders,...rows].map((row,r)=>`<row r="${r+1}">${row.map((value,c)=>typeof value==="number"&&Number.isFinite(value)?`<c r="${column(c)}${r+1}"><v>${value}</v></c>`:`<c r="${column(c)}${r+1}" t="inlineStr"><is><t xml:space="preserve">${esc(value)}</t></is></c>`).join('')}</row>`).join('');
    return zip({
      '[Content_Types].xml':'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
      '_rels/.rels':'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
      'xl/workbook.xml':`<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="${esc(sheetName.slice(0,31))}" sheetId="1" r:id="rId1"/></sheets></workbook>`,
      'xl/_rels/workbook.xml.rels':'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
      'xl/worksheets/sheet1.xml':`<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><dimension ref="A1:${column(customHeaders.length-1)}${rows.length+1}"/><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="${customHeaders.length}" width="20" customWidth="1"/></cols><sheetData>${data}</sheetData></worksheet>`
    });
  }
  async function read(file){
    if(file.size>5*1024*1024)throw Error('工作簿不能超过 5 MB');
    const bytes=new Uint8Array(await file.arrayBuffer()),view=new DataView(bytes.buffer);let end=-1;
    for(let p=bytes.length-22;p>=Math.max(0,bytes.length-65557);p--)if(view.getUint32(p,true)===0x06054b50){end=p;break;}
    if(end<0)throw Error('不是有效的 XLSX 工作簿');
    const count=view.getUint16(end+10,true);if(count>1000)throw Error('工作簿文件过多');
    let p=view.getUint32(end+16,true),expanded=0;const entries=new Map();
    for(let n=0;n<count;n++){
      if(p+46>bytes.length||view.getUint32(p,true)!==0x02014b50)throw Error('工作簿目录损坏');
      const length=view.getUint16(p+28,true),extra=view.getUint16(p+30,true),comment=view.getUint16(p+32,true),name=decoder.decode(bytes.subarray(p+46,p+46+length));
      entries.set(name,{method:view.getUint16(p+10,true),flags:view.getUint16(p+8,true),crc:view.getUint32(p+16,true),size:view.getUint32(p+20,true),full:view.getUint32(p+24,true),offset:view.getUint32(p+42,true)});p+=46+length+extra+comment;
    }
    async function part(name){
      const e=entries.get(name);if(!e)throw Error('缺少工作簿文件：'+name);
      if(e.flags&1)throw Error('不支持加密工作簿');expanded+=e.full;if(e.full>5*1024*1024||expanded>10*1024*1024)throw Error('工作簿展开后过大');
      const o=e.offset;if(o+30>bytes.length||view.getUint32(o,true)!==0x04034b50)throw Error('工作簿内容损坏');
      const start=o+30+view.getUint16(o+26,true)+view.getUint16(o+28,true);if(start+e.size>bytes.length)throw Error('工作簿内容不完整');
      let data=bytes.subarray(start,start+e.size);
      if(e.method===8){const reader=new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();let total=0;const chunks=[];for(;;){const {done,value}=await reader.read();if(done)break;total+=value.length;if(total>e.full||total>5*1024*1024){await reader.cancel();throw Error('工作簿展开后过大');}chunks.push(value);}data=new Uint8Array(total);let at=0;for(const c of chunks){data.set(c,at);at+=c.length;}}
      else if(e.method!==0)throw Error('不支持此工作簿压缩方式');
      if(data.length!==e.full||crc32(data)!==e.crc)throw Error('工作簿校验失败');return xml(decoder.decode(data));
    }
    const workbook=await part('xl/workbook.xml'),sheet=all(workbook,'sheet')[0];if(!sheet)throw Error('工作簿没有数据表');
    const id=sheet.getAttributeNS('http://schemas.openxmlformats.org/officeDocument/2006/relationships','id');
    const rel=all(await part('xl/_rels/workbook.xml.rels'),'Relationship').find(n=>n.getAttribute('Id')===id);
    if(!rel||rel.getAttribute('TargetMode')==='External')throw Error('不支持外部数据表');
    const target=rel.getAttribute('Target')||'',path=target.startsWith('/')?target.slice(1):'xl/'+target;
    if(path.includes('..')||!path.startsWith('xl/'))throw Error('数据表路径不受支持');
    const strings=entries.has('xl/sharedStrings.xml')?all(await part('xl/sharedStrings.xml'),'si').map(n=>all(n,'t').map(t=>t.textContent).join('')):[];
    const sheetDoc=await part(path),sheetRows=all(sheetDoc,'row');if(sheetRows.length>100)throw Error('申报模板行数过多');
    return sheetRows.map(row=>{const result=[];for(const cell of all(row,'c')){const ref=cell.getAttribute('r')||'',letters=ref.match(/^[A-Z]+/)?.[0];if(!letters)continue;let col=0;for(const c of letters)col=col*26+c.charCodeAt(0)-64;if(col>50)throw Error('申报模板列数过多');if(all(cell,'f').length)throw Error('申报单元格不能包含公式，请粘贴为数值');const value=all(cell,'v')[0]?.textContent??'';result[col-1]=cell.getAttribute('t')==='s'?(strings[Number(value)]??''):cell.getAttribute('t')==='inlineStr'?all(cell,'t').map(n=>n.textContent).join(''):value;}return result;});
  }
  function save(filename,blob){const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  function word(title,lines){
    const p=text=>`<w:p><w:r><w:t xml:space="preserve">${esc(text)}</w:t></w:r></w:p>`;
    const archive=zip({'[Content_Types].xml':'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>','_rels/.rels':'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>','word/document.xml':`<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>${[title,...lines].map(p).join('')}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"/></w:sectPr></w:body></w:document>`});
    save(title+'.docx',new Blob([archive],{type:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}));
  }
  function printReport(title,lines){
    const w=window.open('','_blank');if(!w){notice('请允许本次报告窗口打开后打印或保存PDF。',true);return;}
    w.document.write(`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>${esc(title)}</title><style>body{font:14px/1.7 Arial,"Microsoft YaHei",sans-serif;color:#222;margin:30px}h1{font-size:22px}p{white-space:pre-wrap;overflow-wrap:anywhere}button{padding:8px 16px}@media print{button{display:none}body{margin:0}}@page{size:A4;margin:18mm}</style><h1>${esc(title)}</h1>${lines.map(line=>`<p>${esc(line)}</p>`).join('')}<button id="print">打印 / 另存为PDF</button></html>`);w.document.close();w.document.getElementById('print').onclick=()=>w.print();w.focus();
  }
  window.OfficeExport={excel:(title,cols,rows)=>save(title+'.xlsx',create(rows.map(row=>row.map(v=>typeof v==='string'&&/^-?(?:(?:0|[1-9]\d*)|(?:[1-9]\d{0,2}(?:,\d{3})+))(?:\.\d+)?$/.test(v)?Number(v.replaceAll(',','')):v)),cols,title)),word,printReport};
  window.DeclarationWorkbook={headers,create,read};
})();

const $ = (id) => document.getElementById(id);
const safe = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const fmt = (value, digits = 2) => Number(value ?? 0).toLocaleString('zh-CN', {minimumFractionDigits:digits,maximumFractionDigits:digits});
const STORAGE = 'elec-trade-arena-room-v1';
const isLeaving=()=>window.TrainingOperation.isLeaving();
const routeParams=new URLSearchParams(location.search);
const requestedRoom=routeParams.get('room')||routeParams.get('room_id');
const requestedHour=routeParams.has('hour')?Math.max(0,Math.min(23,Number(routeParams.get('hour'))||0)):null;
const state = {session:null, room:null, lobby:null, selectedDay:routeParams.get('delivery_day')||null, followMaturity:null, selectionRevision:0, selectedPeriod:requestedHour, busy:false, username:null, pendingAttempt:null, polling:false};
function isScheduledTradingDay(room) {
  if(typeof room.is_trading_day==='boolean')return room.is_trading_day;
  const rules = state.meta?.default_rules;
  // Apply only the public calendar rule that matches this room's version.
  if (!rules?.trading_weekdays_only || rules.version !== room.rules_version) return true;
  const weekday = new Date(`${room.trading_day}T00:00:00Z`).getUTCDay();
  return ![0, 6].includes(weekday);
}
const marketState = room => room.finished?'completed':!room.started?'waiting':room.clock?.phase&&room.clock.phase!=='trading'?room.clock.phase:!isScheduledTradingDay(room)?'non_trading_day':!room.earliest_delivery?'no_delivery_window':'open';
const marketLabel = room => ({completed:'已结束',waiting:'待开赛',preparation:'开赛准备',delivery:'物理交割中',review:'复核与日结算',non_trading_day:'休市（非交易日）',no_delivery_window:'本交易日无可申报交割日',open:'合约交易中'})[marketState(room)]||'状态待核';
function validDeliveryDate(day){
  if(typeof day!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(day))return false;
  const time=Date.parse(`${day}T00:00:00Z`);
  return Number.isFinite(time)&&new Date(time).toISOString().slice(0,10)===day;
}
function selectedDayTradable(room){
  if(!room||!validDeliveryDate(state.selectedDay)||room.selected_delivery_day!==state.selectedDay)return false;
  // Member snapshots carry the authoritative selected-day decision. Observers
  // and older servers fall back to the validated public delivery calendar.
  if(typeof room.selected_day_tradable==='boolean')return room.selected_day_tradable;
  return validDeliveryDate(room.earliest_delivery)&&validDeliveryDate(room.month_end)&&state.selectedDay>=room.earliest_delivery&&state.selectedDay<=room.month_end;
}
const isTradeOpen = room => !state.syncUnavailable&&!!room&&marketState(room)==='open'&&selectedDayTradable(room);
const canPrepareOrder = room => !state.syncUnavailable&&!!room&&selectedDayTradable(room)&&(marketState(room)==='open'||(marketState(room)==='preparation'&&isScheduledTradingDay(room)));
function maturityFollowBlocked(){
  return state.busy||!!state.pendingAttempt||!!$('room-quick-form')||!!$('room-bulk-form')||!!$('auction-form')||!!state.orderModal||!!($('fusion-room-modal')&&!$('fusion-room-modal').hidden);
}
function shouldFollowMaturity(room){
  return state.followMaturity===true&&!room.finished&&room.started&&!maturityFollowBlocked()&&validDeliveryDate(state.selectedDay)&&validDeliveryDate(room.earliest_delivery)&&validDeliveryDate(room.month_end)&&state.selectedDay<room.earliest_delivery&&room.earliest_delivery<=room.month_end;
}
let noticeTimer;

function notice(message, error=false, source='action',leavingFeedback=false) {
  if(isLeaving()&&!leavingFeedback)return;
  const node = $('notice'); node.textContent = message;
  node.dataset.source=source;
  node.classList.toggle('error', error); node.classList.add('show');
  clearTimeout(noticeTimer); noticeTimer = setTimeout(() => node.classList.remove('show'), 3500);
}

async function api(path, body, token=state.session?.token) {
  if(isLeaving())throw new Error('正在退出登录，本页操作已停止。');
  const response = await fetch(path, {method:body === undefined ? 'GET' : 'POST',
    headers:{...window.ArenaUnit.headers(),'Content-Type':'application/json',...(token ? {Authorization:`Bearer ${token}`} : {})},
    ...(body === undefined ? {} : {body:JSON.stringify(body)})});
  const payload = await response.json();
  if(isLeaving())throw new Error('正在退出登录，本页操作已停止。');
  if (!response.ok || response.status===202 || payload.code==='room_restoring') {const error=new Error(payload.code==='room_restoring'?'房间正在恢复，请稍候，正在自动重连。':payload.error || `请求失败 (${response.status})`);error.status=response.status;error.restoring=response.status===202||payload.code==='room_restoring';if(error.restoring)error.message+=' '+window.RoomRecovery.describe(payload.restoring);throw error;}
  return payload;
}

function saveSession(session) {
  state.session = session; localStorage.setItem(STORAGE, JSON.stringify(session));
  $('room-screen').hidden = false;
}

function showEntry() {
  state.session = null; state.room = null; localStorage.removeItem(STORAGE);
  location.href='/manage';
}

function seatCard(seat, ownId) {
  const classes = ['seat',seat.controller === 'AI' ? '' : 'human',seat.id === ownId ? 'mine' : ''].join(' ');
  const role = {generator:'发电侧',industrial:'直购企业',retail_customer:'零售用户',retailer:'售电公司',vpp:'虚拟电厂'}[seat.kind] || seat.kind;
  const zone = {west:'西部',central:'中部',east:'东部'}[seat.zone] || seat.zone;
  return `<div class="${classes}"><strong>${safe(seat.name)}</strong><span>${role} · ${safe(seat.size)} · ${safe(zone)}</span><span>${seat.kind === 'retail_customer' ? `由 ${safe(seat.retailer_id)} 代理` : seat.controller === 'AI' ? 'AI 决策' : safe(seat.controller)}${seat.client_count ? ` · ${seat.client_count} 家客户` : ''}</span></div>`;
}

function renderRoster(room) {
  const counts = room.roster_summary.counts;
  $('roster-summary').textContent = `${room.roster_summary.total} 个合成主体：发电 ${counts.generator}、工业用户 ${counts.industrial + counts.retail_customer}（其中零售客户 ${counts.retail_customer}）、售电公司 ${counts.retailer}、虚拟电厂 ${counts.vpp}。本月预置：${room.month_preset.label}。`;
  const query = $('seat-search').value.trim().toLowerCase(), kind = $('seat-kind').value;
  const matched = room.seats.filter((seat) => (kind === 'all' || seat.kind === kind) &&
    (!query || `${seat.name} ${seat.id} ${seat.archetype} ${seat.size}`.toLowerCase().includes(query)));
  const humans = matched.filter((seat) => seat.controller !== 'AI');
  const candidates = matched.filter((seat) => seat.controller === 'AI');
  let selected = candidates;
  if (!query && kind === 'all') {
    const groups = new Map();
    for (const seat of candidates) {
      const key = seat.kind === 'generator' || seat.kind === 'industrial' || seat.kind === 'retail_customer' ? seat.archetype : seat.kind;
      if (!groups.has(key)) groups.set(key,[]);
      groups.get(key).push(seat);
    }
    selected = [];
    while (selected.length < 60 && [...groups.values()].some((rows) => rows.length)) {
      for (const rows of groups.values()) if (rows.length && selected.length < 60) selected.push(rows.shift());
    }
  }
  const visible = [...humans,...selected.slice(0,Math.max(0,60-humans.length))];
  $('seat-visible-count').textContent = `匹配 ${matched.length} 家；当前显示 ${visible.length} 家。可按行业或主体编号筛选。`;
  $('seat-list').innerHTML = visible.map((seat) => seatCard(seat,room.viewer.seat_id)).join('');
}

function renderBook(room) {
  const day = state.selectedDay, period = state.selectedPeriod;
  const book = room.book.filter((order) => order.delivery_day === day && order.period === period);
  const row = (order, side) => `<div class="book-row ${side}"><span>${safe(room.seats.find((seat) => seat.id === order.seat_id)?.name || order.seat_id)}</span><b>${fmt(order.price,4)}</b><span>${fmt(order.remaining_mwh,3)} MWh</span></div>`;
  $('asks').innerHTML = book.filter((order) => order.side === 'sell').sort((a,b) => a.price-b.price).map((order) => row(order,'ask')).join('');
  $('bids').innerHTML = book.filter((order) => order.side === 'buy').sort((a,b) => b.price-a.price).map((order) => row(order,'bid')).join('');
  $('book-empty').textContent = book.length ? `${day} · ${String(period).padStart(2,'0')}:00 时段` : '该时段暂无公开委托。';
  const trades = room.recent_trades.slice(-12).reverse();
  $('room-trades').innerHTML = trades.length ? trades.map((trade) => `<div class="trade-row"><span>${safe(trade.delivery_day)} ${String(trade.period).padStart(2,'0')}:00</span><span>${safe(trade.buyer_id)} ← ${safe(trade.seller_id)}</span><strong>${fmt(trade.quantity_mwh,3)} MWh · ${fmt(trade.price,4)}</strong></div>`).join('') : '<p class="note">暂无成交。</p>';
}

function renderOwn(room) {
  const own = room.own;
  $('participant-panel').hidden = !own;
  if (!own) return;
  const seat = room.seats.find((item) => item.id === own.seat_id);
  $('own-seat-label').textContent = `${seat.name} · ${own.name} · 本月已用 ${own.actions_used} 次`;
  $('room-side').querySelector('[value="buy"]').disabled = own.side === 'sell';
  $('room-side').querySelector('[value="sell"]').disabled = own.side === 'buy';
  if (own.side !== 'both') $('room-side').value = own.side;
  const period = state.selectedPeriod;
  const forecast = own.forecast_mwh[period], position = own.positions_mwh[period];
  const settled = seat.side === 'sell' ? -own.total_yuan : own.total_yuan;
  $('own-summary').innerHTML = `规模：${safe(own.size)}（相对权重 ${fmt(own.size_weight,2)}）。下一个交割日 ${safe(room.earliest_delivery || '暂无')}，${String(period).padStart(2,'0')}:00 预计${seat.side === 'buy' ? '购电' : '发电'} ${forecast == null ? '—' : fmt(forecast,3)} MWh，持仓 ${position == null ? '—' : fmt(position,3)} MWh。剩余挂撤单 ${own.actions_remaining} 次。已交割${seat.side === 'sell' ? '收入' : '电费'} ${fmt(Math.abs(settled) < .005 ? 0 : settled,2)} 元。`;
  const tradeWindow=isTradeOpen(room);
  $('room-order-form').querySelector('button').disabled = !tradeWindow;
  $('own-orders').innerHTML = own.orders.length ? own.orders.slice(-20).reverse().map((order) => `<div class="order-row"><span>${safe(order.delivery_day)} ${String(order.period).padStart(2,'0')}:00 · ${order.side === 'buy' ? '买' : '卖'} ${fmt(order.price,4)} · 剩 ${fmt(order.remaining_mwh,3)}</span>${order.status === 'open' ? `<button class="secondary" data-cancel="${order.id}" type="button" ${tradeWindow?'':'disabled'}>撤单</button>` : `<span>${safe(order.status)}</span>`}</div>`).join('') : '<p class="note">尚无委托。</p>';
  $('room-portfolio').hidden = !own.portfolio_clients?.length;
  if (own.portfolio_clients?.length) $('room-portfolio').textContent = `代理 ${own.portfolio_clients.length} 家零售客户：${own.portfolio_clients.map((client) => client.name).join('、')}。批发购售电按组合负荷管理，客户不会重复出现在批发盘口。`;
  $('room-generator').hidden = own.kind !== 'generator';
  if (own.kind === 'generator') {
    $('room-generator-summary').textContent = `该机组占同类当前可用出力的 ${fmt((own.generation_share || 0)*100,1)}%；下一个交割日可用容量比例 ${fmt(own.generation_available_fraction,2)}。`;
    if (document.activeElement !== $('room-generator-fraction')) $('room-generator-fraction').value = own.generation_available_fraction;
    $('room-save-generator').disabled = !room.started || room.finished || !room.earliest_delivery;
  }
  $('room-factory').hidden = !own.production;
  $('room-vpp').hidden = own.kind !== 'vpp';
  if (own.kind === 'vpp') {
    $('room-vpp-fraction').max = Math.max(.01,own.vpp_control_fraction);
    $('room-vpp-curtail').disabled = !room.started || room.finished || own.vpp_control_fraction <= 0;
  }
  if (own.production) {
    const plan = own.production, telemetry = own.telemetry;
    $('room-production').textContent = `预计外购 ${fmt(plan.forecast_energy_mwh,2)} MWh；厂内光伏 ${fmt(plan.onsite_pv_mwh,2)} MWh、余热 ${fmt(plan.waste_heat_mwh,2)} MWh。${telemetry ? `表计已知 ${telemetry.visible_points}/${room.points_per_day} 点，已知外购 ${fmt(telemetry.observed_energy_mwh,2)} MWh，信息延迟 ${telemetry.delay_minutes} 分钟。` : '开赛后显示表计信息。'}`;
    $('room-plan').value = plan.mode;
    $('room-save-plan').disabled = !room.started || room.finished || !room.earliest_delivery;
    $('room-curtail').disabled = !room.started || room.finished || own.telemetry_mode !== 'iot' || plan.max_realtime_curtail_fraction <= 0;
  }
  $('own-settlements').innerHTML = own.settlements.length ? own.settlements.slice(-8).reverse().map((row) => `<div class="settlement-row"><span>${safe(row.delivery_day)} · ${seat.side === 'sell' ? '发电' : '表计'} ${fmt(Math.abs(row.actual_load_mwh),2)} MWh</span><strong>${seat.side === 'sell' ? '收入' : '费用'} ${fmt(seat.side === 'sell' ? -row.total_yuan : row.total_yuan,2)} 元</strong></div>`).join('') : '<p class="note">交割后出现逐日结算。</p>';
  const pointHeaders = $('own-point-rows').closest('table').querySelectorAll('thead th');
  pointHeaders[4].textContent = room.spot_settlement_mode === 'volume_difference' ? '实时量差电费' : '现货费';
  pointHeaders[5].textContent = room.spot_settlement_mode === 'volume_difference' ? '中长期合同电费' : '合同价差';
  $('own-point-rows').innerHTML = own.latest_point_rows.map((row) => `<tr><td>${String(Math.floor(row.point/room.points_per_period)).padStart(2,'0')}:${String((row.point%room.points_per_period)*(60/room.points_per_period)).padStart(2,'0')}</td><td>${fmt(Math.abs(row.meter_mwh),3)}</td><td>${fmt(row.spot_price_yuan_per_kwh,4)}</td><td>${fmt(row.net_contract_mwh,3)}</td><td>${fmt(row.spot_energy_yuan,2)}</td><td>${fmt(row.contract_adjustment_yuan,2)}</td><td>${fmt(row.recovery_charge_yuan || 0,2)}</td></tr>`).join('') || '<tr><td colspan="7">尚无结算点</td></tr>';
}

function render(room) {
  if(isLeaving()||(state.selectedDay&&room.selected_delivery_day!==state.selectedDay))return;
  state.room = room;
  restorePending();
  state.selectedDay = room.selected_delivery_day || state.selectedDay || room.earliest_delivery || room.month_end;
  if(state.followMaturity===null)state.followMaturity=state.selectedDay===room.earliest_delivery;
  if (state.selectedPeriod === null) {
    const forecast = room.own?.forecast_mwh || [];
    const laterActive = forecast.findIndex((quantity, period) => period >= 12 && quantity > 0.05);
    state.selectedPeriod = forecast[12] > 0.05 ? 12 : laterActive >= 0 ? laterActive : 12;
  }
  const route=new URL(location.href);route.searchParams.set('room',state.session.id);route.searchParams.set('delivery_day',state.selectedDay);route.searchParams.set('hour',state.selectedPeriod);history.replaceState(null,'',route);
  document.querySelectorAll('a[href="/room"]').forEach(link=>{link.href=`/room${route.search}`;});
  const enterpriseNav=$('nav-enterprise');if(enterpriseNav)enterpriseNav.href=`/enterprise${route.search}`;
  $('room-id-label').textContent = state.session.id;
  const worldLink=$('account-world');if(worldLink){worldLink.hidden=false;const target=new URLSearchParams({room:state.session.id,delivery_day:state.selectedDay,hour:String(state.selectedPeriod??12)});window.ArenaUnit.addTo(target);worldLink.href=`/enterprise?${target}`;}
  const manageLink=$('account-manage');if(manageLink){const target=new URLSearchParams({world:state.session.id,delivery_day:state.selectedDay,hour:String(state.selectedPeriod??12)});window.ArenaUnit.addTo(target);manageLink.href=`/manage?${target}`;}
  $('room-day').textContent = room.trading_day;
  const selectedUnavailable=!selectedDayTradable(room);
  $('room-status').textContent = `${marketLabel(room)} · 页面每3秒同步一次${selectedUnavailable?' · 所选交割日不可申报，草稿保留；请选择有效交割日。':''}`;
  const next=$('room-next');
  if(next)next.textContent=!room.own?'组织者当前查看全场盘口；成员用各自账号与主体交易。':!room.started?'主体已就绪，等待组织者开赛；企业工作台可对照计划与合同，交割后产生账单。':room.finished?'本局已结束；交易结果查询查看账单，企业工作台查看赛后复盘。':selectedUnavailable?(state.followMaturity?'所选交割日不可申报，草稿保留；关闭草稿后可跟随最新交割日，或手动选择有效交割日。':'所选交割日不可申报，草稿保留；请手动选择有效交割日。'):marketState(room)==='open'?'选择交割日和小时申报；申报不等于成交，“我的交易信息”查看委托、成交与撤销。':'当前不可申报；可查看已有委托、成交与交易结果，等待组织者推进。';
  const clockNode=$('room-clock-status');
  if(room.clock){
    const c=room.clock,phase=({waiting:'待开赛',preparation:'开赛准备',trading:'交易阶段',delivery:'交割阶段',review:'复盘与结算'})[c.phase]||'状态待核';
    const rawSeconds=c.phase==='trading'?c.phase_remaining_seconds:c.remaining_seconds;
    const remain=rawSeconds==null?'—':`${Math.floor(Math.max(0,Math.ceil(Number(rawSeconds)))/60)}分${String(Math.max(0,Math.ceil(Number(rawSeconds)))%60).padStart(2,'0')}秒`;
    const timing=c.mode==='manual'?'手动（无自动计时）':`${c.running?'仿真运行中':'已暂停'} · 阶段剩余 ${remain}`;
    const marketPhase=!room.started&&!room.finished?'待开赛 · 等待组织者开赛，开赛后可申报':marketLabel(room);
    clockNode.textContent=`${marketPhase} · ${timing} · ${c.trade_step??0}/20 步 · 仿真 ${c.simulated_trading_time||'—'}${marketState(room)==='open'?' · 暂停仅冻结时间，连续竞价仍按有效对手盘撮合；集中竞价需组织者统一出清。':''}${c.error?` · 错误：${c.error}`:''}`;
    clockNode.hidden=false;
  }else clockNode.hidden=true;
  $('room-my-trades').hidden = !room.own;
  $('room-my-trades').disabled = !room.own;
  $('room-bulk').hidden = !room.own;
  $('room-bulk').disabled = !canPrepareOrder(room);
  $('fusion-room-unit').value = room.own ? (room.seats.find(seat=>seat.id===room.own.seat_id)?.name || room.own.seat_id) : '全场盘口（观察）';
  const used=room.own?.actions_used ?? 0, remaining=room.own?.actions_remaining ?? 0;
  $('room-action-usage').innerHTML=room.own?`<span>本月申报限制：${used+remaining}</span><span>已申报/撤销笔数：${used}</span><span>剩余申报/撤销笔数：${remaining}</span>`:'组织者 · 全场盘口';
  window.TrainingStatus.render(room);
  renderSourceDepth(room);
  $('stat-phase').textContent = marketLabel(room);
  $('stat-point').textContent = `${room.current_point} / ${room.points_per_day}`;
  $('stat-price').textContent = room.latest_spot?.prices.length ? `${fmt(room.latest_spot.prices.at(-1),4)} 元/kWh` : '尚未公布';
  $('stat-delivery').textContent = room.earliest_delivery || '本月已无新交割';
  renderRoster(room);
  renderDeliveryTabs(room);
  $('book-day').min = room.start_day;
  $('book-day').max = room.training_end_day||room.month_end;
  $('book-day').value = state.selectedDay;
  $('book-day').disabled = false;
  $('book-period').value = state.selectedPeriod;
  $('grid-status').textContent = room.latest_grid ? `西—中线路 ${fmt(room.latest_grid.west_to_central_mw,2)} MW，东—中线路 ${fmt(room.latest_grid.east_to_central_mw,2)} MW；限供 ${fmt(room.latest_grid.unmet_balance_mw,2)} MW。` : '推进15分钟后显示线路与供需状态。';
  const prices = room.latest_spot?.prices || [];
  $('spot-history').innerHTML = prices.map((price) => `<i title="${fmt(price,4)} 元/kWh" style="height:${Math.max(4,Math.min(100,(price-.08)/.57*100))}%"></i>`).join('');
  renderBook(room); renderOwn(room);
  renderFusionRoom(room);
  refreshQuickTradeContext();
  if (window.renderRoomPage) window.renderRoomPage();
  refreshOrderModal();
}

function renderDeliveryTabs(room) {
  const start=room.earliest_delivery || room.month_end;
  const days=[];
  for(let day=new Date(`${start}T00:00:00Z`),end=new Date(`${room.month_end}T00:00:00Z`);day<=end;day.setUTCDate(day.getUTCDate()+1))days.push(day.toISOString().slice(0,10));
  if(!days.includes(state.selectedDay) && state.selectedDay)days.push(state.selectedDay);
  days.sort();
  const trading=room.trading_day;
  $('delivery-tabs').innerHTML=days.map(day=>`<button type="button" data-delivery-day="${day}" class="${day===state.selectedDay?'active':''}" aria-label="交割日 ${day}${day===state.selectedDay?'，已选中':''}" aria-current="${day===state.selectedDay?'date':'false'}"><span class="delivery-desktop">${trading.slice(0,4)}年${trading.slice(5,7)}月${trading.slice(8,10)}日滚动交易(${day})</span><span class="delivery-mobile">交割 ${Number(day.slice(5,7))}/${Number(day.slice(8,10))}</span></button>`).join('');
}

function renderFusionRoom(room) {
  const day=state.selectedDay;
  $('fusion-room-day').value=day;
  $('fusion-room-day').min=room.start_day;
  $('fusion-room-day').max=room.training_end_day||room.month_end;
  $('fusion-room-day').disabled=false;
  const own=room.own;
  const hours=Array.from({length:24},(_,hour)=>{
    const orders=room.book.filter(order=>order.delivery_day===day&&order.period===hour);
    const bids=orders.filter(order=>order.side==='buy').sort((a,b)=>b.price-a.price);
    const asks=orders.filter(order=>order.side==='sell').sort((a,b)=>a.price-b.price);
    const depth=(list,index,side)=>{const order=list[index];return `<td class="${side}">${order?`${fmt(order.price*1000,3)}<small>${fmt(order.remaining_mwh,3)}</small>`:'—'}</td>`;};
    const last=(room.latest_trades_by_period||room.recent_trades).filter(trade=>trade.delivery_day===day&&trade.period===hour).at(-1);
    const open=(own?.orders||[]).filter(order=>order.market_type!=='auction'&&order.delivery_day===day&&order.period===hour&&order.status==='open');
    const canTrade=!!own&&isTradeOpen(room),canDraft=!!own&&canPrepareOrder(room);
    const unavailable=!own?'管理员不占用交易主体':!room.started?'比赛尚未开始':!isScheduledTradingDay(room)?'非交易日，当前休市':'当前不能交易';
    const compactQuote=(list,label,side)=>`<span class="${side}"><b>${label}</b> ${list[0]?`${fmt(list[0].price*1000,3)} / ${fmt(list[0].remaining_mwh,3)}`:'—'}</span>`;
    return `<tr data-row-hour="${hour}" class="${state.selectedPeriod===hour?'selected-period':''}"><td><span class="period-tag" data-depth-hour="${hour}" tabindex="0" role="button">${String(hour).padStart(2,'0')}:00-${String(hour+1).padStart(2,'0')}:00</span><span class="market-compact last-price">最新 ${last?fmt(last.price*1000,1):'—'}</span></td><td><span class="market-full">${last?fmt(last.price*1000,1):'—'}</span><span class="market-compact compact-book">${compactQuote(bids,'买','bid')}${compactQuote(asks,'卖','ask')}</span></td>${[0,1,2].map(i=>depth(bids,i,'bid')).join('')}${[0,1,2].map(i=>depth(asks,i,'ask')).join('')}<td>${own?`${fmt(own.positions_mwh?.[hour],3)}<small>${fmt(own.positions_mwh?.[hour],3)}</small>`:'—'}</td><td>${own?fmt(open.reduce((sum,order)=>sum+order.remaining_mwh,0),3):'—'}</td><td><span class="market-full">${own?fmt(own.available_buy_mwh?.[hour],3):'—'}</span><span class="market-compact compact-capacity"><span>买 ${own?fmt(own.available_buy_mwh?.[hour],3):'—'}</span><span>卖 ${own?fmt(own.available_sell_mwh?.[hour],3):'—'}</span></span></td><td>${own?fmt(own.available_sell_mwh?.[hour],3):'—'}</td><td class="trade-actions"><button class="quick-buy" type="button" data-room-trade="${hour}" aria-label="${hour} 时段快速申报" title="${canDraft?'快速申报（盘前可填写草稿）':unavailable}" ${canDraft?'':'disabled'}><span class="source-icon" aria-hidden="true">&#xe7a0;</span><span class="action-label">申报</span></button><button class="quick-cancel" type="button" data-room-cancel="${hour}" aria-label="${hour} 时段快速撤销" title="${canTrade?'快速撤销':unavailable}" ${canTrade?'':'disabled'}><span class="source-icon" aria-hidden="true">&#xe7a2;</span><span class="action-label">撤单</span></button></td></tr>`;
  });
  $('fusion-room-body').innerHTML=hours.join('');
}

function closeFusionModal(){ state.orderModal=null; $('fusion-room-modal').hidden=true; $('fusion-room-modal').classList.remove('cancel','bulk','my-trades'); $('fusion-room-modal-content').replaceChildren(); }
function showFusionModal(title,html,cancel=false){state.orderModal=null;$('fusion-room-modal-title').textContent=title;$('fusion-room-modal-content').innerHTML=html;$('fusion-room-modal').classList.toggle('cancel',cancel);$('fusion-room-modal').hidden=false;}
function quickTradeSnapshot(hour){
  const room=state.room,own=room.own,day=state.selectedDay;
  if(!own)return null;
  const forecast=Number(own.forecast_mwh?.[hour]||0),position=Number(own.positions_mwh?.[hour]||0);
  const seller=own.side==='sell',gap=Math.max(0,forecast+(seller?position:-position)),gapLabel=seller?'基准未覆盖发电量 max(0,预测量＋净合同)':'基准购电缺口 max(0,预测量−净合同)',availableBuy=Number(own.available_buy_mwh?.[hour]||0),availableSell=Number(own.available_sell_mwh?.[hour]||0);
  const rules=state.meta?.default_rules;
  const priceRange=rules&&(!room.rules_version||rules.version===room.rules_version)
    ? `${fmt(rules.fusion_price_min*1000,1)}–${fmt(rules.fusion_price_max*1000,1)} 元/MWh`
    : '本场价格范围由服务端规则校验';
  const priceMin=rules&&(!room.rules_version||rules.version===room.rules_version)?rules.fusion_price_min*1000:'';
  const priceMax=rules&&(!room.rules_version||rules.version===room.rules_version)?rules.fusion_price_max*1000:'';
  const sideNote=own.side==='buy'
    ? '当前主体仅可买入，不可卖出；买入申报不得超过可买量和本场容量规则。'
    : own.side==='sell'
      ? '卖出申报不得超过可卖量和本场容量规则。'
      : '该主体可双向交易；申报量仍受对应的可买量/可卖量及本场容量规则约束。';
  const book=room.book.filter(order=>order.delivery_day===day&&order.period===hour)
    .sort((a,b)=>a.side===b.side?(a.side==='buy'?b.price-a.price:a.price-b.price):a.side==='buy'?-1:1);
  const sourceFor=order=>{
    const controller=room.seats.find(seat=>seat.id===order.seat_id)?.controller;
    return controller==='AI'?'策略 AI':controller?`真人：${safe(controller)}`:'来源未知';
  };
  const bookRows=book.length?book.map(order=>`<div style="display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 10px;padding:7px 0;border-bottom:1px solid #ebeef5;overflow-wrap:anywhere"><span>${order.side==='buy'?'买入':'卖出'} · ${safe(room.seats.find(seat=>seat.id===order.seat_id)?.name||order.seat_id)} · ${sourceFor(order)}</span><span>${fmt(order.price*1000,1)} 元/MWh</span><span>${fmt(order.remaining_mwh,3)} MWh</span><span>公开未成交量</span></div>`).join(''):'<p style="margin:6px 0;color:#909399">该时段暂无公开委托。</p>';
  const contextCell=(label,value)=>`<div style="min-width:0;padding:7px 8px;border:1px solid #ebeef5;border-radius:3px;overflow-wrap:anywhere"><span style="display:block;color:#909399;font-size:12px">${label}</span><strong>${value}</strong></div>`;
  return {day,own,forecast,position,gap,gapLabel,availableBuy,availableSell,priceRange,priceMin,priceMax,sideNote,bookRows,contextCell};
}
function openRoomTrade(hour){
  if(state.pendingAttempt){openPendingAttempt();return;}
  if(!state.room?.own||!canPrepareOrder(state.room)||state.busy)return;
  const {day,own,forecast,position,gap,gapLabel,availableBuy,availableSell,priceRange,priceMin,priceMax,sideNote,bookRows,contextCell}=quickTradeSnapshot(hour);
  const sides=['buy','sell'];
  showFusionModal(`${day} ${String(hour).padStart(2,'0')}:00–${String(hour+1).padStart(2,'0')}:00 申报`,
    `<form id="room-quick-form" data-hour="${hour}" data-day="${day}" data-buy-cap="${availableBuy}" data-sell-cap="${availableSell}" data-price-min="${priceMin}" data-price-max="${priceMax}"><div class="quick-form-fields"><div id="room-quick-context" hidden></div><div id="room-quick-book" hidden></div><p id="room-quick-snapshot" hidden></p><div class="quick-line"><label>交易方向：</label><div class="side-options">${sides.map(value=>`<label><input type="radio" name="room-quick-side" value="${value}" required ${own.side!=='both'&&own.side!==value?'disabled':''}><span>${value==='buy'?'买入':'卖出'}</span></label>`).join('')}</div></div><div class="quick-line"><label for="room-quick-qty">日电量：</label><div class="step-field"><input id="room-quick-qty" type="number" min="0.001" step="0.001" required><span>MWh</span><button type="button" data-step-target="room-quick-qty" data-step="-0.1" aria-label="减少日电量">-</button><button type="button" data-step-target="room-quick-qty" data-step="0.1" aria-label="增加日电量">+</button><em>x 1 天</em></div></div><div class="quick-line"><label for="room-quick-total">总电量：</label><div class="step-field"><input id="room-quick-total" readonly><span>MWh</span></div></div><div class="quick-line"><label for="room-quick-price">电价：</label><div class="step-field"><input id="room-quick-price" type="number" min="${priceMin||0.001}" ${priceMax?`max="${priceMax}"`:''} placeholder="${priceMin||''}-${priceMax||''}" step="0.001" required><span>元/MWh</span><button type="button" data-step-target="room-quick-price" data-step="-1" aria-label="降低电价">-</button><button type="button" data-step-target="room-quick-price" data-step="1" aria-label="提高电价">+</button></div></div><p id="room-quick-window" class="query-note" role="status"></p><p id="room-quick-feedback" role="status" aria-live="polite" class="bulk-feedback"></p></div><div class="modal-actions"><button type="button" data-modal-close>取消</button><button type="submit" ${state.busy?'disabled':''}>确 定</button></div></form>`);
  refreshQuickTradeContext();
}

function refreshQuickTradeContext(){
  if(isLeaving())return;
  const bulk=$('room-bulk-form');if(bulk){bulk.querySelector('[type=submit]').disabled=!!state.pendingAttempt||state.busy||!isTradeOpen(state.room);if(state.syncUnavailable||!selectedDayTradable(state.room))$('bulk-feedback').textContent='所选交割日尚未同步或不可申报，草稿保留；请核对有效交割日。';else if(marketState(state.room)==='preparation')$('bulk-feedback').textContent='盘前准备：可填写草稿，十点正式开盘后方可申报；草稿不占排队顺序。';else if(!isTradeOpen(state.room))$('bulk-feedback').textContent='当前交易窗口已关闭，草稿保留。';}
  const form=$('room-quick-form');if(!form)return;
  const aligned=form.dataset.day===state.selectedDay&&state.room?.selected_delivery_day===form.dataset.day;
  form.dataset.ready=String(aligned&&!state.syncUnavailable&&isTradeOpen(state.room));
  if(aligned){const q=quickTradeSnapshot(Number(form.dataset.hour));if(q){form.dataset.buyCap=q.availableBuy;form.dataset.sellCap=q.availableSell;form.dataset.priceMin=q.priceMin;form.dataset.priceMax=q.priceMax;$('room-quick-price').min=String(q.priceMin||.001);if(q.priceMax)$('room-quick-price').max=String(q.priceMax);else $('room-quick-price').removeAttribute('max');const cell=q.contextCell;
    $('room-quick-context').innerHTML=cell('预测量',`${fmt(q.forecast,3)} MWh`)+cell('净合同（正买、负卖）',`${fmt(q.position,3)} MWh`)+cell(q.gapLabel,`${fmt(q.gap,3)} MWh`)+cell('可买量（申报上限）',`${fmt(q.availableBuy,3)} MWh`)+cell('可卖量（申报上限）',`${fmt(q.availableSell,3)} MWh`)+cell('合规申报价格范围',q.priceRange);
    $('room-quick-book').innerHTML=q.bookRows;
    $('room-quick-snapshot').textContent=`最后成功同步 ${new Date().toLocaleTimeString('zh-CN')}；公开报价会变化，不保证成交。暂停仅冻结时间，合法窗口的连续竞价仍实时撮合。`;
  }}
  $('room-quick-window').textContent=form.dataset.ready==='true'?'':state.syncUnavailable||!selectedDayTradable(state.room)?'所选交割日尚未同步或不可申报，草稿保留；请核对有效交割日。':marketState(state.room)==='preparation'?'盘前准备：先填好量价，十点开盘后点击确定；草稿不占排队顺序。':'当前窗口已关闭，草稿保留；请重新核对后申报。';
  updateQuickTradeForm(form);
}

function updateQuickTradeForm(form){
  const side=form.querySelector('input[name="room-quick-side"]:checked')?.value;
  const cap=Number(form.dataset[side==='sell'?'sellCap':'buyCap']||0);
  const quantity=$('room-quick-qty');
  quantity.max=String(cap);
  quantity.placeholder=side?`${side==='sell'?'可卖':'可买'} ${fmt(cap,3)}`:'';
  if($('room-quick-total'))$('room-quick-total').value=quantity.value?fmt(quantity.value,3):'';
  quantity.setCustomValidity(Number(quantity.value)>cap?'申报电量超过本时段可交易量。':'');
  const submit=form.querySelector('[type="submit"]');
  if(submit)submit.disabled=!!state.pendingAttempt||state.busy||form.dataset.ready!=='true'||!side||cap<=0;
}
function ownModalScope(){return state.session?.id&&state.room?.own?.seat_id&&state.username?JSON.stringify([state.session.id,state.room.own.seat_id,state.username]):null;}
function modalScroll(){return [...document.querySelectorAll('.fusion-room-dialog,.my-trades-list,.my-trades-table-scroll,.cancel-table-scroll')].map(node=>({node,left:node.scrollLeft,top:node.scrollTop}));}
function restoreModalScroll(saved){saved.forEach(({node,left,top})=>{if(node.isConnected){node.scrollLeft=left;node.scrollTop=top;}});}
function refreshOrderModal(){
  const ctx=state.orderModal;if(!ctx||isLeaving())return;
  if(ctx.scope!==ownModalScope()){closeFusionModal();return;}
  if(ctx.kind==='cancel')openRoomCancel(ctx.hour,true);
  if(ctx.kind==='trades')openMyTrades(true,'',true);
}
function openRoomCancel(hour,preserve=false){
  if(isLeaving()||!state.room?.own)return;
  const scope=ownModalScope(),previous=state.orderModal;
  if(!scope)return;
  const reuse=preserve&&previous?.kind==='cancel'&&previous.scope===scope&&!!$('cancel-orders-body');
  const ctx=reuse?previous:{kind:'cancel',scope,hour,day:state.selectedDay,records:new Map()};
  const selected=new Set(reuse?[...document.querySelectorAll('.cancel-order:checked')].map(input=>input.value):[]);
  const current=(state.room.own.orders||[]).filter(order=>order.market_type!=='auction'&&order.delivery_day===ctx.day&&order.period===ctx.hour);
  const records=new Map(current.map(order=>[String(order.id),{...order}]));
  for(const id of selected)if(!records.has(id)&&ctx.records.has(id))records.set(id,{...ctx.records.get(id),status:'unavailable'});
  const orders=[...records.values()].filter(order=>order.status==='open'||selected.has(String(order.id)));
  ctx.records=records;
  const seat=state.room.seats.find(item=>item.id===state.room.own.seat_id)?.name||state.room.own.seat_id;
  const status=order=>({open:order.remaining_mwh<order.quantity_mwh?'部分成交':'未成交',filled:'全部成交，不可撤',cancelled:'已撤销',expired:'已到期',unavailable:'记录待核查，不可撤'})[order.status]||'不可撤';
  const rows=orders.length?orders.map(order=>`<tr data-order-id="${order.id}"><td><label><input type="checkbox" class="cancel-order" value="${order.id}" aria-label="选择委托 ${order.id}，${order.side==='buy'?'买入':'卖出'}，${fmt(order.price*1000,3)} 元每MWh，剩余 ${fmt(order.remaining_mwh,3)} MWh" ${selected.has(String(order.id))?'checked':''} ${order.status!=='open'&&!selected.has(String(order.id))?'disabled':''}><small>#${order.id}</small></label></td><td>${safe(seat)}</td><td>${String(ctx.hour).padStart(2,'0')}:00</td><td>${order.side==='buy'?'买入':'卖出'}</td><td>${fmt(order.quantity_mwh,3)}</td><td>${fmt(order.price*1000,3)}</td><td>${fmt(order.remaining_mwh,3)}</td><td>${status(order)}</td></tr>`).join(''):'<tr><td colspan="8">当前时段没有可撤销的委托</td></tr>';
  const saved=reuse?modalScroll():[];
  if(reuse)$('cancel-orders-body').innerHTML=rows;
  else showFusionModal('快速撤销',`<div class="cancel-list"><p class="cancel-context">${safe(seat)} · 交割 ${safe(ctx.day)} · ${String(ctx.hour).padStart(2,'0')}:00</p><p class="table-scroll-hint cancel-scroll-hint">左右滑动核对量价；选择列和委托编号固定在左侧。</p><p id="room-modal-feedback" role="status" aria-live="polite" class="bulk-feedback"></p><div class="cancel-table-scroll"><table><colgroup>${[52,192,60,52,86,100,100,96].map(width=>`<col style="width:${width}px">`).join('')}</colgroup><thead><tr><th>选择</th><th>交易主体</th><th>时段</th><th>方向</th><th>电量<br>(MWh)</th><th>报价<br>(元/MWh)</th><th>未成交电量<br>(MWh)</th><th>状态</th></tr></thead><tbody id="cancel-orders-body">${rows}</tbody></table></div><div class="cancel-footer"><p id="cancel-selection-summary" role="status" aria-live="polite"></p><div class="modal-actions"><button type="button" data-modal-close>关闭</button><button type="button" class="primary" id="room-cancel-confirm">撤销选中</button></div></div></div>`,true);
  state.orderModal=ctx;updateCancelSelection();restoreModalScroll(saved);
}
function updateCancelSelection(){
  const ctx=state.orderModal;if(ctx?.kind!=='cancel'||ctx.scope!==ownModalScope()||!$('cancel-selection-summary'))return;
  const selected=[...document.querySelectorAll('.cancel-order:checked')].map(input=>ctx.records.get(input.value));
  const valid=selected.every(order=>order?.status==='open');
  $('cancel-selection-summary').textContent=selected.length?`已选 ${selected.length} 笔：`+selected.map(order=>order?`#${order.id} ${order.side==='buy'?'买入':'卖出'} · 价格 ${fmt(order.price*1000,3)} 元/MWh · 剩余 ${fmt(order.remaining_mwh,3)} MWh${order.status==='open'?'':'（当前不可撤，请取消此项选择）'}`:'记录待核查，当前不可撤').join('；'):'请选择要撤销的委托；核对编号、价格与剩余电量后确认。';
  $('room-cancel-confirm').disabled=isLeaving()||state.busy||state.syncUnavailable||marketState(state.room)!=='open'||ctx.day<state.room.earliest_delivery||ctx.day>state.room.month_end||!selected.length||!valid;
}

async function fetchRoom(day=state.selectedDay) {
  const path=`/api/rooms/${state.session.id}`;
  return await api(path+(day?`?delivery_day=${encodeURIComponent(day)}`:''));
}

async function refresh() {
  if (isLeaving() || !state.session || state.busy) return false;
  if (state.polling) return state.readSettled;
  state.polling = true;
  state.readSettled = (async () => {
    let context;
    const sameContext=()=>context&&!isLeaving()&&state.session===context.session&&state.session?.id===context.room&&state.session?.token===context.token&&state.username===context.username&&state.room?.own?.seat_id===context.actor&&(state.revision||0)===context.revision;
    const sameSelection=()=>context.day===state.selectedDay&&context.selectionRevision===(state.selectionRevision||0);
    try {
      while(!isLeaving()&&state.session&&!state.busy){
        context={session:state.session,room:state.session.id,token:state.session.token,username:state.username,actor:state.room?.own?.seat_id,revision:state.revision||0,day:state.selectedDay,selectionRevision:state.selectionRevision||0};
        let room;
        try{room=await fetchRoom(context.day);}
        catch(error){
          if(!sameContext()||state.busy)return false;
          // A failed obsolete read must not overwrite the newer selection's status.
          if(!sameSelection())continue;
          throw error;
        }
        if(!sameContext()||state.busy)return false;
        if(!sameSelection())continue;
        if(context.day&&room.selected_delivery_day!==context.day)throw new Error('交割日快照不一致，请重新同步。');
        if(shouldFollowMaturity(room)){
          state.selectedDay=room.earliest_delivery;
          state.selectionRevision=(state.selectionRevision||0)+1;
          lockDeliverySelection();
          // Never relabel the old day's capacity. Only a complete target-day
          // snapshot may be rendered; a failed target read leaves the lock set.
          continue;
        }
        const snapshot=JSON.stringify(room),unchanged=!state.syncUnavailable&&state.room===state.lastPolledRoom&&snapshot===state.lastPolledSnapshot;
        state.syncUnavailable=false;if($('notice').dataset.source==='sync')$('notice').classList.remove('show');
        if(unchanged){if(window.renderRoomPage)window.renderRoomPage();}
        else {context.actor=room.own?.seat_id;render(room);state.lastPolledRoom=state.room;state.lastPolledSnapshot=snapshot;}
        return true;
      }
      return false;
    } catch (error) { if(!sameContext())return false;state.syncUnavailable=true;const text=error.restoring?error.message:'连接中断，正在自动重连；当前显示上次同步，操作暂不可用。';$('room-status').textContent=text;document.querySelectorAll('[data-room-trade],[data-room-cancel],#room-bulk,[data-info-cancel],#room-cancel-confirm,#room-order-form button,#auction-form [type=submit]').forEach(button=>{button.disabled=true;});refreshQuickTradeContext();notice(text,true,'sync');return false; }
    finally { state.polling=false; }
  })();
  return state.readSettled;
}

function lockDeliverySelection(){
  state.syncUnavailable=true;
  $('room-status').textContent='正在同步所选交割日，操作暂不可用；草稿保留。';
  document.querySelectorAll('[data-room-trade],[data-room-cancel],#room-bulk,[data-info-cancel],#room-cancel-confirm,#room-order-form button,#auction-form [type=submit]').forEach(button=>{button.disabled=true;});
  refreshQuickTradeContext();
}

async function selectDeliveryDay(day) {
  if(isLeaving())return;
  state.selectedDay=day;
  state.followMaturity=validDeliveryDate(day)&&day===state.room?.earliest_delivery;
  state.selectionRevision=(state.selectionRevision||0)+1;
  const route=new URL(location.href);route.searchParams.set('delivery_day',day);history.replaceState(null,'',route);
  lockDeliverySelection();
  await refresh();
}

function operationFeedback(text,error=false){
  if(isLeaving())return;
  state.lastActionMessage=text;
  const target=$('room-quick-feedback')||$('bulk-feedback')||$('room-modal-feedback');
  if(target){target.textContent=text;target.classList.toggle('error',error);}else notice(text,error);
}
function pendingKey(room=state.session?.id,actor=state.room?.own?.seat_id,username=state.username){return room&&actor&&username?'arena-pending-order-v1:'+encodeURIComponent(room)+':'+encodeURIComponent(actor)+':'+encodeURIComponent(username):null;}
function persistPending(){const p=state.pendingAttempt,key=pendingKey(p?.room,p?.actor,p?.username);if(!p||!key)return false;try{localStorage.setItem(key,JSON.stringify({version:1,room:p.room,actor:p.actor,username:p.username,status:p.status,day:p.day,period:p.period,request_id:p.request_id,checked:!!p.checked}));return true;}catch{return false;}}
function clearPending(){const p=state.pendingAttempt;if(!p)return true;try{localStorage.removeItem(pendingKey(p.room,p.actor,p.username));state.pendingAttempt=null;return true;}catch{p.status='unknown';p.checked=false;return false;}}
function restorePending(){
  const key=pendingKey();if(!key)return;
  if(state.pendingAttempt&&(state.pendingAttempt.room!==state.session.id||state.pendingAttempt.actor!==state.room.own.seat_id||state.pendingAttempt.username!==state.username))state.pendingAttempt=null;
  if(state.pendingAttempt)return;
  try{const p=JSON.parse(localStorage.getItem(key)||'null');if(p&&p.version===1&&p.room===state.session.id&&p.actor===state.room.own.seat_id&&p.username===state.username){state.pendingAttempt={...p,status:'unknown',checked:false};persistPending();}}
  catch{state.pendingAttempt={room:state.session.id,actor:state.room.own.seat_id,username:state.username,status:'unknown',checked:false};}
}
function openPendingAttempt(){
  if(isLeaving())return;
  const attempt=state.pendingAttempt;if(!attempt)return;
  if(attempt.status==='submitting'){operationFeedback('正在提交，请等待结果；当前申报不可重复发送。');return;}
  showFusionModal('申报结果待核查',`<div class="pending-attempt"><p role="status" aria-live="polite">本次申报响应未确认。旧草稿已锁定；请查看真实订单、成交及机会，不要重复提交。</p><p>交割日 ${safe(attempt.day||'')}；关联结果需本人核对，不能根据相似量价确认唯一委托。</p><p id="pending-read-feedback" role="status" aria-live="polite"></p><div class="modal-actions"><button type="button" id="pending-read">刷新核查</button><button type="button" id="pending-my-trades">查看本人交易信息</button><button type="button" id="pending-end" ${attempt.checked&&!state.busy?'':'disabled'}>结束本次待核查，开始新申报</button><button type="button" data-modal-close>关闭</button></div></div>`);
}
async function act(action, body={}) {
  if(isLeaving())return false;
  const receiptedTrade=['orders','orders-batch','cancel','cancel-period'].includes(action);
  const submittingOrder=receiptedTrade||action==='auction-submit';
  if(submittingOrder){restorePending();if(state.pendingAttempt){openPendingAttempt();return false;}}
  if (!state.session || state.busy || state.syncUnavailable) return false;
  if(receiptedTrade)body={...body,request_id:body.request_id||Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')};
  state.busy = true;
  if(submittingOrder){state.pendingAttempt={request_id:body.request_id,status:'submitting',room:state.session.id,actor:state.room?.own?.seat_id,username:state.username,day:body.delivery_day||body.orders?.[0]?.delivery_day,period:body.period??body.orders?.[0]?.period,checked:false};if(!persistPending()){state.pendingAttempt=null;state.busy=false;operationFeedback('无法保存本次待核查状态，尚未发送申报；请恢复浏览器存储后重试。',true);return false;}}
  state.revision = (state.revision || 0) + 1;
  const requestContext={room:state.session.id,actor:state.room?.own?.seat_id,username:state.username};
  const sameContext=()=>!isLeaving()&&state.session?.id===requestContext.room&&state.room?.own?.seat_id===requestContext.actor&&state.username===requestContext.username;
  let accepted=false;const controls=[...document.querySelectorAll('#fusion-room-modal-content input,#fusion-room-modal-content select,#fusion-room-modal-content button:not([data-modal-close])')].map(node=>({node,disabled:node.disabled}));controls.forEach(({node})=>{node.disabled=true;});
  operationFeedback(action.startsWith('cancel')?'正在撤销，请等待结果…':'正在提交，请等待结果…');
  try { const response=await api(`/api/rooms/${requestContext.room}/${action}`,{...body,observation_version:state.room?.observation_version});accepted=true;
    if(!sameContext())return true;
    try{
      // POST already returns an authoritative snapshot. Reuse it only for the
      // same member and selected day; far-date actions still fetch that day.
      let snapshot=response,day;
      do {
        day=state.selectedDay;
        if(!snapshot?.viewer||snapshot.viewer.seat_id!==requestContext.actor||snapshot.selected_delivery_day!==day)snapshot=await fetchRoom(day);
      } while(sameContext()&&day!==state.selectedDay);
      if(!sameContext())return true;
      state.syncUnavailable=false;render(snapshot);if(submittingOrder&&!clearPending())operationFeedback('委托已提交并同步；待核查状态未能清理，请重新核查。',true);operationFeedback(action.startsWith('cancel')?'委托已撤销。':'委托已提交。');}
    catch(error){if(submittingOrder&&state.pendingAttempt){state.pendingAttempt.status='unknown';state.pendingAttempt.checked=false;persistPending();}state.syncUnavailable=true;operationFeedback('操作已提交；房间同步尚未完成，请刷新核对，不要重复提交。',true);}
    return true;
  }
  catch (error) { const unknown=!(error.status===202&&error.restoring)&&(!error.status||error.status>=500||error.restoring);if(submittingOrder&&state.pendingAttempt){if(unknown&&!(error.status===202&&error.restoring&&!accepted)){state.pendingAttempt.status='unknown';state.pendingAttempt.checked=false;persistPending();}else clearPending();}operationFeedback(unknown?'响应尚未确认，请刷新核对实际结果，不要重复提交。':`服务端拒绝：${error.message}`,true);return accepted; }
  finally { state.busy=false;controls.forEach(({node,disabled})=>{if(node.isConnected&&!isLeaving())node.disabled=disabled||!!state.syncUnavailable;});if(!isLeaving())updateCancelSelection();refreshQuickTradeContext(); }
}

function download(name, payload) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}));
  const link = document.createElement('a'); link.href=url; link.download=name; document.body.append(link);link.click();link.remove();
  setTimeout(() => URL.revokeObjectURL(url),1000);
}

$('leave-room').addEventListener('click',showEntry);
$('nav-search').addEventListener('input',event=>{const query=event.target.value.trim();document.querySelectorAll('.system-sidebar .nav-item').forEach(link=>{link.hidden=!!query&&!link.textContent.includes(query);});document.querySelectorAll('.source-nav-group').forEach(group=>{group.hidden=![...group.querySelectorAll('.nav-item')].some(link=>!link.hidden);});});
$('room-logout').addEventListener('click',()=>window.TrainingOperation.logout({token:sessionStorage.getItem('arena-management-token'),stop:()=>{clearInterval(roomTimer);state.revision=(state.revision||0)+1;document.querySelectorAll('button,input,select').forEach(node=>{node.disabled=true;});},feedback:text=>{$('room-status').textContent=text;notice(text,false,'logout',true);}}));
$('room-refresh').addEventListener('click',async()=>{if(await refresh())notice('盘口已刷新');});
$('room-details-toggle').addEventListener('click',()=>{const box=$('room-detail-box');box.hidden=!box.hidden;$('room-screen').classList.toggle('detail-open',!box.hidden);$('room-details-toggle').textContent=box.hidden?'展开详细信息':'收起详细信息';$('room-details-toggle').setAttribute('aria-expanded',String(!box.hidden));renderSourceDepth(state.room);});
$('room-depth-toggle').addEventListener('click',()=>{const full=$('fusion-room-panel').classList.toggle('market-depth');$('room-depth-toggle').textContent=full?'简洁盘口':'完整盘口';$('room-depth-toggle').setAttribute('aria-pressed',String(full));document.querySelector('.fusion-room-scroll').scrollLeft=0;});
$('delivery-tabs').addEventListener('click',async event=>{const button=event.target.closest('[data-delivery-day]');if(!button)return;await selectDeliveryDay(button.dataset.deliveryDay);});
$('room-bulk').addEventListener('click',()=>{
  const own=state.room?.own;if(!own||!state.room.started)return;
  const rows=Array.from({length:24},(_,hour)=>`<tr data-bulk-hour="${hour}"><td><input type="checkbox" name="bulk-hour" value="${hour}" aria-label="选择 ${hour} 时段"></td><td><span class="period-tag">${String(hour).padStart(2,'0')}:00-${String(hour+1).padStart(2,'0')}:00</span></td><td>${fmt(own.available_buy_mwh?.[hour],3)}</td><td>${fmt(own.available_sell_mwh?.[hour],3)}</td><td>${own.actions_remaining}</td><td><div class="bulk-side-options">${['buy','sell'].map(side=>`<label><input type="radio" class="bulk-side" name="bulk-side-${hour}" value="${side}" ${own.side===side||own.side==='both'&&side==='buy'?'checked':''} ${own.side!=='both'&&own.side!==side?'disabled':''}><span>${side==='buy'?'买入':'卖出'}</span></label>`).join('')}</div></td><td><div class="bulk-input-group"><input class="bulk-qty" type="number" min="0.001" step="0.001" aria-label="${hour} 时段电量"><span>MWh</span></div></td><td><div class="bulk-input-group"><input class="bulk-total" readonly aria-label="${hour} 时段总电量"><span>MWh</span></div></td><td><div class="bulk-input-group"><input class="bulk-price" type="number" min="0.001" step="0.001" aria-label="${hour} 时段价格"><span>元/MWh</span></div></td></tr>`).join('');
  showFusionModal(`批量上报 - ${state.selectedDay} 融合交易`,`<form id="room-bulk-form"><div class="bulk-toolbar"><button type="button" id="bulk-import" class="el-button el-button--primary el-button--medium">导入</button><input id="bulk-import-file" type="file" accept=".xlsx,.csv" hidden><button type="button" id="bulk-export" class="el-button el-button--primary el-button--medium">导 出</button><button type="submit" class="el-button el-button--primary el-button--medium">申 报</button></div><p class="table-scroll-hint">左右滑动表格填写右侧电量和价格；选择时段后统一申报。</p><div class="source-bulk-scroll"><table class="source-bulk-table"><colgroup>${[55,110,120,120,120,220,110,110,110].map(width=>`<col style="width:${width}px">`).join('')}</colgroup><thead><tr><th><input id="bulk-select-all" type="checkbox" aria-label="选择全部时段"></th><th>时段类型</th><th>可买量</th><th>可卖量</th><th>可申报笔数</th><th>买卖方向</th><th>挂牌日电量</th><th>挂牌总电量</th><th>挂牌价格</th></tr></thead><tbody>${rows}</tbody></table></div><p id="bulk-feedback" class="bulk-feedback" role="status"></p></form>`);
  $('fusion-room-modal').classList.add('bulk');refreshQuickTradeContext();
});
function openMyTrades(preserve=false,feedback='',background=false,requestedTab=null){
  if(isLeaving()||!state.room?.own)return;
  const scope=ownModalScope(),previous=state.orderModal;
  if(!scope)return;
  const tab=requestedTab||(preserve&&previous?.kind==='trades'?previous.tab:'orders')||'orders';
  const reuse=preserve&&previous?.kind==='trades'&&previous.scope===scope&&previous.tab===tab&&!!$('info-day');
  const scroll=reuse?modalScroll():[];
  const filter=background&&reuse?previous.filter:preserve?{day:$('info-day')?.value??state.selectedDay,side:$('info-side')?.value||'',period:$('info-period')?.value||''}:{day:state.selectedDay,side:'',period:''};
  const selected=new Set(reuse?[...document.querySelectorAll('.info-pick:checked')].map(n=>n.value):[]);
  const room=state.room,seat=room.seats.find(n=>n.id===room.own.seat_id)?.name||'—';
  const canCancel=o=>o.status==='open'&&!state.busy&&!state.syncUnavailable&&marketState(room)==='open'&&o.delivery_day>=room.earliest_delivery&&o.delivery_day<=room.month_end;
  const period=h=>`${String(h).padStart(2,'0')}:00-${String(h+1).padStart(2,'0')}:00`;
  const all=tab==='orders'?(room.own.orders||[]).filter(o=>o.market_type!=='auction'):(room.query_data?.trades||[]).filter(t=>t.market_type!=='auction');
  const matching=all.filter(o=>(!filter.day||o.delivery_day===filter.day)&&(filter.period===''||String(o.period)===filter.period)&&(!filter.side||o.side===filter.side));
  const entries=matching.slice(-100).reverse();
  const columns=tab==='orders'?['','交易单元名称','时段类型','交易方向','挂牌电价','挂牌电量(日均)','成交电量(日均)','撤牌电量(日均)','未成交电量(日均)','申报状态','成交状态','申报时间','操作']:['交易单元名称','时段类型','交易方向','成交电量(日均)','成交电价','申报时间','成交时间'];
  const data=entries.map(o=>{if(tab==='fills'){const buy=o.buyer_id===room.own.seat_id,order=(room.own.orders||[]).find(r=>r.id===(buy?o.buy_order_id:o.sell_order_id));return[seat,period(o.period),buy?'买入':'卖出',fmt(o.quantity_mwh,3),fmt(o.price*1000,3),order?.submitted_day||'—',o.trade_day||o.trading_day||'—'];}const filled=Math.max(0,o.quantity_mwh-o.remaining_mwh),cancelled=o.status==='cancelled';return['',seat,period(o.period),o.side==='buy'?'买入':'卖出',fmt(o.price*1000,3),fmt(o.quantity_mwh,3),fmt(filled,3),fmt(cancelled?o.remaining_mwh:0,3),fmt(o.status==='open'?o.remaining_mwh:0,3),cancelled?'已撤销':o.status==='expired'?'已到期':'申报成功',filled<=0?'未成交':o.remaining_mwh>0?'部分成交':'全部成交',o.submitted_day||'—',''];});
  state.infoExport={columns,rows:data};
  const rows=data.length?data.map((row,i)=>`<tr>${row.map((v,j)=>tab==='orders'&&j===0?`<td><input type="checkbox" class="info-pick" value="${entries[i].id}" aria-label="选择委托 ${entries[i].id}" ${selected.has(String(entries[i].id))?'checked':''} ${canCancel(entries[i])?'':'disabled'}></td>`:tab==='orders'&&j===row.length-1?`<td>${entries[i].status==='open'?`<button type="button" data-info-cancel="${entries[i].id}" ${canCancel(entries[i])?'':'disabled'} class="el-button el-button--danger el-button--mini" aria-label="撤销委托 ${entries[i].id}">−</button>`:'—'}</td>`:`<td>${j===(tab==='orders'?2:1)?`<span class="period-tag">${safe(v)}</span>`:safe(v)}</td>`).join('')}</tr>`).join(''):`<tr><td colspan="${columns.length}" class="query-empty">暂无数据</td></tr>`;
  if(reuse){$('my-trades-body').innerHTML=rows;document.querySelector('.my-trades-list .info-count').textContent=`共 ${matching.length} 条${matching.length>100?'，显示最近100条':''}`;if(feedback)$('room-modal-feedback').textContent=feedback;}
  else{
    showFusionModal('我的交易信息',`<div class="my-trades-list"><div class="source-info-tabs"><button type="button" data-info-tab="orders" class="${tab==='orders'?'active':''}">委托单</button><button type="button" data-info-tab="fills" class="${tab==='fills'?'active':''}">成交信息</button></div><div class="info-filter"><label class="info-day-filter">交割日<select id="info-day"><option value="${safe(state.selectedDay)}">${safe(state.selectedDay)}</option></select></label><label>分时段<select id="info-period"><option value="">请选择</option>${Array.from({length:24},(_,h)=>`<option value="${h}">${period(h)}</option>`).join('')}</select></label><label ${tab==='fills'?'hidden':''}>交易方向<select id="info-side"><option value="">请选择</option><option value="buy">买入</option><option value="sell">卖出</option></select></label><button type="button" id="info-query" class="el-button el-button--primary el-button--medium">查 询</button>${tab==='orders'?'<button type="button" id="info-cancel-selected" class="el-button el-button--primary el-button--medium">撤 销</button><button type="button" id="info-export" class="el-button el-button--primary el-button--medium">导 出</button>':''}<button type="button" id="info-reset" class="el-button el-button--default el-button--medium">重 置</button></div><p id="room-modal-feedback" role="status" aria-live="polite" class="bulk-feedback">${safe(feedback)}</p><div class="my-trades-table-scroll"><table class="${tab==='orders'?'source-orders':'source-fills'}"><thead><tr>${columns.map((v,i)=>`<th>${tab==='orders'&&i===0?'<input type="checkbox" id="info-select-all" aria-label="选择全部可撤委托">':safe(v)}</th>`).join('')}</tr></thead><tbody id="my-trades-body">${rows}</tbody></table></div><p class="info-count">共 ${matching.length} 条${matching.length>100?'，显示最近100条':''}</p></div>`);
    $('fusion-room-modal').classList.add('my-trades');
  }
  if(!background){$('info-day').value=filter.day||state.selectedDay;$('info-side').value=filter.side;$('info-period').value=filter.period;}
  state.orderModal={kind:'trades',scope,tab,filter:{...filter}};restoreModalScroll(scroll);
}
$('room-my-trades').addEventListener('click',()=>openMyTrades());
$('book-day').addEventListener('change', async (event) => {await selectDeliveryDay(event.target.value);});
$('fusion-room-day').addEventListener('change',async event=>{await selectDeliveryDay(event.target.value);});
$('fusion-room-body').addEventListener('click',event=>{
  const selected=event.target.closest('[data-depth-hour]');if(selected)selectDepthPeriod(Number(selected.dataset.depthHour));
  const trade=event.target.closest('[data-room-trade]'),cancel=event.target.closest('[data-room-cancel]');
  if(trade)openRoomTrade(Number(trade.dataset.roomTrade));
  if(cancel)openRoomCancel(Number(cancel.dataset.roomCancel));
});
$('fusion-room-body').addEventListener('dblclick',event=>{if(event.target.closest('button,input,select,a'))return;const row=event.target.closest('[data-row-hour]');if(row)selectDepthPeriod(Number(row.dataset.rowHour));});
$('fusion-room-modal-close').onclick=closeFusionModal;
$('fusion-room-modal').addEventListener('click',event=>{
  if(event.target===$('fusion-room-modal')||event.target.closest('[data-modal-close]'))closeFusionModal();
});
$('fusion-room-modal-content').addEventListener('invalid',event=>{if(event.target.closest('#room-quick-form'))$('room-quick-feedback').textContent=(event.target.id==='room-quick-price'?'申报价格：':'申报电量：')+event.target.validationMessage;},true);
$('fusion-room-modal-content').addEventListener('submit',async event=>{
  if(event.target.id==='room-bulk-form'){
    event.preventDefault();
    if(!isTradeOpen(state.room)){$('bulk-feedback').textContent='尚未正式开盘，草稿保留；请等待服务端开盘后申报。';return;}
    const rows=[...event.target.querySelectorAll('tbody tr')].filter(row=>row.querySelector('[name="bulk-hour"]').checked);
    if(!rows.length){$('bulk-feedback').textContent='请先选择要申报的时段';return;}
    const orders=rows.map(row=>({side:row.querySelector('.bulk-side:checked').value,delivery_day:state.selectedDay,period:Number(row.dataset.bulkHour),price:Number(row.querySelector('.bulk-price').value)/1000,quantity_mwh:Number(row.querySelector('.bulk-qty').value)}));
    if(orders.some(order=>!Number.isFinite(order.price)||order.price<=0||!Number.isFinite(order.quantity_mwh)||order.quantity_mwh<=0)){$('bulk-feedback').textContent='请填写每个选中时段的电量和价格';return;}
    const button=event.target.querySelector('[type="submit"]');button.disabled=true;
    if(await act('orders-batch',{orders})){closeFusionModal();notice(state.lastActionMessage||`已上报 ${orders.length} 个时段，消耗 1 次机会`);}else if(button.isConnected)button.disabled=false;
    return;
  }
  if(event.target.id!=='room-quick-form')return;
  event.preventDefault();
  if(state.busy)return;
  if(event.target.dataset.day!==state.selectedDay||!isTradeOpen(state.room)){operationFeedback('当前日期尚未同步或窗口已关闭，请重新核对。',true);return;}
  const hour=Number(event.target.dataset.hour);
  const button=event.target.querySelector('[type="submit"]');
  if(button.disabled)return;
  updateQuickTradeForm(event.target);
  if(!event.target.reportValidity())return;
  button.disabled=true;
  const success=await act('orders',{side:document.querySelector('input[name="room-quick-side"]:checked').value,delivery_day:event.target.dataset.day,
    period:hour,price:Number($('room-quick-price').value)/1000,
    quantity_mwh:Number($('room-quick-qty').value)});
  if(success){closeFusionModal();notice(state.lastActionMessage||'融合交易委托已提交');}
  else if($('room-quick-form'))refreshQuickTradeContext();
});
$('fusion-room-modal-content').addEventListener('change',event=>{
  if(event.target.name==='room-quick-side'&&event.target.closest('#room-quick-form'))updateQuickTradeForm(event.target.closest('#room-quick-form'));
});
$('fusion-room-modal-content').addEventListener('input',event=>{
  if(event.target.id==='room-quick-qty'&&event.target.closest('#room-quick-form'))updateQuickTradeForm(event.target.closest('#room-quick-form'));
});
$('fusion-room-modal-content').addEventListener('click',async event=>{
  if(isLeaving())return;
  if(event.target.id==='info-query'||event.target.id==='info-reset'){
    if(event.target.id==='info-reset'){$('info-day').value=state.selectedDay;$('info-side').value='';$('info-period').value='';}
    openMyTrades(true);return;
  }
  const infoTab=event.target.closest('[data-info-tab]');
  if(infoTab){openMyTrades(true,'',false,infoTab.dataset.infoTab);return;}
  if(event.target.id==='info-export'){
    const data=state.infoExport;if(!data)return;
    OfficeExport.excel(`我的交易信息-${state.selectedDay}`,data.columns,data.rows);return;
  }
  if(event.target.id==='info-cancel-selected'){
    const ids=[...document.querySelectorAll('.info-pick:checked:not(:disabled)')].map(n=>Number(n.value));
    const orders=(state.room?.own?.orders||[]).filter(o=>ids.includes(o.id));
    if(!orders.length){operationFeedback('请选择要撤销的委托。',true);return;}
    if(new Set(orders.map(o=>`${o.delivery_day}|${o.period}`)).size!==1){operationFeedback('本场规则每次只能撤销同一交割日、同一时段的委托，请按分时段筛选。',true);return;}
    if(await act('cancel-period',{order_ids:ids})){notice('所选委托已撤销');if($('info-day'))openMyTrades(true,'所选委托已撤销',true);}return;
  }
  const infoCancel=event.target.closest('[data-info-cancel]');
  if(infoCancel){if(await act('cancel',{order_id:Number(infoCancel.dataset.infoCancel)})){notice(state.lastActionMessage||'委托已撤销');if($('info-day'))openMyTrades(true,state.lastActionMessage,true);}return;}
  if(event.target.id==='bulk-import'){$('bulk-import-file').click();return;}
  if(event.target.id==='bulk-export'){
    const own=state.room.own,seat=state.room.seats.find(n=>n.id===own.seat_id),rows=[...document.querySelectorAll('[data-bulk-hour]')].map(row=>{
      const h=Number(row.dataset.bulkHour),direction=row.querySelector('.bulk-side:checked')?.value;
      return[`${String(h).padStart(2,'0')}:00-${String(h+1).padStart(2,'0')}:00`,own.available_buy_mwh?.[h]??'',own.available_sell_mwh?.[h]??'',row.querySelector('.bulk-qty').value,row.querySelector('.bulk-price').value,direction==='buy'?'买入':direction==='sell'?'卖出':'',`${state.session.id}:${state.selectedDay}`,own.seat_id,seat?.name||'',own.subject_id||'',seat?.name||'',({generator:'发电企业',industrial:'电力用户',retailer:'售电公司',vpp:'虚拟电厂'})[own.kind]||own.kind||'仿真主体',h+1];
    });
    const url=URL.createObjectURL(window.DeclarationWorkbook.create(rows)),link=document.createElement('a');link.href=url;link.download=`融合交易批量上报-${state.selectedDay}.xlsx`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);return;
  }
  const step=event.target.closest('[data-step-target]');
  if(step){const input=$(step.dataset.stepTarget),next=Number(input.value||0)+Number(step.dataset.step);input.value=Math.max(Number(input.min)||0,Math.round(next*1000)/1000);if($('room-quick-form'))updateQuickTradeForm($('room-quick-form'));return;}
  if(event.target.id!=='room-cancel-confirm')return;
  updateCancelSelection();
  if(state.orderModal?.scope!==ownModalScope()||$('room-cancel-confirm').disabled)return;
  const ids=[...document.querySelectorAll('.cancel-order:checked')].map(input=>Number(input.value));
  if(!ids.length){notice('请选择要撤销的委托',true);return;}
  if(!(await act('cancel-period',{order_ids:ids})))return;
  closeFusionModal();notice(state.lastActionMessage||'所选委托已撤销');
});
$('fusion-room-modal-content').addEventListener('input',event=>{if(event.target.matches('.bulk-qty')){event.target.closest('tr').querySelector('.bulk-total').value=event.target.value?fmt(event.target.value,3):'';}});
$('fusion-room-modal-content').addEventListener('change',async event=>{
  if(event.target.id==='info-select-all'){document.querySelectorAll('.info-pick:not(:disabled)').forEach(n=>n.checked=event.target.checked);return;}
  if(event.target.matches('.cancel-order')){updateCancelSelection();return;}
  if(event.target.id==='bulk-select-all')document.querySelectorAll('[name="bulk-hour"]').forEach(input=>{input.checked=event.target.checked;});
  if(event.target.id==='bulk-import-file'){
    const file=event.target.files[0];if(!file)return;
    let records;
    try{
      if(/\.xlsx$/i.test(file.name)){
        const rows=await window.DeclarationWorkbook.read(file),header=rows[0]||[],required=['时段','挂牌日电量','挂牌价格','买卖方向'];
        if(required.some(name=>!header.includes(name)))throw Error('请使用批量申报导出的 Excel 模板');
        const at=name=>header.indexOf(name);
        records=rows.slice(1).filter(row=>String(row[at('挂牌日电量')]||'').trim()||String(row[at('挂牌价格')]||'').trim()).map(row=>{
          const label=String(row[at('时段')]||'').trim(),match=label.match(/^(\d{2}):00[-–](\d{2}):00$/);
          if(!match||Number(match[2])!==Number(match[1])+1)throw Error('时段应采用 00:00-01:00 格式');
          const direction=String(row[at('买卖方向')]||'').trim();
          const sequence=at('交易序列')>=0?String(row[at('交易序列')]||''):'';
          if(sequence&&sequence!==`${state.session.id}:${state.selectedDay}`)throw Error('模板交易序列与当前房间或交割日不符，请重新导出模板');
          const unit=at('交易单元id')>=0?String(row[at('交易单元id')]||''):'';
          if(unit&&unit!==String(state.room.own.seat_id))throw Error('模板交易单元与当前主体不符');
          return[String(Number(match[1])),({'买入':'buy','卖出':'sell',buy:'buy',sell:'sell'})[direction]||direction,String(row[at('挂牌日电量')]??''),String(row[at('挂牌价格')]??'')];
        });
      }else{
        if(file.size>1024*1024)throw Error('CSV 不能超过 1 MB');
        const lines=(await file.text()).replace(/^\uFEFF/,'').trim().split(/\r?\n/).slice(1);
        records=lines.map(line=>line.split(',')).filter(row=>row[2]||row[3]);
      }
      if(!records.length||records.length>24||new Set(records.map(row=>row[0])).size!==records.length||records.some(([hour,side,qty,price])=>!/^\d+$/.test(hour)||Number(hour)>23||!['buy','sell'].includes(side)||!Number.isFinite(Number(qty))||Number(qty)<=0||!Number.isFinite(Number(price))||Number(price)<=0))throw Error('请在模板填写有效且不重复的时段、方向、电量和价格');
    }catch(error){$('bulk-feedback').textContent=error.message||'工作簿读取失败';event.target.value='';return;}
    for(const [hour,side,qty,price] of records){const row=document.querySelector(`[data-bulk-hour="${Number(hour)}"]`);if(![...row.querySelectorAll('.bulk-side')].some(input=>input.value===side&&!input.disabled)){$('bulk-feedback').textContent='导入的交易方向与当前主体权限不符';return;}}
    for(const [hour,side,qty,price] of records){const row=document.querySelector(`[data-bulk-hour="${Number(hour)}"]`);row.querySelectorAll('.bulk-side').forEach(input=>{input.checked=input.value===side;});row.querySelector('.bulk-qty').value=qty;row.querySelector('.bulk-price').value=price;row.querySelector('[name="bulk-hour"]').checked=true;row.querySelector('.bulk-total').value=fmt(qty,3);}
    $('bulk-feedback').textContent=`已导入 ${records.length} 个时段，点击申报后提交`;event.target.value='';
  }
});
document.addEventListener('keydown',event=>{if(event.key==='Escape'){closeFusionModal();$('account-menu').open=false;}});
document.addEventListener('click',event=>{if(!event.target.closest('#account-menu'))$('account-menu').open=false;});
$('book-period').addEventListener('change', (event) => {state.selectedPeriod=Number(event.target.value);render(state.room);});
$('seat-search').addEventListener('input',()=> {if(state.room) renderRoster(state.room);});
$('seat-kind').addEventListener('change',()=> {if(state.room) renderRoster(state.room);});
$('room-order-form').addEventListener('submit',async (event) => {
  event.preventDefault();
  if (await act('orders',{side:$('room-side').value,delivery_day:state.selectedDay,period:state.selectedPeriod,price:Number($('room-price').value),quantity_mwh:Number($('room-quantity').value)})) notice('委托已提交');
});
$('own-orders').addEventListener('click',async (event) => {
  const button=event.target.closest('[data-cancel]');if(button && await act('cancel',{order_id:Number(button.dataset.cancel)}))notice('委托已撤销');
});
$('room-save-plan').addEventListener('click',async () => {if(await act('production-plan',{delivery_day:state.selectedDay,mode:$('room-plan').value}))notice('排产已更新');});
$('room-save-generator').addEventListener('click',async () => {if(await act('generation-plan',{delivery_day:state.room.earliest_delivery,available_fraction:Number($('room-generator-fraction').value)}))notice('机组可用容量已更新，交割日出力和现货情景已重新计算');});
$('room-curtail').addEventListener('click',async () => {if(await act('curtail',{duration_points:4,fraction:Number($('room-curtail-fraction').value)}))notice('可调设备已安排压减');});
$('room-vpp-curtail').addEventListener('click',async () => {if(await act('curtail',{duration_points:4,fraction:Number($('room-vpp-fraction').value)}))notice('虚拟电厂已安排聚合客户压减');});

for(let hour=0;hour<24;hour++) $('book-period').insertAdjacentHTML('beforeend',`<option value="${hour}">${String(hour).padStart(2,'0')}:00–${String((hour+1)%24).padStart(2,'0')}:00</option>`);
$('book-period').value=state.selectedPeriod ?? 12;
async function restoreRoomSession() {
  if(isLeaving())return;
  const managementToken=sessionStorage.getItem('arena-management-token');
  if (!managementToken) { location.replace('/login'); return; }
  // Public rule metadata is independent of authenticated room resolution.
  const metadataRead=api('/api/meta',undefined,null).catch(()=>null);
  try {
    let session;
    try { session=JSON.parse(localStorage.getItem(STORAGE)||'null'); } catch {}
    // Resolve the current public account through overview before restoring a room-scoped pending attempt.
    let overviewPath='/api/manage/overview'+(requestedRoom?`?room_id=${encodeURIComponent(requestedRoom)}`:'');
    let response,overview;const restoringControls=[];let overviewTarget=requestedRoom;
    for(;;){
      if(isLeaving())return;
      response=await fetch(overviewPath,{headers:{...window.ArenaUnit.headers(),Authorization:`Bearer ${managementToken}`}});
      if(isLeaving())return;
      if(response.status===401){location.replace('/login');return;}
      overview=await response.json();
      if(isLeaving())return;
      if(response.status!==202||overview.code!=='room_restoring')break;
      if(!overview.account?.username||!overview.room_id||(overviewTarget&&overview.room_id!==overviewTarget))throw new Error('恢复房间或账号上下文不一致，请核对当前入口。');
      overviewTarget=overview.room_id;state.username=overview.account.username;state.syncUnavailable=true;document.body.dataset.roomSync='restoring';
      $('account-name').textContent=overview.account.name;const feedback='正在恢复当前培训房间，交易暂不可用。'+window.RoomRecovery.describe(overview.restoring);$('room-status').textContent=feedback;notice(feedback,true,'sync');
      if(!restoringControls.length)for(const node of document.querySelectorAll('button,input,select'))if(!['room-logout','account-menu-toggle','leave-room'].includes(node.id)&&!node.hasAttribute('data-modal-close')){restoringControls.push({node,disabled:node.disabled});node.disabled=true;}
      // Freeze the server-confirmed target, preserving the original browser URL/day/hour.
      overviewPath='/api/manage/overview?room_id='+encodeURIComponent(overviewTarget);
      await new Promise(resolve=>setTimeout(resolve,2000));
    }
    if(!response.ok)throw new Error(overview.error||`请求失败 (${response.status})`);
    if(overviewTarget&&overview.room?.id!==overviewTarget)throw new Error('恢复结果未对应当前房间，请重新核对入口。');
    for(const {node,disabled} of restoringControls)if(node.isConnected)node.disabled=disabled;
    state.syncUnavailable=false;document.body.dataset.roomSync='ready';
    state.username=overview.account.username;
    $('account-name').textContent=overview.account.name;
    $('account-manage').textContent=['admin','super_admin'].includes(overview.account.role)?'管理后台':'账号与席位';
    window.ArenaUnit.mount(overview.units,overview.active_unit,$('trading-unit-anchor'),()=>state.busy||!!state.pendingAttempt);
    session=overview.room_session;
    if (!session?.id || !session?.token) { location.replace('/manage?room=missing'); return; }
    if(requestedRoom&&session.id!==requestedRoom){notice('当前账号没有该训练房间的交易席位。',true);return;}
    saveSession(session);
    state.meta=await metadataRead;
    await refresh();
    state.stopLive?.();
    state.stopLive=window.connectRoomLive({session:state.session,refresh,blocked:()=>isLeaving()||state.busy,
      onStale:()=>{if(isLeaving())return;state.syncUnavailable=true;refreshQuickTradeContext();$('room-status').textContent='实时连接中断，正在重连；请等待盘口核查完成。';},
      // Live readiness cannot clear a newer selection's read lock.
      onReady:()=>{if(!isLeaving())refreshQuickTradeContext();}});
  } catch(error) {if(isLeaving())return;state.syncUnavailable=true;document.body.dataset.roomSync='unavailable';$('room-status').textContent=`房间连接失败：${error.message}`;notice(`房间连接失败：${error.message}`,true,'sync'); }
}
restoreRoomSession();
// Slow safety reconciliation is independent of immediate committed-state push.
const roomTimer=setInterval(()=>{if(!isLeaving()&&!document.hidden)refresh();},30000);
window.addEventListener('pagehide',()=>{clearInterval(roomTimer);state.stopLive?.();});

$('fusion-room-modal-content').addEventListener('click',async event=>{
  const id=event.target.closest('button')?.id;
  if(isLeaving())return;
  if(id==='pending-my-trades'){openMyTrades();return;}
  if(id==='pending-read'){
    const attempt=state.pendingAttempt;if(!attempt||state.busy)return;
    event.target.disabled=true;
    try{const roomId=state.session?.id,room=await fetchRoom();if(state.pendingAttempt!==attempt||roomId!==attempt.room||state.session?.id!==attempt.room||room.own?.seat_id!==attempt.actor||state.username!==attempt.username)throw new Error('房间或主体上下文变化，请返回本人房间重新核查。');render(room);state.syncUnavailable=false;
      if(attempt.request_id){const found=await api(`/api/rooms/${attempt.room}/receipt-status`,{request_id:attempt.request_id});if(state.pendingAttempt!==attempt||state.session?.id!==attempt.room||state.room?.own?.seat_id!==attempt.actor||state.username!==attempt.username)throw new Error('核查上下文变化。');if(found.request_receipt){if(!clearPending())throw new Error('无法清理已确认状态。');closeFusionModal();notice(`已找到本次请求的成功回执，关联委托：${found.request_receipt.order_ids.map(id=>'#'+id).join('、')||'无新增委托'}。未重复发送。`);return;}}
      attempt.checked=true;persistPending();openPendingAttempt();$('pending-read-feedback').textContent=attempt.request_id?'尚无本次请求的成功回执；不能据此认定未执行，请继续核对本人记录。':'已读取本人最新记录；本次请求与记录的关联仍需核对。旧草稿保持锁定。';}
    catch(error){if(state.pendingAttempt===attempt){attempt.checked=false;persistPending();if($('pending-end'))$('pending-end').disabled=true;}if(!isLeaving()&&state.pendingAttempt===attempt&&$('pending-read-feedback'))$('pending-read-feedback').textContent='读取失败，旧草稿仍锁定；可再次刷新核查。';}
    finally{if(event.target.isConnected&&!isLeaving())event.target.disabled=false;}
  }
  if(id==='pending-end'){
    if(state.busy)return;const attempt=state.pendingAttempt;if(!attempt||!attempt.checked||state.session?.id!==attempt.room||state.room?.own?.seat_id!==attempt.actor||state.username!==attempt.username)return;
    const hour=Number(attempt.period??state.selectedPeriod??0);
    if(!clearPending()){operationFeedback('待核查状态未能清理，旧草稿仍锁定。',true);return;}closeFusionModal();try{sessionStorage.removeItem(`arena-world-draft:${attempt.username}:${attempt.room}:${attempt.period}`);}catch{}$('auction-form')?.reset();for(const id of ['room-price','room-quantity'])if($(id))$(id).value='';window.renderRoomPage?.();
    // Start blank; never replay an unknown body or copy its quantity and price.
    if(!state.syncUnavailable&&isTradeOpen(state.room))openRoomTrade(hour);
    else notice('已结束旧草稿；原申报结果仍需核对。请恢复同步和合法窗口后开始空白新申报。',true);
  }
},true);

// Source capture: details switch changes the work area from 24 to 15 + 9 columns.
function selectDepthPeriod(hour){state.selectedPeriod=Math.max(0,Math.min(23,hour));
  $('book-period').value=state.selectedPeriod;
  const route=new URL(location.href);route.searchParams.set('hour',state.selectedPeriod);history.replaceState(null,'',route);
  const enterprise=$('nav-enterprise');if(enterprise)enterprise.href='/enterprise'+route.search;
  for(const id of ['account-world','account-manage']){const link=$(id);if(link){const url=new URL(link.href,location.origin);url.searchParams.set('hour',state.selectedPeriod);link.href=url.pathname+url.search;}}
document.querySelectorAll('#fusion-room-body tr[data-row-hour]').forEach(row=>row.classList.toggle('selected-period',Number(row.dataset.rowHour)===state.selectedPeriod));renderSourceDepth(state.room);}
function renderSourceDepth(room){
  if(!room)return;
  const hour=state.selectedPeriod??0,day=state.selectedDay;
  const book=room.book.filter(o=>o.delivery_day===day&&o.period===hour);
  const table=(side,title)=>{const list=book.filter(o=>o.side===side).sort((a,b)=>side==='buy'?b.price-a.price:a.price-b.price);return `<table><thead><tr><th>${title}</th><th>量</th><th>价</th></tr></thead><tbody>${Array.from({length:10},(_,i)=>`<tr><td>${i+1}</td><td>${list[i]?fmt(list[i].remaining_mwh,3):'-'}</td><td>${list[i]?fmt(list[i].price*1000,3):'-'}</td></tr>`).join('')}</tbody></table>`;};
  const last=(room.latest_trades_by_period||room.recent_trades).filter(t=>t.delivery_day===day&&t.period===hour).at(-1);
  const trades=room.recent_trades.filter(t=>t.delivery_day===day&&t.period===hour);
  const latestOnly=!!last&&!trades.length;
  if(last&&!trades.some(t=>t.id===last.id))trades.push(last);
  const prices=trades.map(t=>t.price*1000),low=Math.min(0,...prices),high=Math.max(1,...prices);
  const pane=$('room-detail-box'),style=getComputedStyle(pane),width=Math.max(160,pane.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight)),left=48,right=width-12,bottom=225,top=18,height=bottom-top;
  const chart=`<div class="depth-price-chart"><span>电价 · 元/MWh${latestOnly?' · 当前窗口仅含最新成交点':' · 近期成交窗口'}</span><svg viewBox="0 0 ${width} 260" role="img" aria-label="${hour}时段已公布成交价格"><path d="M${left} ${top}V${bottom}H${right}" stroke="#909399" fill="none"/>${Array.from({length:5},(_,i)=>`<path d="M${left} ${top+i*height/4}H${right}" stroke="#ddd"/><text x="${left-6}" y="${top+4+i*height/4}" text-anchor="end">${fmt(high-(high-low)*i/4,0)}</text>`).join('')}${prices.length?`<polyline points="${prices.map((v,i)=>`${left+(right-left)*i/Math.max(1,prices.length-1)},${bottom-(v-low)/(high-low)*height}`).join(' ')}" fill="none" stroke="#1890ff" stroke-width="1.5"/>${prices.length===1?`<circle cx="${left}" cy="${bottom-(prices[0]-low)/(high-low)*height}" r="3" fill="#1890ff"/>`:""}`:`<text x="${(left+right)/2}" y="125" text-anchor="middle">暂无成交</text>`}</svg></div>`;
  $('room-detail-box').innerHTML=`<div class="depth-heading"><button data-depth-step="-1" aria-label="上一时段">‹</button><span title="${String(hour).padStart(2,'0')}:00-${String(hour+1).padStart(2,'0')}:00 ${safe(day)} ${last?fmt(last.price*1000,3):'-'} 元/MWh">${String(hour).padStart(2,'0')}:00-${String(hour+1).padStart(2,'0')}:00　${safe(day)}<small>最新价 ${last?fmt(last.price*1000,3):'—'} 元/MWh</small></span><button data-depth-step="1" aria-label="下一时段">›</button></div><div class="depth-pair">${table('sell','卖')}${table('buy','买')}</div>${chart}`;
}
$('room-detail-box').addEventListener('click',event=>{const b=event.target.closest('[data-depth-step]');if(b){selectDepthPeriod((state.selectedPeriod??0)+Number(b.dataset.depthStep));}});
$('source-sidebar-toggle').addEventListener('click',()=>{const collapsed=document.body.classList.toggle('sidebar-collapsed');$('source-sidebar-toggle').textContent=collapsed?'›':'‹';$('source-sidebar-toggle').setAttribute('aria-expanded',String(!collapsed));$('source-sidebar-toggle').setAttribute('aria-label',collapsed?'展开菜单':'收起菜单');});
$('fusion-room-body').addEventListener('keydown',event=>{if(['Enter',' '].includes(event.key)&&event.target.matches('[data-depth-hour]')){event.preventDefault();event.target.click();}});
// Fold on entering a narrow viewport as well as on initial mobile load.
// Do not fight the user's manual expansion while staying at the same width.
const narrowRoomViewport=window.matchMedia?.('(max-width:650px)');
function foldNarrowRoomMenu(){
 if(!narrowRoomViewport?.matches)return;
  document.body.classList.add('sidebar-collapsed');
  $('source-sidebar-toggle').textContent='›';
  $('source-sidebar-toggle').setAttribute('aria-expanded','false');
  $('source-sidebar-toggle').setAttribute('aria-label','展开菜单');
}
foldNarrowRoomMenu();
narrowRoomViewport?.addEventListener?.('change',foldNarrowRoomMenu);

// Public display carries only the selected room id, never a bearer token.
document.getElementById("account-display")?.addEventListener("click",function(){const q=new URLSearchParams(location.search);if(q.get("room"))this.href="/display?room="+encodeURIComponent(q.get("room"));});

let depthResizeFrame;const depthResizeObserver=new ResizeObserver(()=>{cancelAnimationFrame(depthResizeFrame);depthResizeFrame=requestAnimationFrame(()=>{if(!$('room-detail-box').hidden)renderSourceDepth(state.room);});});depthResizeObserver.observe($('room-detail-box'));
