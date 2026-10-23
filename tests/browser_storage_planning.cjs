/* Real rendered storage exposure, isolated synthetic service only. */
const {chromium}=require('playwright'),{spawn}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.join(root,'output/storage-planning-ui');
fs.mkdirSync(out,{recursive:true});
const origin='http://127.0.0.1:18889',log=fs.openSync(path.join(out,'service.log'),'w');
const service=spawn(process.env.PYTHON||'python',['tests/serve_live_fixture.py','--port','18889','--request-profile'],{cwd:root,stdio:['ignore',log,log]});
let browser;
const network=[];
(async()=>{
 for(let i=0;i<90;i++){
  try{if((await fetch(origin+'/api/manage/bootstrap')).ok)break;}catch{}
  if(service.exitCode!==null)throw Error('fixture exited');
  await new Promise(r=>setTimeout(r,500));
 }
 browser=await chromium.launch({headless:true,chromiumSandbox:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{})});
 const errors=[],checks=[];
 async function login(user,width){
  const context=await browser.newContext({viewport:{width,height:900}}),page=await context.newPage();
  page.on('pageerror',e=>errors.push(e.message));
  const requests=new Map();
  page.on('request',request=>{
   const url=new URL(request.url()),row={user,width,path:url.pathname+url.search,method:request.method(),started_at:Date.now()};
   requests.set(request,row);network.push(row);
  });
  page.on('response',response=>{const row=requests.get(response.request());if(row)Object.assign(row,{status:response.status(),response_at:Date.now()});});
  page.on('requestfinished',request=>{const row=requests.get(request);if(row)Object.assign(row,{finished_at:Date.now(),timing:request.timing()});});
  page.on('requestfailed',request=>{const row=requests.get(request);if(row)Object.assign(row,{failed_at:Date.now(),failure:request.failure(),timing:request.timing()});});
  await page.goto(origin+'/login');
  await page.getByRole('textbox',{name:'训练账号'}).fill(user);
  await page.locator('input[type=password]').first().fill('fixture-password-123');
  await page.getByRole('button',{name:/^登\s*录$/}).click();
  await page.waitForURL('**/manage');return page;
 }
 const admin=await login('organizer',1440);
 await admin.getByRole('button',{name:'开赛',exact:true}).click();
 await admin.waitForFunction(()=>document.querySelector('#message').textContent.includes('比赛已开始'),null,{timeout:90000});
 await admin.locator('#clock-pause').click();
 for(const width of [1440,390]){
  const member=await login('buyer2',width);
  await member.locator('#member-workbench').click();
  await member.waitForURL('**/enterprise?**');
  await member.locator('#world-plan-value').waitFor({state:'visible'});
  const discharge=Number(await member.locator('#world-plan-value').getAttribute('min'));
  assert.ok(discharge<0,'fixture must expose a real owned discharge capability');
  await member.locator('#world-plan-value').fill(String(discharge));
  const response=member.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname.endsWith('/plan'));
  await member.locator('#world-plan-submit').click();
  const r=await response,payload=await r.json();assert.equal(r.status(),200,JSON.stringify(payload));
  assert.equal(payload.own.plan.battery_mw,discharge);
  const battery=payload.own.resources.battery;
  const leadHours=(Date.parse(payload.room.delivery_day+'T00:00:00Z')-Date.parse(payload.room.start_day+'T00:00:00Z'))/3600000-payload.room.committed_physical_steps/4;
  assert.ok(battery.stored_mwh*battery.efficiency/(-discharge)<leadHours,'owned inventory must exhaust before the selected delivery day');
  assert.equal(payload.own.hourly.length,24);
  for(const hour of payload.own.hourly)assert.ok(Math.abs(hour.planned_meter_mwh-hour.forecast_mwh)<1e-9,'D+2 battery is exhausted; no phantom supply');
  await member.waitForFunction(()=>document.querySelector('#world-plan-help').textContent.includes('库存'));
  const rows=member.locator('#world-exposure tr');assert.equal(await rows.count(),24);
  for(let hour=0;hour<24;hour++)assert.equal(await rows.nth(hour).locator('td').nth(1).innerText(),await rows.nth(hour).locator('td').nth(2).innerText());
  await member.screenshot({path:path.join(out,`${width}-bounded-storage-exposure.png`),fullPage:true});
  checks.push({width,hours:24,plan_mw:discharge,no_phantom_future_supply:true});
 }
 assert.deepEqual(errors,[]);
 fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({status:'passed',checks,errors,office_network_acceptance:false},null,2));
})().catch(async e=>{
 fs.writeFileSync(path.join(out,'failure.txt'),e.stack);
 if(browser)for(const [i,c] of browser.contexts().entries())for(const [j,p] of c.pages().entries())await p.screenshot({path:path.join(out,`failure-${i}-${j}.png`),fullPage:true}).catch(()=>{});
 console.error(e);process.exitCode=1;
}).finally(async()=>{if(browser)await browser.close();fs.writeFileSync(path.join(out,'network.json'),JSON.stringify(network,null,2));service.kill();});
