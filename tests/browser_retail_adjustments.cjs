/* Real member API/DOM: nonzero wholesale corrections and contract-specific basis. */
const {chromium}=require('playwright'),{spawn}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=process.env.RETAIL_UI_OUTPUT||path.join(root,'output/retail-adjustments-ui');
fs.mkdirSync(out,{recursive:true});const checks=[],errors=[];let browser;
const isOwnWorldResponse=require('./retail_browser_response.cjs');
(async()=>{
 browser=await chromium.launch({headless:true,chromiumSandbox:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{})});
 for(const [index,mode] of ['cost_plus','fixed_price'].entries()){
  const port=18891+index,origin=`http://127.0.0.1:${port}`,log=fs.openSync(path.join(out,`${mode}-service.log`),'w');
  const service=spawn(process.env.PYTHON||'python',['tests/serve_retail_adjustment_fixture.py','--port',String(port),'--mode',mode],{cwd:root,stdio:['ignore',log,log]});const contexts=[];
  try{
   let healthy=false;
   for(let i=0;i<90;i++){
    try{if((await fetch(origin+'/api/manage/bootstrap')).ok){healthy=true;break;}}catch{}
    if(service.exitCode!==null)throw Error('retail fixture exited');await new Promise(r=>setTimeout(r,500));
   }
   assert.ok(healthy,'actual fixture bootstrap');
   for(const width of [1440,390]){
    const context=await browser.newContext({viewport:{width,height:900}});contexts.push(context);const page=await context.newPage();
    page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
    await page.goto(origin+'/login');await page.getByRole('textbox',{name:'训练账号'}).fill('buyer');await page.locator('input[type=password]').first().fill('fixture-password-123');await page.getByRole('button',{name:/^登\s*录$/}).click();await page.waitForURL('**/manage');
    const initial=page.waitForResponse(isOwnWorldResponse);
    await page.locator('#member-workbench').click();await page.waitForURL('**/enterprise?**');const ledger=(await (await initial).json()).own.retail_statement;
    await page.locator('#retail-contract-panel').waitFor({state:'visible'});await page.waitForFunction(()=>document.querySelector('#retail-client-bills')?.children.length===2);
    assert.ok((await page.title()).length>0);assert.match(page.url(),/\/enterprise\?/);
    assert.match(await page.locator('#retail-contract-summary').innerText(),/按已公布区间累计测算/);
    const basis=await page.locator('#retail-contract-basis').innerText();assert.match(basis,mode==='fixed_price'?/固定价客户应收/:/成本加成客户应收/);assert.match(basis,/不是独立客户日账单/);
    assert.ok(ledger&&ledger.recovery_pending_points>0,'new month must retain actual pending references');assert.equal(ledger.contract.mode,mode);assert.equal(ledger.clients.length,2);
    assert.equal(Math.round((ledger.retail_revenue_yuan-ledger.wholesale_energy_cost_yuan)*100),Math.round(ledger.energy_margin_yuan*100));
    const before=JSON.stringify(ledger),response=page.waitForResponse(isOwnWorldResponse);
    await page.locator('#world-refresh').click();const payload=await (await response).json();assert.equal(JSON.stringify(payload.own.retail_statement),before,'refresh must not duplicate correction or fee');
    await page.waitForFunction(()=>document.querySelector('#world-message')?.textContent.includes('已刷新'));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'no page-wide narrow overflow');
    await page.locator('#retail-contract-panel').screenshot({path:path.join(out,`${mode}-${width}.png`)});checks.push({mode,width,pending_points:ledger.recovery_pending_points,known_wholesale_yuan:ledger.wholesale_energy_cost_yuan,known_energy_margin_yuan:ledger.energy_margin_yuan,repeat_refresh_equal:true});
   }
  }catch(error){
   for(const [i,context] of contexts.entries())for(const [j,page] of context.pages().entries())await page.screenshot({path:path.join(out,`${mode}-failure-${i}-${j}.png`),fullPage:true}).catch(()=>{});
   throw error;
  }finally{for(const c of contexts)await c.close();service.kill();await new Promise(resolve=>{if(service.exitCode!==null)return resolve();service.once('exit',resolve);});fs.closeSync(log);}
 }
 assert.deepEqual(errors,[]);fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({status:'passed',checks,errors,scope:'Actual managed synthetic rooms, both contracts, pending November references and nonzero October corrections; not office LAN.'},null,2));
})().catch(e=>{fs.writeFileSync(path.join(out,'failure.txt'),e.stack);console.error(e);process.exitCode=1;}).finally(async()=>{if(browser)await browser.close();});
