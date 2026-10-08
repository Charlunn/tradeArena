'use strict';
// Hold a real old-day GET while ordinary UI selects another delivery day.
const fs=require('node:fs'),path=require('node:path'),{execFileSync}=require('node:child_process');
const {chromium}=require(process.env.PR8_PLAYWRIGHT_PACKAGE||'playwright');
const args=Object.fromEntries(process.argv.slice(2).map(v=>{const i=v.indexOf('=');return[v.slice(0,i).replace(/^--/,''),v.slice(i+1)];}));
for(const key of ['room','day','target','username','password','output'])if(!args[key])throw Error(`Missing ${key}`);
const origin='http://127.0.0.1:18768',rid=args.room,out=path.resolve(args.output);
fs.mkdirSync(out,{recursive:true});
if(fs.existsSync(path.join(out,'results.json')))throw Error('Refusing to overwrite evidence');
const redact=value=>String(value).split(args.password).join('[REDACTED]');
let browser,release,gate=false,entered;
const responses=[],errors=[],report={room:rid,sourceCommit:execFileSync('git',['rev-parse','HEAD'],{encoding:'utf8'}).trim(),sandbox:true,width:Number(args.width||1440),boundary:'Actual GET held to simulate latency; no fabricated business responses, orders or clock actions.'};
(async()=>{try{
  if(process.env.USERNAME?.toLowerCase()!=='lenovo')throw Error('Unexpected execution identity');
  browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true});
  const context=await browser.newContext({viewport:{width:report.width,height:900}}),page=await context.newPage();
  await context.route('**/*',r=>new URL(r.request().url()).origin===origin?r.continue():r.abort('blockedbyclient'));
  page.on('pageerror',e=>errors.push({kind:'pageerror',message:redact(e.message)}));
  page.on('response',r=>{const u=new URL(r.url());if(u.pathname==='/api/rooms/'+rid)responses.push({day:u.searchParams.get('delivery_day'),http:r.status()});});
  await page.goto(origin+'/login');await page.locator('#login-account').fill(args.username);await page.locator('#login-password').fill(args.password);
  await page.locator('#login-form button[type=submit]').click();await page.waitForURL('**/manage*');
  await page.goto(origin+'/room?'+new URLSearchParams({room:rid,delivery_day:args.day}));
  await page.locator(`[data-delivery-day="${args.day}"][aria-current="date"]`).waitFor();
  const held=new Promise(resolve=>{entered=resolve;}),resume=new Promise(resolve=>{release=resolve;});
  await page.route('**/api/rooms/'+rid+'*',async route=>{
    const u=new URL(route.request().url());
    if(gate&&route.request().method()==='GET'&&u.searchParams.get('delivery_day')===args.day){
      gate=false;const response=await route.fetch();entered();await resume;await route.fulfill({response});
    }else await route.continue();
  });
  gate=true;await page.locator('#room-refresh').click();
  let timer;await Promise.race([held,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('Held actual GET not reached')),20000);})]);clearTimeout(timer);
  await page.locator(`[data-delivery-day="${args.target}"]`).click();report.requestedDay=args.target;
  report.tradeDisabledDuringSelection=await page.locator('#room-bulk').isDisabled();release();
  try{await page.waitForFunction(day=>document.querySelector('#fusion-room-day')?.value===day&&new URL(location.href).searchParams.get('delivery_day')===day,args.target,{timeout:9000});report.selectionPreserved=true;}
  catch(e){report.selectionPreserved=false;report.selectionError=redact(e.message);}
  report.actualBeforeReload=await page.locator('#fusion-room-day').inputValue();report.urlBeforeReload=page.url();
  await page.screenshot({path:path.join(out,'after-held-read.png')});
  await page.reload();await page.locator('[data-delivery-day][aria-current="date"]').waitFor();
  report.actualAfterReload=await page.locator('#fusion-room-day').inputValue();report.urlAfterReload=page.url();
  await page.screenshot({path:path.join(out,'after-reload.png')});
  report.status=report.selectionPreserved&&report.tradeDisabledDuringSelection&&report.actualAfterReload===report.requestedDay&&errors.length===0?'PASS':'FAIL';
}catch(e){report.status='FAIL';report.error=redact(e.message);}finally{
  if(release)release();if(browser)await browser.close();report.responses=responses;report.errors=errors;
  fs.writeFileSync(path.join(out,'results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report));
  if(report.status!=='PASS')process.exitCode=1;
}})();
