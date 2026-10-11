// Preparation only. Run against dedicated, synthetic, preconfigured rooms.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PR8_PLAYWRIGHT_PACKAGE || 'playwright');
const args = Object.fromEntries(process.argv.slice(2).map(x => { const i=x.indexOf('='); if(i<0)throw Error('Use --name=value arguments'); return [x.slice(0,i).replace(/^--/,''),x.slice(i+1)]; }));
const allCases=['initial-room-loading','industrial-stale-get','quick-real-dblclick'],selectedCases=args.cases?args.cases.split(','):allCases;
assert.ok(selectedCases.length&&selectedCases.every(name=>allCases.includes(name)),'Unknown selected case');
for(const k of ['baseURL','user','password','room','day','output'])if(!args[k])throw Error(`Missing --${k}`);
assert.equal(new URL(args.baseURL).origin,'http://127.0.0.1:18768');
const out=path.resolve(args.output); fs.mkdirSync(out,{recursive:true});
const errors=[],results=[],gates=[],bodies=new WeakMap();
const readPayload=response=>bodies.has(response.request())?Promise.resolve(bodies.get(response.request())):response.json();
const redact=s=>String(s).split(args.password).join('[REDACTED]').replace(/\bBearer\s+[^\s"'\\]+/gi,'Bearer [REDACTED]');
const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve};};
function gate(page,match){
 const caught=deferred(),release=deferred(),done=deferred(); let used=false;
 const handler=async route=>{
  if(used||!match(route.request()))return route.fallback(); used=true;
  try{const response=await route.fetch();const payload=await response.json();bodies.set(route.request(),payload);caught.resolve({status:response.status(),payload});await release.promise;await route.fulfill({response});done.resolve();}
  catch(e){const message=redact(e.stack);errors.push({kind:'route',message});caught.resolve({error:message});done.resolve();await route.abort().catch(()=>{});}
 };
 gates.push(release); return {caught,release,done,install:()=>page.route('**/api/**',handler),remove:()=>page.unroute('**/api/**',handler)};
}
const wait=(promise,label)=>Promise.race([promise,new Promise((_,reject)=>{const t=setTimeout(()=>reject(Error(`Timeout: ${label}`)),20000);t.unref();})]);
let browser,context,page;
async function shot(name){await page.screenshot({path:path.join(out,name+'.png')});}
async function check(name,fn){if(!selectedCases.includes(name)){results.push({name,executed:false,passed:null,reason:'Outside this focused run; mandatory full run remains.'});return;}try{const detail=await fn();results.push({name,executed:true,passed:true,...detail});await shot(name);}catch(e){results.push({name,executed:true,passed:false,error:redact(e.stack)});await shot(name+'-failure').catch(()=>{});throw e;}}
const roomPath=`/api/rooms/${encodeURIComponent(args.room)}`;
const roomURL=new URL('/room?'+new URLSearchParams({room:args.room,delivery_day:args.day}),args.baseURL).href;
const worldRoom=args['world-room']||args.room;
const enterpriseURL=new URL('/enterprise?'+new URLSearchParams({room:worldRoom,delivery_day:args.day}),args.baseURL).href;
(async()=>{
 try{
  assert.equal(process.env.USERNAME?.toLowerCase(),'lenovo','Run under Lenovo, not an elevated alternate identity');
  browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true});
  context=await browser.newContext({viewport:{width:Number(args.width||1440),height:900}});
  await context.route('**/*',route=>new URL(route.request().url()).origin===new URL(args.baseURL).origin?route.continue():route.abort('blockedbyclient'));
  page=await context.newPage();page.setDefaultTimeout(15000);
  // Parse real room/world responses before Chromium can evict their bodies.
  // Preserve the actual response; login/session endpoints are not recorded.
  await page.route('**/api/**',async route=>{
   const url=new URL(route.request().url());
   if(url.origin!==new URL(args.baseURL).origin||!(url.pathname===roomPath||url.pathname.startsWith(roomPath+'/')||url.pathname==='/api/world'||url.pathname.startsWith('/api/world/rooms/')))return route.fallback();
   try{const response=await route.fetch();bodies.set(route.request(),await response.json());await route.fulfill({response});}
   catch(e){errors.push({kind:'response-capture',message:redact(e.stack)});await route.abort().catch(()=>{});}
  });
  page.on('pageerror',e=>errors.push({kind:'pageerror',message:redact(e.stack)}));
  page.on('console',m=>{if(m.type()==='error')errors.push({kind:'console',message:redact(m.text())});});
  await page.goto(new URL('/login',args.baseURL).href);
  await page.locator('#login-account').fill(args.user);await page.locator('#login-password').fill(args.password);
  await page.locator('#login-form button[type=submit]').click();await page.waitForURL('**/manage*');
  await check('initial-room-loading',async()=>{
   const g=gate(page,r=>r.method()==='GET'&&new URL(r.url()).pathname===roomPath);await g.install();
   try{
    await page.goto(roomURL);const real=await wait(g.caught.promise,'initial GET capture');assert.equal(real.status,200);
    assert.equal(await page.locator('#room-my-trades').isDisabled(),true);
    assert.equal(await page.locator('#room-bulk').isDisabled(),true);await shot('initial-get-held');
    g.release.resolve();await wait(g.done.promise,'initial GET release');
    await page.locator('#room-my-trades').click();
    await page.locator('#fusion-room-modal').waitFor({state:'visible'});
    const expected=real.payload.own.orders.filter(o=>o.market_type!=='auction').slice(-100).reverse(),count=expected.length;
    assert.match(await page.locator('.info-count').innerText(),new RegExp(`共 ${count} 条`));
    assert.equal(await page.locator('[data-info-period]').count(),count);
    for(let i=0;i<count;i++)assert.equal(await page.locator('[data-info-period]').nth(i).getAttribute('data-info-period'),String(expected[i].period));
    await page.locator('[data-modal-close]').click();await page.locator('#room-bulk').click();
    await page.locator('#room-bulk-form').waitFor({state:'visible'});await page.locator('#fusion-room-modal-close').click();
   }finally{g.release.resolve();await g.remove();}
  });
  await check('industrial-stale-get',async()=>{
   const initial=page.waitForResponse(r=>r.request().method()==='GET'&&new URL(r.url()).pathname==='/api/world'&&r.status()===200);
   await page.goto(enterpriseURL);const base=await readPayload(await initial);
   assert.equal(base.room.delivery_day,args.day);assert.ok(base.own?.plan,'Industrial subject required');
   const mode=page.locator('#world-plan-mode');await mode.waitFor({state:'visible'});
   const before=await mode.inputValue(),selected=before==='avoid_peak'?'normal':'avoid_peak';
   const g=gate(page,r=>r.method()==='GET'&&new URL(r.url()).pathname==='/api/world');await g.install();
   try{
    await page.locator('#world-refresh').click();const old=await wait(g.caught.promise,'old poll GET');assert.equal(old.status,200);
    await mode.focus();await mode.press('Home');if(selected==='avoid_peak')await mode.press('ArrowDown');await mode.press('Enter');await mode.press('Tab');assert.equal(await mode.inputValue(),selected);
    const saved=page.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname===`/api/world/rooms/${worldRoom}/plan`,{timeout:180000});
    await page.locator('#world-plan-form button[type=submit]').click();const response=await saved;assert.equal(response.status(),200);
    const savedPayload=await readPayload(response);assert.equal(savedPayload.own.plan.mode,selected);assert.equal(savedPayload.room.delivery_day,args.day);
    g.release.resolve();await wait(g.done.promise,'old GET release');await page.waitForTimeout(150);
    await page.waitForFunction(()=>document.querySelector('#world-message').textContent==='状态已更新。',null,{timeout:180000});
    assert.equal(await mode.inputValue(),selected);assert.equal(await page.locator('#world-message').innerText(),'状态已更新。');
   }finally{g.release.resolve();await g.remove();}
   const refreshed=page.waitForResponse(r=>r.request().method()==='GET'&&new URL(r.url()).pathname==='/api/world'&&r.status()===200);
   await page.reload();const actual=await readPayload(await refreshed);assert.equal(actual.room.delivery_day,args.day);assert.equal(actual.own.plan.mode,selected);
   await mode.waitFor({state:'visible'});assert.equal(await mode.inputValue(),selected);
   return {day:args.day,beforeMode:before,savedMode:selected};
  });
  await check('quick-real-dblclick',async()=>{
   const initial=page.waitForResponse(r=>r.request().method()==='GET'&&new URL(r.url()).pathname===roomPath&&r.status()===200);
   await page.goto(roomURL);const before=await readPayload(await initial);assert.ok(before.own.actions_remaining>=1);
   await page.locator('[data-room-trade]:enabled').first().click();const form=page.locator('#room-quick-form');await form.waitFor({state:'visible'});
   const cap=Number(await page.locator('#room-quick-qty').getAttribute('max'));assert.ok(cap>=.001);
   const price=page.locator('#room-quick-price'),min=Number(await price.getAttribute('min')),max=Number(await price.getAttribute('max'));
   await page.locator('#room-quick-qty').fill('0.001');await price.fill(String(Math.ceil((max>0?(min+max)/2:Math.max(min,300))*1000)/1000));
   const posts=[];const listener=r=>{if(r.method()==='POST'&&new URL(r.url()).pathname===roomPath+'/orders')posts.push({body:r.postDataJSON()});};page.on('request',listener);
   const g=gate(page,r=>r.method()==='POST'&&new URL(r.url()).pathname===roomPath+'/orders');await g.install();
   try{
    await form.locator('button[type=submit]').dblclick();const submitted=await wait(g.caught.promise,'actual order response');assert.equal(submitted.status,200);
    assert.equal(posts.length,1);assert.equal(await form.locator('button[type=submit]').isDisabled(),true);
    const fresh=page.waitForResponse(r=>r.request().method()==='GET'&&new URL(r.url()).pathname===roomPath&&r.status()===200);
    g.release.resolve();await wait(g.done.promise,'order release');const after=await readPayload(await fresh);
    assert.equal(after.own.actions_used,before.own.actions_used+1);assert.equal(after.own.actions_remaining,before.own.actions_remaining-1);
    await page.waitForTimeout(250);assert.equal(posts.length,1);results.push({name:'quick-post-evidence',postCount:posts.length,request:posts[0].body,actionsBefore:before.own.actions_used,actionsAfter:after.own.actions_used});
   }finally{g.release.resolve();await g.remove();page.off('request',listener);}
  });
  assert.equal(errors.length,0,'Browser console/page errors present');
 }catch(e){process.exitCode=1;fs.writeFileSync(path.join(out,'failure.txt'),redact(e.stack));}
 finally{
  for(const g of gates)g.resolve();
  if(page)await page.unrouteAll({behavior:'wait'}).catch(e=>errors.push({kind:'cleanup',message:redact(e.stack)}));
  if(context)await context.unrouteAll({behavior:'wait'}).catch(e=>errors.push({kind:'cleanup',message:redact(e.stack)}));
  fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({time:new Date().toISOString(),room:args.room,worldRoom,day:args.day,viewport:Number(args.width||1440),selectedCases,results,errors,passed:!process.exitCode&&selectedCases.every(name=>results.find(r=>r.name===name)?.passed===true)},null,2));
  if(context)await context.close();if(browser)await browser.close();
 }
})();
