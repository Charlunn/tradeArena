/* Controlled pending-attempt component regression.
 * Controlled routes exercise actual DOM interactions and both JS page families.
 * These are synthetic component cases, not real-room/financial/socket acceptance.
 * No token/storage values are read by the test. Login uses ordinary fixture UI.
 */
'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PR8_PLAYWRIGHT_PACKAGE||'playwright');
const {roomId,actor,day,baseWorld,baseFusion}=require('./pr8_pending_component_fixtures.cjs');
const root=path.resolve(__dirname,'..'),origin='http://127.0.0.1:18768';
const out=path.resolve(process.argv[2]||'output/pending-attempt-components');
assert.ok(!fs.existsSync(out),'Preserve existing evidence');fs.mkdirSync(out,{recursive:true});
let browser,context,page,world,fusion,postMode,getMode,posts,reads,overviewMode,overviewTargets,worldDays;
const cases=[],errors=[];
const account={username:'component-user',name:'组件本人',role:'member',mode:'assigned'};
async function setup(width){
  world=structuredClone(baseWorld);fusion=structuredClone(baseFusion);posts=0;reads=0;postMode='success';getMode='normal';overviewMode='normal';overviewTargets=[];worldDays=[];
  world.own.hourly=Array.from({length:24},(_,hour)=>({hour,available_buy_mwh:1,available_sell_mwh:0,contract_mwh:0,forecast_mwh:1,planned_meter_mwh:1,uncovered_mwh:1}));
  context=await browser.newContext({viewport:{width,height:900}});page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
  await context.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());if(url.origin!==origin)return route.abort();
    const json=(payload,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(payload)});
    if(url.pathname==='/api/manage/bootstrap')return json({required:false});
    if(url.pathname==='/api/manage/login')return json({account,token:'synthetic-component-token'});
    if(url.pathname==='/api/manage/overview'){
      overviewTargets.push(url.searchParams.get('room_id'));
      if(overviewMode==='restoring')return json({code:'room_restoring',restoring:{room_id:roomId,stage:'replaying',commands_completed:0,commands_total:1},error:'正在恢复当前房间。',account,room_id:roomId},202);
      return json({account,room:{...baseWorld.room,id:roomId},seat:{id:actor,name:'组件主体'},room_session:{id:roomId,token:'synthetic-seat-token',host:false}});
    }
    if(url.pathname==='/api/meta')return json({default_rules:{version:'fixture',trading_weekdays_only:true,fusion_price_min:.01,fusion_price_max:1}});
    if(req.method()==='GET'&&(url.pathname==='/api/world'||url.pathname===`/api/rooms/${roomId}`)){
      reads++;if(getMode==='failure')return route.abort('failed');
      if(url.pathname==='/api/world'){
        const requestedDay=url.searchParams.get('delivery_day');worldDays.push(requestedDay);
        if(requestedDay&&(requestedDay<world.room.start_day||requestedDay>world.room.training_end_day))return json({error:'交割日超出本场范围'},400);
        const payload=structuredClone(world);payload.room.delivery_day=requestedDay||day;return json(payload);
      }
      fusion.selected_delivery_day=url.searchParams.get('delivery_day')||day;return json(fusion);
    }
    if(req.method()==='POST'&&(url.pathname===`/api/rooms/${roomId}/orders`||url.pathname===`/api/world/rooms/${roomId}/orders`)){
      posts++;await new Promise(resolve=>setTimeout(resolve,80));
      if(postMode==='reject')return json({error:'quantity exceeds remaining actor forecast bound'},400);
      if(postMode==='restoring')return json({code:'room_restoring',error:'房间正在恢复，本次未执行。',restoring:true},202);
      // Synthetic accepted effect; only order/action counts, no financial oracle.
      const order={id:100+posts,seat_id:actor,delivery_day:day,period:0,hour:0,side:'buy',price:.2,quantity_mwh:.001,remaining_mwh:.001,status:'open',submitted_day:'2026-11-02'};
      fusion.own.orders.push(order);world.own.orders.push(order);fusion.own.actions_used++;world.own.actions_used=(world.own.actions_used||0)+1;
      if(postMode==='unknown')return route.abort('failed');
      return url.pathname.includes('/api/world/')?json(world):json({accepted:true});
    }
    const routes={'/login':'login.html','/manage':'manage.html','/room':'room.html','/enterprise':'world-enterprise.html','/component-world-trade':'world-trade.html'};
    const file=routes[url.pathname]||url.pathname.replace(/^\/static\//,'');
    const target=path.resolve(root,'static',file);if(!target.startsWith(path.resolve(root,'static')+path.sep)||!fs.existsSync(target))return route.fulfill({status:404,body:''});return route.fulfill({path:target});
  });
  await page.goto(origin+'/login');await page.locator('#login-account').fill(account.username);await page.locator('#login-password').fill('synthetic-password');await page.locator('#login-form button[type=submit]').click();
  await page.locator('#member-enter').waitFor({state:'visible'});await page.locator('#member-enter').click();await page.locator('[data-room-trade="0"]').waitFor({state:'visible'});
}
async function go(view){await page.goto(origin+view+'?room='+roomId+'&delivery_day='+day+'&hour=0');}
async function quick(){await page.locator('[data-room-trade="0"]').click();await page.locator('#room-quick-qty').fill('.001');await page.locator('#room-quick-price').fill('200');}
async function worldQuick(){await go('/component-world-trade');await page.locator('[data-world-trade="0"]').click();await page.locator('#world-order-qty').fill('.001');await page.locator('#world-order-price').fill('200');}
async function close(){await context.unrouteAll({behavior:'wait'});await context.close();context=null;page=null;}
(async()=>{try{
  browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true});
  for(const width of [1440,390]){
    await setup(width);
    for(const illegal of ['not-an-iso-day','2026-02-30','2026-11-06']){
      worldDays=[];await page.goto(origin+'/enterprise?room='+roomId+'&delivery_day='+illegal+'&hour=7');await page.locator('#world-delivery-day').waitFor({state:'visible'});await page.waitForFunction(()=>document.querySelector('#world-delivery-day')?.value==='2026-11-04');assert.equal(new URL(page.url()).searchParams.get('room'),roomId);assert.equal(new URL(page.url()).searchParams.get('delivery_day'),day);assert.match(await page.locator('#world-message').innerText(),/日期|交割日/);assert.equal(posts,0);
      if(illegal!=='2026-11-06')assert.ok(worldDays.every(value=>value!==illegal),'Malformed date must not reach the API');
      await page.locator('#world-delivery-day').fill('2026-11-05');await page.locator('#world-delivery-day').press('Tab');await page.waitForFunction(()=>document.querySelector('#world-delivery-day')?.value==='2026-11-05');assert.equal(new URL(page.url()).searchParams.get('room'),roomId);assert.equal(new URL(page.url()).searchParams.get('delivery_day'),'2026-11-05');assert.equal(posts,0);
    }
    worldDays=[];await page.goto(origin+'/enterprise?delivery_day=2026-02-30');await page.waitForFunction(()=>document.querySelector('#world-empty')?.textContent.includes('格式无效'));assert.deepEqual(worldDays,[]);assert.equal(posts,0);cases.push({width,case:'explicit-room-invalid-ISO-Feb30-range-and-legal-correction-no-write-no-implicit-fallback',posts,passed:true});await close();
    await setup(width);overviewMode='restoring';overviewTargets=[];const originalUrl=origin+'/room?room='+roomId+'&delivery_day='+day+'&hour=7';await page.goto(originalUrl);
    await page.waitForFunction(()=>document.body.dataset.roomSync==='restoring');assert.equal(page.url(),originalUrl);assert.equal(await page.locator('#room-bulk').isDisabled(),true);assert.equal(await page.locator('#room-refresh').isDisabled(),true);assert.equal(posts,0);
    overviewMode='normal';await page.locator('[data-room-trade="7"]').waitFor({state:'visible'});assert.equal(new URL(page.url()).searchParams.get('room'),roomId);assert.equal(new URL(page.url()).searchParams.get('delivery_day'),day);assert.equal(new URL(page.url()).searchParams.get('hour'),'7');assert.ok(overviewTargets.length>=2);assert.ok(overviewTargets.every(target=>target===roomId));assert.equal(posts,0);cases.push({width,case:'overview-cold-202-keeps-explicit-room-day-hour-readonly-until-200',posts,overviewTargets,passed:true});await close();
    await setup(width);postMode='unknown';await quick();await page.locator('#room-quick-form button[type=submit]').click();await page.waitForFunction(()=>document.querySelector('#room-quick-form button[type=submit]')?.disabled&&document.querySelector('#room-quick-feedback')?.textContent.includes('未确认'));assert.equal(posts,1);
    await page.locator('#room-quick-qty').press('Enter');await page.locator('[data-modal-close]').first().click();await page.locator('[data-room-trade="0"]').click();await page.locator('#pending-end').waitFor();assert.equal(await page.locator('#pending-end').isDisabled(),true);assert.equal(posts,1);
    await page.reload();await page.locator('[data-room-trade="0"]').click();assert.equal(await page.locator('#pending-end').isDisabled(),true);assert.equal(posts,1);
    await go('/enterprise');await page.locator('#world-pending-order').waitFor({state:'visible'});assert.equal(await page.locator('#world-pending-end').isDisabled(),true);assert.equal(posts,1);
    await go('/component-world-trade');await page.locator('[data-world-trade="0"]').click();assert.equal(await page.locator('#world-order-dialog').isVisible(),false);assert.equal(posts,1);
    getMode='failure';await page.locator('#world-pending-read').click();await page.waitForFunction(()=>document.querySelector('#world-pending-feedback')?.textContent.includes('读取失败'));assert.equal(await page.locator('#world-pending-end').isDisabled(),true);assert.equal(posts,1);
    getMode='normal';const beforeReads=reads;await page.locator('#world-pending-read').click();await page.waitForFunction(()=>document.querySelector('#world-pending-end')&&!document.querySelector('#world-pending-end').disabled);assert.ok(reads>beforeReads);assert.equal(posts,1);
    await page.locator('#world-pending-end').click();await page.locator('[data-world-trade="0"]').click();assert.equal(await page.locator('#world-order-qty').inputValue(),'');assert.equal(await page.locator('#world-order-price').inputValue(),'');
    postMode='success';await page.locator('#world-order-qty').fill('.001');await page.locator('#world-order-price').fill('200');await page.locator('#world-order-form button[type=submit]').click();await page.waitForFunction(()=>!document.querySelector('#world-order-dialog').open);assert.equal(posts,2);
    // Reverse direction: legacy world-orders unknown blocks the real fusion UI.
    postMode='unknown';await page.locator('[data-world-trade="0"]').click();await page.locator('#world-order-qty').fill('.001');await page.locator('#world-order-price').fill('200');await page.locator('#world-order-form button[type=submit]').click();await page.locator('#world-pending-order').waitFor({state:'visible'});assert.equal(posts,3);
    await go('/room');await page.locator('[data-room-trade="0"]').click();await page.locator('#pending-end').waitFor();assert.equal(await page.locator('#pending-end').isDisabled(),true);assert.equal(posts,3);
    for(const control of await page.locator('.pending-attempt .modal-actions button').all()){
      const box=await control.boundingBox();assert.ok(box&&box.x>=0&&box.y>=0&&box.x+box.width<=width&&box.y+box.height<=900,'Pending controls must be fully in the viewport');
      assert.ok(await control.evaluate(node=>node.scrollWidth<=node.clientWidth+1&&node.scrollHeight<=node.clientHeight+1),'Pending control text must not be clipped');
    }
    await page.screenshot({path:path.join(out,`cross-page-lock-${width}.png`)});cases.push({width,case:'cross-page-reload-explicit-read-and-blank-new-order',posts,passed:true});await close();
    for(const mode of ['reject','restoring','success']){
      await setup(width);postMode=mode;await quick();await page.locator('#room-quick-form button[type=submit]').click();await page.waitForFunction(()=>!document.querySelector('#room-quick-form')||!document.querySelector('#room-quick-form button[type=submit]').disabled);assert.equal(posts,1);
      if(mode!=='success'){postMode='success';await page.locator('#room-quick-qty').fill('.002');await page.locator('#room-quick-form button[type=submit]').click();await page.waitForFunction(()=>!document.querySelector('#room-quick-form'));assert.equal(posts,2);}
      cases.push({width,case:mode+'-allows-manual-correction-or-one-click-success',posts,passed:true});await close();
    }
    for(const mode of ['reject','restoring','success']){
      await setup(width);await worldQuick();postMode=mode;await page.locator('#world-order-form button[type=submit]').click();await page.waitForFunction(()=>!document.querySelector('#world-order-dialog').open||!document.querySelector('#world-order-form button[type=submit]').disabled);assert.equal(posts,1);
      if(mode!=='success'){assert.equal(await page.locator('#world-pending-order').isVisible().catch(()=>false),false);postMode='success';await page.locator('#world-order-qty').fill('.002');await page.locator('#world-order-form button[type=submit]').click();await page.waitForFunction(()=>!document.querySelector('#world-order-dialog').open);assert.equal(posts,2);}
      cases.push({width,case:'legacy-world-'+mode+'-allows-manual-correction-or-one-click-success',posts,passed:true});await close();
    }
  }
}catch(error){errors.push(error.stack);process.exitCode=1;if(page)await page.screenshot({path:path.join(out,'failure.png')}).catch(()=>{});}
finally{if(context)await close().catch(e=>errors.push(e.message));if(browser)await browser.close();if(errors.length)process.exitCode=1;fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({scope:'controlled HTTP/DOM component regression; not real socket, live room, finance or visual acceptance',cases,errors,exit_code:process.exitCode||0},null,2));}})();
