// Actual modal functions against a small DOM adapter. State checks, not GUI acceptance.
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('static/room.js','utf8');
const cancelSource=source.slice(source.indexOf('function ownModalScope('),source.indexOf('async function fetchRoom('));
const tradesSource=source.slice(source.indexOf('function openMyTrades('),source.indexOf("$('room-my-trades').addEventListener"));
function environment() {
  const nodes=new Map(),scroll={scrollLeft:388,scrollTop:124,isConnected:true};
  const state={session:{id:'synthetic-room'},username:'synthetic-user',selectedDay:'2026-10-12',busy:false,syncUnavailable:false,
    room:{own:{seat_id:'synthetic-generator',orders:[]},seats:[{id:'synthetic-generator',name:'合成发电主体'}],earliest_delivery:'2026-10-12',month_end:'2026-10-31'}};
  let boxes=[],opens=0,closes=0,leaving=false;
  class Element {
    constructor(id){this.id=id;this.value='';this.textContent='';this.disabled=false;this.isConnected=true;this.raw='';this.classList={add(){},remove(){},toggle(){}};}
    set innerHTML(value){
      this.raw=value;
      if(this.id==='cancel-orders-body')boxes=[...value.matchAll(/<input\b[^>]*class="cancel-order"[^>]*>/g)].map(match=>({value:match[0].match(/value="([^"]+)"/)[1],checked:/\schecked(?:\s|>)/.test(match[0]),disabled:/\sdisabled(?:\s|>)/.test(match[0])}));
      if(['cancel-orders-body','my-trades-body'].includes(this.id)){scroll.scrollLeft=0;scroll.scrollTop=0;}
    }
    get innerHTML(){return this.raw;}
  }
  function showFusionModal(_title,html){
    opens++;nodes.clear();nodes.set('fusion-room-modal',new Element('fusion-room-modal'));state.orderModal=null;
    for(const [,id] of html.matchAll(/\bid="([^"]+)"/g))nodes.set(id,new Element(id));
    for(const id of ['cancel-orders-body','my-trades-body'])if(nodes.has(id))nodes.get(id).innerHTML=html.match(new RegExp('<tbody id="'+id+'">([\\s\\S]*?)</tbody>'))[1];
    nodes.set('count',new Element('count'));
  }
  const ctx={state,$:id=>nodes.get(id),isLeaving:()=>leaving,marketState:()=> 'open',
    fmt:(value,digits)=>Number(value).toFixed(digits),safe:value=>String(value??''),notice(){},showFusionModal,
    closeFusionModal:()=>{closes++;nodes.clear();state.orderModal=null;},
    document:{querySelector:()=>nodes.get('count'),querySelectorAll:selector=>selector==='.cancel-order:checked'?boxes.filter(box=>box.checked):[scroll]}};
  vm.createContext(ctx);vm.runInContext(cancelSource+tradesSource,ctx);
  const order=(id,price=.2,extra={})=>({id,price,market_type:'fusion',delivery_day:'2026-10-12',period:12,side:'sell',quantity_mwh:.5,remaining_mwh:.5,status:'open',...extra});
  return {ctx,state,nodes,scroll,order,boxes:()=>boxes,opens:()=>opens,closes:()=>closes,leave:()=>{leaving=true;}};
}
test('same-quantity different-price quick cancels retain selection by order ID with current price and remaining',()=>{
  const e=environment();e.state.room.own.orders=[e.order(17),e.order(18,.28)];e.ctx.openRoomCancel(12);
  e.boxes()[1].checked=true;e.ctx.updateCancelSelection();
  assert.match(e.nodes.get('cancel-selection-summary').textContent,/#18.*280\.000.*0\.500/);
  assert.equal(e.nodes.get('room-cancel-confirm').disabled,false);
  e.scroll.scrollLeft=388;e.scroll.scrollTop=124;
  e.state.room.own.orders=[e.order(18,.28,{remaining_mwh:.125}),e.order(17),e.order(19,.3)];
  e.ctx.refreshOrderModal();
  assert.deepEqual(e.boxes().filter(b=>b.checked).map(b=>b.value),['18']);
  assert.match(e.nodes.get('cancel-selection-summary').textContent,/#18.*280\.000.*0\.125/);
  assert.equal(e.scroll.scrollLeft,388);assert.equal(e.scroll.scrollTop,124);assert.equal(e.opens(),1);
});
test('a selected filled order stays visible and blocks confirmation until explicitly deselected',()=>{
  const e=environment();e.state.room.own.orders=[e.order(17),e.order(18,.28)];e.ctx.openRoomCancel(12);
  e.boxes()[0].checked=true;e.ctx.updateCancelSelection();
  e.state.room.own.orders=[e.order(17,.2,{status:'filled',remaining_mwh:0}),e.order(18,.28)];e.ctx.refreshOrderModal();
  assert.equal(e.boxes()[0].value,'17');assert.equal(e.boxes()[0].checked,true);
  assert.equal(e.boxes()[0].disabled,false);assert.match(e.nodes.get('cancel-selection-summary').textContent,/当前不可撤/);
  assert.equal(e.nodes.get('room-cancel-confirm').disabled,true);
  e.boxes()[0].checked=false;e.boxes()[1].checked=true;e.ctx.updateCancelSelection();
  assert.equal(e.nodes.get('room-cancel-confirm').disabled,false);assert.match(e.nodes.get('cancel-selection-summary').textContent,/#18/);
});
test('a missing selected order remains marked unavailable rather than switching to another order',()=>{
  const e=environment();e.state.room.own.orders=[e.order(17),e.order(18)];e.ctx.openRoomCancel(12);e.boxes()[0].checked=true;
  e.state.room.own.orders=[e.order(18)];e.ctx.refreshOrderModal();
  assert.deepEqual(e.boxes().filter(b=>b.checked).map(b=>b.value),['17']);
  assert.match(e.nodes.get('cancel-orders-body').innerHTML,/记录待核查/);
  assert.equal(e.nodes.get('room-cancel-confirm').disabled,true);
});
test('changing account or subject closes a scoped modal and never carries its selection across identities',()=>{
  for(const property of ['username','seat']){
    const e=environment();e.state.room.own.orders=[e.order(17)];e.ctx.openRoomCancel(12);e.boxes()[0].checked=true;
    if(property==='username')e.state.username='another-synthetic-user';else e.state.room.own.seat_id='another-synthetic-actor';
    e.ctx.refreshOrderModal();assert.equal(e.closes(),1);assert.equal(e.state.orderModal,null);
  }
});
test('own-orders background refresh updates rows while retaining unapplied filter drafts and both scroll axes',()=>{
  const e=environment();e.state.room.own.orders=[e.order(17,.2,{side:'buy'}),e.order(18,.28)];e.ctx.openMyTrades();
  e.nodes.get('info-side').value='buy';e.ctx.openMyTrades(true);
  assert.match(e.nodes.get('my-trades-body').innerHTML,/class="info-pick" value="17"/);
  assert.doesNotMatch(e.nodes.get('my-trades-body').innerHTML,/class="info-pick" value="18"/);
  e.nodes.get('info-side').value='sell';e.nodes.get('info-period').value='13';
  e.scroll.scrollLeft=477;e.scroll.scrollTop=133;
  e.state.room.own.orders=[e.order(17,.2,{side:'buy',remaining_mwh:.25}),e.order(18,.28)];e.ctx.refreshOrderModal();
  assert.match(e.nodes.get('my-trades-body').innerHTML,/class="info-pick" value="17"/);
  assert.doesNotMatch(e.nodes.get('my-trades-body').innerHTML,/class="info-pick" value="18"/);
  assert.equal(e.nodes.get('info-side').value,'sell');assert.equal(e.nodes.get('info-period').value,'13');
  assert.equal(e.state.orderModal.filter.side,'buy');assert.equal(e.state.orderModal.filter.period,'');
  assert.equal(e.scroll.scrollLeft,477);assert.equal(e.scroll.scrollTop,133);assert.equal(e.opens(),1);
});
test('explicit query applies its draft without replacing the dialog or resetting scroll',()=>{
  const e=environment();e.state.room.own.orders=[e.order(17,.2,{side:'buy'}),e.order(18,.28)];e.ctx.openMyTrades();
  e.nodes.get('info-side').value='sell';e.nodes.get('info-period').value='12';e.scroll.scrollLeft=477;e.scroll.scrollTop=133;
  e.ctx.openMyTrades(true);
  assert.doesNotMatch(e.nodes.get('my-trades-body').innerHTML,/class="info-pick" value="17"/);
  assert.match(e.nodes.get('my-trades-body').innerHTML,/class="info-pick" value="18"/);
  assert.equal(e.state.orderModal.filter.side,'sell');assert.equal(e.scroll.scrollLeft,477);assert.equal(e.scroll.scrollTop,133);assert.equal(e.opens(),1);
});
test('cancel synchronization updates order status and feedback without applying an unqueried filter',()=>{
  const e=environment();e.state.room.own.orders=[e.order(17,.2,{side:'buy'})];e.ctx.openMyTrades();
  e.nodes.get('info-side').value='sell';e.scroll.scrollLeft=477;
  e.state.room.own.orders[0].status='cancelled';e.ctx.openMyTrades(true,'委托已撤销',true);
  assert.match(e.nodes.get('my-trades-body').innerHTML,/已撤销/);
  assert.equal(e.nodes.get('info-side').value,'sell');assert.equal(e.state.orderModal.filter.side,'');
  assert.equal(e.nodes.get('room-modal-feedback').textContent,'委托已撤销');assert.equal(e.scroll.scrollLeft,477);
});
test('no account scope or a leaving page cannot open or refresh order dialogs',()=>{
  const e=environment();e.state.username=null;e.ctx.openRoomCancel(12);e.ctx.openMyTrades();assert.equal(e.opens(),0);
  e.state.username='synthetic-user';e.state.room.own.orders=[e.order(17)];e.ctx.openRoomCancel(12);
  const before=e.nodes.get('cancel-orders-body').innerHTML;e.leave();e.state.room.own.orders=[];e.ctx.refreshOrderModal();
  assert.equal(e.nodes.get('cancel-orders-body').innerHTML,before);assert.equal(e.opens(),1);
});
test('fixed own-order identity includes completed, pending, cancelled and expired quantities using the existing order values',()=>{
  const e=environment();e.state.room.own.orders=[e.order(17,.2,{remaining_mwh:.2}),e.order(18,.2,{status:'cancelled',remaining_mwh:.4}),e.order(19,.2,{status:'expired',remaining_mwh:.3})];
  e.ctx.openMyTrades();const html=e.nodes.get('my-trades-body').innerHTML;
  const row=id=>html.split('<tr>').find(part=>part.includes(`class="info-pick" value="${id}"`));
  assert.match(row(17),/<td>0\.500<\/td><td>0\.300<\/td><td>0\.000<\/td><td>0\.200<\/td><td>申报成功<\/td><td>部分成交/);
  assert.match(row(18),/<td>0\.500<\/td><td>0\.100<\/td><td>0\.400<\/td><td>0\.000<\/td><td>已撤销/);
  assert.match(row(19),/<td>0\.500<\/td><td>0\.200<\/td><td>0\.000<\/td><td>0\.000<\/td><td>已到期/);
});
