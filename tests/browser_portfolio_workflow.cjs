/* Rendered UI acceptance, synthetic fixtures only. Not a claim of blind testing. */
const {chromium}=require('playwright'),{spawn}=require('node:child_process'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.join(root,'output/portfolio-ui');fs.mkdirSync(out,{recursive:true});
const origin='http://127.0.0.1:18884',log=fs.openSync(path.join(out,'service.log'),'w');
const service=spawn(process.env.PYTHON||'python',['tests/serve_live_fixture.py','--port','18884','--full','--selection','--portfolios'],{cwd:root,stdio:['ignore',log,log]});
let browser;const errors=[],reports=[],memberPages=[];
async function login(page,name){await page.goto(origin+'/login');await page.getByRole('textbox',{name:'训练账号'}).fill(name);await page.locator('input[type=password]').first().fill('fixture-password-123');await page.getByRole('button',{name:/^登\s*录$/}).click();await page.waitForURL('**/manage');}
(async()=>{
 for(let i=0;i<120;i++){try{if((await fetch(origin+'/api/manage/bootstrap')).ok)break;}catch{}if(service.exitCode!==null)throw Error('fixture stopped');await new Promise(r=>setTimeout(r,500));}
 browser=await chromium.launch({headless:true,chromiumSandbox:true});
 for(const [index,width] of [1440,390].entries()){
  const ctx=await browser.newContext({viewport:{width,height:900}}),page=await ctx.newPage();page.on('pageerror',e=>errors.push(e.message));
  await login(page,'chooser'+(index+1));
  await page.getByLabel('我的任务身份').selectOption('generator');await page.getByLabel('发电类型／用电行业').selectOption('mixed');
  const size=page.locator('#self-panel').getByLabel('主体规模');await size.selectOption({label:await size.locator('option').nth(1).innerText()});
  await page.screenshot({path:path.join(out,`${width}-mixed-selection.png`),fullPage:true});
  await page.getByRole('button',{name:'确认并分配主体'}).click();await page.getByLabel('当前企业交易单元').waitFor();
  const units=await page.getByLabel('当前企业交易单元').locator('option').evaluateAll(nodes=>nodes.map(n=>({value:n.value,label:n.textContent})));
  assert.ok(units.length>=2);const first=units[0].value,second=units[1].value;
  await page.getByLabel('当前企业交易单元').selectOption(second);await page.waitForURL(url=>url.searchParams.get('unit')===second);await page.getByLabel('当前企业交易单元').waitFor();
  await page.locator('#member-workbench').click();await page.waitForURL('**/enterprise?**');await page.locator('#generation-company-panel').waitFor({state:'visible'});
  assert.equal(new URL(page.url()).searchParams.get('unit'),second);assert.equal(await page.getByLabel('当前企业交易单元').inputValue(),second);
  await page.screenshot({path:path.join(out,`${width}-company-statement.png`),fullPage:true});
  await page.getByRole('link',{name:'交易中心',exact:true}).click();await page.waitForURL('**/room?**');await page.getByLabel('当前企业交易单元').waitFor();assert.equal(await page.getByLabel('当前企业交易单元').inputValue(),second);
  const tab2=await ctx.newPage();tab2.on('pageerror',e=>errors.push(e.message));await tab2.goto(page.url().replace('unit='+second,'unit='+first));
  // A new tab needs its own authenticated login (sessionStorage is not shared).
  if(new URL(tab2.url()).pathname==='/login'){await login(tab2,'chooser'+(index+1));await tab2.getByRole('button',{name:'进入融合交易房间'}).click();}
  await tab2.getByLabel('当前企业交易单元').waitFor();await tab2.getByLabel('当前企业交易单元').selectOption(first);await tab2.waitForURL(url=>url.searchParams.get('unit')===first);
  await page.reload();await page.getByLabel('当前企业交易单元').waitFor();assert.equal(await page.getByLabel('当前企业交易单元').inputValue(),second);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'unit selector must not create page overflow');
  await page.screenshot({path:path.join(out,`${width}-independent-trading-unit.png`),fullPage:true});
  reports.push({width,units,checks:['category claim','company statement','unit-preserving navigation','independent tab selection','refresh preservation']});
  memberPages.push(page);
 }
 const ctx=await browser.newContext({viewport:{width:1440,height:900}}),p=await ctx.newPage();p.on('pageerror',e=>errors.push(e.message));await login(p,'chooser3');
 await p.getByLabel('我的任务身份').selectOption('retailer');const category=p.getByLabel('发电类型／用电行业');await category.selectOption({label:await category.locator('option').nth(1).innerText()});const size=p.locator('#self-panel').getByLabel('主体规模');await size.selectOption({label:await size.locator('option').nth(1).innerText()});await p.getByRole('button',{name:'确认并分配主体'}).click();await p.locator('#member-workbench').waitFor({state:'visible'});await p.locator('#member-workbench').click();await p.locator('#retail-contract-panel').waitFor({state:'visible'});assert.ok(await p.locator('#retail-client-bills tr').count()>0);await p.screenshot({path:path.join(out,'retailer-contract-clients.png'),fullPage:true});
 const adminContext=await browser.newContext({viewport:{width:1440,height:900}}),admin=await adminContext.newPage();admin.on('pageerror',e=>errors.push(e.message));await login(admin,'organizer');
 await admin.getByRole('button',{name:'开赛',exact:true}).click();await admin.waitForFunction(()=>document.querySelector('#message').textContent.includes('比赛已开始'),null,{timeout:90000});
 await admin.locator('#clock-pause').click();await admin.getByRole('button',{name:'结束准备并开盘',exact:true}).click();await admin.waitForFunction(()=>document.querySelector('#manage-clock-status').textContent.includes('交易阶段'));
 for(const [i,page] of memberPages.entries()){
  const entry=page.getByRole('link',{name:'滚动撮合交易申报',exact:true});if(!await entry.isVisible())await page.getByRole('button',{name:'展开菜单',exact:true}).click();await entry.click();if(page.viewportSize().width<850&&await page.getByRole('button',{name:'收起菜单',exact:true}).isVisible())await page.getByRole('button',{name:'收起菜单',exact:true}).click();await page.locator('[data-room-trade="12"]').click();await page.getByLabel('卖出',{exact:true}).check();await page.locator('#room-quick-qty').fill('1');await page.locator('#room-quick-price').fill('284');await page.getByRole('button',{name:'确 定',exact:true}).click();await page.locator('#room-quick-form').waitFor({state:'hidden'});
  assert.match(await page.locator('#room-action-usage').innerText(),/已申报\/撤销笔数：1/);await page.screenshot({path:path.join(out,`unit-order-${i}.png`),fullPage:true});
 }
 const buyerContext=await browser.newContext({viewport:{width:1440,height:900}}),buyer=await buyerContext.newPage();buyer.on('pageerror',e=>errors.push(e.message));await login(buyer,'buyer');await buyer.getByRole('button',{name:'进入融合交易房间',exact:true}).click();await buyer.getByRole('link',{name:'滚动撮合交易申报',exact:true}).click();await buyer.locator('[data-room-trade="12"]').click();await buyer.getByLabel('买入',{exact:true}).check();await buyer.locator('#room-quick-qty').fill('2');await buyer.locator('#room-quick-price').fill('284');await buyer.getByRole('button',{name:'确 定',exact:true}).click();await buyer.locator('#room-quick-form').waitFor({state:'hidden'});await buyer.locator('#room-my-trades').click();await buyer.getByRole('button',{name:'成交信息',exact:true}).click();await buyer.waitForFunction(()=>document.querySelectorAll('#my-trades-body tr').length===2);await buyer.screenshot({path:path.join(out,'buyer-two-company-fills.png'),fullPage:true});
 for(let day=0;day<3;day++){
  if(await admin.getByRole('button',{name:'结束准备并开盘',exact:true}).isVisible()){await admin.getByRole('button',{name:'结束准备并开盘',exact:true}).click();await admin.locator('#clock-end-trading').waitFor({state:'visible'});}
  if(await admin.locator('#clock-end-trading').isVisible())await admin.locator('#clock-end-trading').click();
  await admin.locator('#manage-day').waitFor({state:'visible'});const oldDay=await admin.locator('#summary-day').innerText();await admin.locator('#manage-day').click();await admin.waitForFunction(old=>document.querySelector('#summary-day').textContent!==old||document.querySelector('#summary-status').textContent==='已结束',oldDay,{timeout:120000});
 }
 assert.equal(await admin.locator('#summary-status').innerText(),'已结束');
 await p.reload();await p.locator('#retail-contract-panel').waitFor({state:'visible'});assert.doesNotMatch(await p.locator('#retail-contract-summary').innerText(),/已实现用电 0\.000 MWh/);await p.screenshot({path:path.join(out,'retailer-final-bill.png'),fullPage:true});
 for(const [i,page] of memberPages.entries()){await page.locator('#account-menu').click();await page.locator('#account-world').click();await page.locator('#generation-company-panel').waitFor({state:'visible'});assert.doesNotMatch(await page.locator('#generation-company-statement').innerText(),/已知净付款合计 0\.00 元/);await page.screenshot({path:path.join(out,`company-final-${i}.png`),fullPage:true});}
 await p.setViewportSize({width:390,height:900});await p.locator('#retail-contract-panel').scrollIntoViewIfNeeded();assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'retailer page must not overflow');await p.getByRole('region',{name:'代理客户账单'}).hover();await p.mouse.wheel(600,0);await p.waitForFunction(()=>{const e=document.querySelector('#retail-contract-panel .table-scroll');return e.scrollLeft>0||e.scrollWidth<=e.clientWidth;});await p.screenshot({path:path.join(out,'retailer-final-mobile.png'),fullPage:true});
 reports.push({full_visible_cycle:'three simulated days, two company unit sells matched by buyer, final company and retailer statements'});
 // Organizer creates the next room through the visible form with fixed retail pricing.
 await admin.locator('#start-day').fill('2026-10-19');await admin.locator('#retail-mode').selectOption('fixed_price');assert.equal(await admin.locator('#retail-rate').inputValue(),'260');await admin.locator('#create-room button[type=submit]').click();await admin.waitForFunction(()=>document.querySelector('#message').textContent.includes('培训房间已创建'),null,{timeout:90000});
 await p.goto(origin+'/manage');await p.getByLabel('我的任务身份').selectOption('retailer');const freshCategory=p.getByLabel('发电类型／用电行业');await freshCategory.selectOption({label:await freshCategory.locator('option').nth(1).innerText()});const freshSize=p.locator('#self-panel').getByLabel('主体规模');await freshSize.selectOption({label:await freshSize.locator('option').nth(1).innerText()});await p.getByRole('button',{name:'确认并分配主体'}).click();await p.locator('#member-workbench').waitFor({state:'visible'});await p.locator('#member-workbench').click();await p.locator('#retail-contract-panel').waitFor({state:'visible'});assert.match(await p.locator('#retail-contract-terms').innerText(),/固定电能价.*260\.00/);await p.screenshot({path:path.join(out,'retailer-fixed-price-new-room-mobile.png'),fullPage:true});
 reports.push({next_room_configuration:'fixed retail price 260 yuan/MWh selected in organizer UI and confirmed in member UI'});
 assert.deepEqual(errors,[]);fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({status:'passed',reports,retailer_contract_panel:true,errors},null,2));
})().catch(async e=>{fs.writeFileSync(path.join(out,'failure.txt'),e.stack);if(browser)for(const [i,c] of browser.contexts().entries())for(const [j,p] of c.pages().entries())await p.screenshot({path:path.join(out,`failure-${i}-${j}.png`),fullPage:true}).catch(()=>{});console.error(e);process.exitCode=1;}).finally(async()=>{if(browser)await browser.close();service.kill();});
