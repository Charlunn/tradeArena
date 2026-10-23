/* Real DOM/API weather forecast vs delayed onsite actuals; synthetic fixture. */
const {chromium}=require('playwright'),{spawn}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.join(root,'output/rooftop-weather-ui');
fs.mkdirSync(out,{recursive:true});
const origin='http://127.0.0.1:18890',log=fs.openSync(path.join(out,'service.log'),'w');
const service=spawn(process.env.PYTHON||'python',['tests/serve_live_fixture.py','--port','18890'],{cwd:root,stdio:['ignore',log,log]});
let browser;
(async()=>{
 for(let i=0;i<90;i++){
  try{if((await fetch(origin+'/api/manage/bootstrap')).ok)break;}catch{}
  if(service.exitCode!==null)throw Error('fixture exited');
  await new Promise(r=>setTimeout(r,500));
 }
 browser=await chromium.launch({headless:true,chromiumSandbox:true});
 const errors=[],checks=[];
 async function login(user){
  const context=await browser.newContext({viewport:{width:1440,height:900}}),page=await context.newPage();
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',m=>{if(['error','warning'].includes(m.type()))errors.push(m.text());});
  await page.goto(origin+'/login');await page.getByRole('textbox',{name:'训练账号'}).fill(user);
  await page.locator('input[type=password]').first().fill('fixture-password-123');
  await page.getByRole('button',{name:/^登\s*录$/}).click();await page.waitForURL('**/manage');return page;
 }
 const admin=await login('organizer');
 await admin.getByRole('button',{name:'开赛',exact:true}).click();
 await admin.waitForFunction(()=>document.querySelector('#message').textContent.includes('比赛已开始'),null,{timeout:90000});
 await admin.locator('#clock-pause').click();
 const member=await login('buyer');
 function snapshotAfter(step){return member.waitForResponse(async r=>{
  const u=new URL(r.url());if(r.request().method()!=='GET'||u.pathname!=='/api/world'||u.searchParams.get('view')!=='enterprise'||r.status()!==200)return false;
  const d=await r.json();return d.own?.production_summary?.forecast_issued_step>step;
 });}
 const first=snapshotAfter(-1);await member.locator('#member-workbench').click();
 await member.waitForURL('**/enterprise?**');const initial=await(await first).json();
 await member.locator('#world-onsite-energy').waitFor({state:'visible'});
 assert.match(await member.title(),/企业工作台/);
 await member.getByRole('heading',{name:'企业工作台',exact:true}).waitFor();
 assert.equal(await member.locator('vite-error-overlay,#nextjs__container_errors').count(),0);
 assert.equal(initial.own.production_summary.forecast_issued_step,initial.room.committed_physical_steps);
 assert.equal(initial.own.production_summary.forecast_method,'issued-room-weather-own-onsite-v1');
 assert.ok(initial.own.production_summary.onsite_pv_mwh>0);
 assert.match(await member.locator('#world-onsite-energy').innerText(),/预测自用光伏.*非实际/);
 await member.evaluate(()=>window.scrollTo(0,0));
 await member.screenshot({path:path.join(out,'1440-before-actual.png'),fullPage:false});
 await admin.locator('#clock-step').click();
 await admin.locator('#clock-end-trading').waitFor({state:'visible'});
 const response=snapshotAfter(initial.room.committed_physical_steps+4);
 await admin.locator('#clock-end-trading').click();
 const actual=await(await response).json();
 assert.ok(actual.own.telemetry.observed_pv_mwh>0);
 assert.equal(actual.own.telemetry.visible_points,actual.room.committed_physical_steps-16);
 assert.deepEqual(actual.own.initial_contracts,initial.own.initial_contracts);
 assert.equal(actual.forecast.issued_step,actual.own.production_summary.forecast_issued_step);
 for(let hour=0;hour<24;hour++)assert.equal(actual.own.hourly[hour].forecast_mwh,actual.own.production_summary.hourly_forecast_mwh[hour]);
 await member.waitForFunction(step=>{
  const text=document.querySelector('#world-onsite-energy').textContent;
  return text.includes(`发行第 ${step} 点`)&&text.includes('240 分钟');
 },actual.room.committed_physical_steps);
 for(const width of [1440,390]){
  await member.setViewportSize({width,height:900});await member.evaluate(()=>window.scrollTo(0,0));
  const text=await member.locator('#world-onsite-energy').innerText();
  assert.match(text,/所选交割日/);assert.match(text,/当前交易日/);assert.match(text,/已可见.*自用光伏/);
  assert.equal(await member.locator('#world-exposure tr').count(),24);
  await member.screenshot({path:path.join(out,`${width}-forecast-and-visible-actual.png`),fullPage:true});
  checks.push({width,forecast_issued_step:actual.own.production_summary.forecast_issued_step,
   observed_pv_mwh:actual.own.telemetry.observed_pv_mwh,visible_points:actual.own.telemetry.visible_points,
   delay_minutes:actual.own.telemetry.delay_minutes,contract_unchanged:true});
 }
 assert.deepEqual(errors,[]);
 fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({status:'passed',checks,errors,
  browser_plugin:'not available; existing Playwright workflow used',office_network_acceptance:false},null,2));
})().catch(async e=>{
 fs.writeFileSync(path.join(out,'failure.txt'),e.stack);
 if(browser)for(const [i,c] of browser.contexts().entries())for(const [j,p] of c.pages().entries())await p.screenshot({path:path.join(out,`failure-${i}-${j}.png`),fullPage:true}).catch(()=>{});
 console.error(e);process.exitCode=1;
}).finally(async()=>{if(browser)await browser.close();service.kill();});
