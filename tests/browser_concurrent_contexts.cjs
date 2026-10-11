'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PR8_PLAYWRIGHT_PACKAGE||'playwright');
const args=Object.fromEntries(process.argv.slice(2).map(v=>{const i=v.indexOf('=');return[v.slice(0,i).replace(/^--/,''),v.slice(i+1)];}));
for(const k of ['room','day','password','output'])assert.ok(args[k],`Missing ${k}`);
const origin='http://127.0.0.1:18768',out=path.resolve(args.output),width=Number(args.width||1440),hour=Number(args.hour||23);
fs.mkdirSync(out,{recursive:true});
const errors=[],results=[],bodies=new WeakMap(),actors=[['seller',args.seller||'qa2_gen','gen_hydro_001',.020],['buyer1',args.buyer1||'qa2_load','load_cement_002',.015],['buyer2',args.buyer2||'qa2_retail','retailer_001',.015]];
const red=s=>String(s).split(args.password).join('[REDACTED]').replace(/\bBearer\s+[^\s"'\\]+/gi,'Bearer [REDACTED]');
const readPayload=r=>bodies.has(r.request())?Promise.resolve(bodies.get(r.request())):r.json();
let browser;
const active=[];
(async()=>{
 try{
  assert.equal(process.env.USERNAME.toLowerCase(),'lenovo');
  browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true});
  for(const [role,user,seat,quantity] of actors){
   const context=await browser.newContext({viewport:{width,height:900}}),page=await context.newPage();active.push({role,context,page,seat,quantity});
   await context.route('**/*',async r=>{
    const u=new URL(r.request().url());if(u.origin!==origin)return r.abort('blockedbyclient');
    const roomPath=`/api/rooms/${args.room}`;
    if(u.pathname!==roomPath&&!u.pathname.startsWith(roomPath+'/'))return r.continue();
    try{const response=await r.fetch();bodies.set(r.request(),await response.json());await r.fulfill({response});}
    catch(e){errors.push({role,kind:'response-capture',message:red(e.stack)});await r.abort().catch(()=>{});}
   });
   page.on('pageerror',e=>errors.push({role,kind:'pageerror',message:red(e.message)}));
   page.on('console',m=>{if(m.type()==='error')errors.push({role,kind:'console',message:red(m.text())});});
   await page.goto(origin+'/login');await page.locator('#login-account').fill(user);await page.locator('#login-password').fill(args.password);
   await page.locator('#login-form button[type=submit]').click();await page.waitForURL('**/manage*');
   const response=page.waitForResponse(r=>new URL(r.url()).pathname===`/api/rooms/${args.room}`&&r.status()===200);
   await page.goto(origin+'/room?'+new URLSearchParams({room:args.room,delivery_day:args.day}));
   const before=await readPayload(await response);active.at(-1).before=before;
   assert.equal(before.own.seat_id,seat);assert.equal(before.selected_delivery_day,args.day);
   assert.equal(before.book.filter(o=>o.delivery_day===args.day&&o.period===hour).length,0,'Use an empty public period, with NPC disabled');
   await page.evaluate(marker=>localStorage.setItem('pr8-qa-context-marker',marker),role);
   await page.locator(`[data-room-trade="${hour}"]`).click();await page.locator('#room-quick-form').waitFor({state:'visible'});
   assert.ok(Number(await page.locator('#room-quick-qty').getAttribute('max'))>=quantity);
   await page.locator('#room-quick-qty').fill(String(quantity));await page.locator('#room-quick-price').fill('200');
   await page.screenshot({path:path.join(out,role+'-ready.png')});
  }
  const postResponse=p=>p.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname===`/api/rooms/${args.room}/orders`,{timeout:180000});
  const sellerResponse=postResponse(active[0].page);await active[0].page.locator('#room-quick-form button[type=submit]').click();
  const seller=await sellerResponse;assert.equal(seller.status(),200);const opened=await readPayload(seller);
  const oldIds=new Set(active[0].before.own.orders.map(o=>o.id));const newSeller=opened.own.orders.find(o=>!oldIds.has(o.id));
  assert.ok(newSeller);assert.equal(newSeller.remaining_mwh,.020);
  const pending=active.slice(1).map(a=>postResponse(a.page));
  await Promise.all(active.slice(1).map(a=>a.page.locator('#room-quick-form button[type=submit]').click()));
  const responses=await Promise.all(pending);for(const r of responses)assert.equal(r.status(),200);
  const after=[];
  for(const a of active){
   const response=a.page.waitForResponse(r=>new URL(r.url()).pathname===`/api/rooms/${args.room}`&&r.status()===200);
   await a.page.locator('#room-refresh').click();const data=await readPayload(await response);after.push(data);
   assert.equal(data.own.seat_id,a.seat);assert.equal(data.own.actions_used,a.before.own.actions_used+1);
   assert.equal(await a.page.evaluate(()=>localStorage.getItem('pr8-qa-context-marker')),a.role);
   await a.page.locator('#room-my-trades').click();await a.page.screenshot({path:path.join(out,a.role+'-result.png')});
   await a.page.locator('#fusion-room-modal-close').click();
  }
  const order=after[0].own.orders.find(o=>o.id===newSeller.id);assert.equal(order.remaining_mwh,0);
  const buyerOrders=after.slice(1).map((d,i)=>d.own.orders.find(o=>!new Set(active[i+1].before.own.orders.map(x=>x.id)).has(o.id)));
  assert.ok(buyerOrders.every(Boolean));assert.ok(Math.abs(buyerOrders.reduce((s,o)=>s+o.quantity_mwh-o.remaining_mwh,0)-.020)<1e-10);
  assert.ok(Math.abs(buyerOrders.reduce((s,o)=>s+o.remaining_mwh,0)-.010)<1e-10);
  results.push({name:'two-real-context-buyers',passed:true,sellerQuantity:.020,buyers:buyerOrders.map(o=>({id:o.id,quantity:o.quantity_mwh,remaining:o.remaining_mwh})),status:responses.map(r=>r.status()),hour,priceYuanPerMwh:200});
  await active[0].page.locator('#account-menu summary').click();await active[0].page.locator('#room-logout').click();await active[0].page.waitForURL('**/login');
  for(const a of active.slice(1)){
   const response=a.page.waitForResponse(r=>new URL(r.url()).pathname===`/api/rooms/${args.room}`&&r.status()===200);
   await a.page.reload();assert.equal((await readPayload(await response)).own.seat_id,a.seat);
   assert.equal(await a.page.evaluate(()=>localStorage.getItem('pr8-qa-context-marker')),a.role);await a.page.screenshot({path:path.join(out,a.role+'-after-other-logout.png')});
  }
  results.push({name:'isolated-identity-qa-marker-and-logout',passed:true,scope:'Only this test marker was read; no authentication/session storage inspected'});
  assert.equal(errors.length,0);
 }catch(e){process.exitCode=1;fs.writeFileSync(path.join(out,'failure.txt'),red(e.stack));for(const a of active)await a.page.screenshot({path:path.join(out,a.role+'-failure.png')}).catch(()=>{});}
 finally{
  for(const a of active){await a.context.unrouteAll({behavior:'wait'}).catch(e=>errors.push({role:a.role,kind:'cleanup',message:red(e.stack)}));await a.context.close().catch(e=>errors.push({role:a.role,kind:'close',message:red(e.stack)}));}
  if(browser)await browser.close().catch(e=>errors.push({kind:'browser-close',message:red(e.stack)}));
  if(errors.length)process.exitCode=1;
  fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({time:new Date().toISOString(),room:args.room,day:args.day,width,sandbox:true,results,errors,passed:!process.exitCode},null,2));
 }
})();
