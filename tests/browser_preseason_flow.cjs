/* Real Python HTTP + browser flow in a disposable, pre-assigned small room. */
const {chromium}=require('playwright');const {spawn}=require('node:child_process');const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.join(root,'output/preseason-ui');fs.mkdirSync(out,{recursive:true});
const port=18784,origin='http://127.0.0.1:'+port,rid='fixture00001';let browser;const log=fs.openSync(path.join(out,'service.log'),'w');const server=spawn(process.env.PYTHON||'python',['tests/serve_preseason_fixture.py','--port',String(port)],{cwd:root,stdio:['ignore',log,log]});
const pause=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{for(let i=0;i<60;i++){try{if((await fetch(origin+'/api/manage/bootstrap')).ok)break;}catch{}if(server.exitCode!==null)throw Error('fixture server exited');await pause(500);}
 browser=await chromium.launch({headless:true,chromiumSandbox:true});const errors=[];
 async function login(user,width=1440){const c=await browser.newContext({viewport:{width,height:900}});const p=await c.newPage();p.on('pageerror',e=>errors.push(e.message));await p.goto(origin+'/login');await p.getByRole('textbox',{name:'训练账号'}).fill(user);await p.locator('input[type="password"]').first().fill('fixture-password-123');await p.getByRole('button',{name:/^登\s*录$/}).click();await p.waitForURL('**/manage');await p.locator('#preseason-entry').waitFor();await p.getByRole('link',{name:'进入集中竞价公告与申报'}).click();await p.locator('#open-notice').waitFor();return {c,p};}
 const admin=await login('organizer');await admin.p.screenshot({path:path.join(out,'announcement.png'),fullPage:true});await admin.p.getByRole('button',{name:'查看详情'}).click();await admin.p.screenshot({path:path.join(out,'announcement-detail.png'),fullPage:true});await admin.p.getByRole('button',{name:'交易公告',exact:true}).click();await admin.p.getByRole('button',{name:'开始集中竞价申报'}).click();await admin.p.waitForFunction(()=>document.querySelector('#auction-message').textContent.includes('申报已开放'));
 const buyer=await login('buyer'),seller=await login('seller',390);
 async function bid(p,price,download){await p.getByRole('button',{name:'集中竞价申报',exact:true}).click();await p.getByRole('button',{name:'申报初始化'}).click();const row=p.locator('tr[data-product="2026-10:12"]');await row.locator('[data-field="quantity_mwh"]').fill('3');await row.locator('[data-field="price_yuan_per_mwh"]').fill(String(price));
 if(download){const d=p.waitForEvent('download');await p.getByRole('button',{name:'导出模板'}).click();const file=await d;const saved=path.join(out,'synthetic-template.xlsx');await file.saveAs(saved);await p.locator('#import-file').setInputFiles(saved);await p.waitForFunction(()=>document.querySelector('#auction-message').textContent.includes('已导入编辑区'));}
 if(download){await p.evaluate(()=>window.scrollTo(0,0));await p.screenshot({path:path.join(out,'declaration.png'),fullPage:true});}await p.getByRole('button',{name:'申 报',exact:true}).click();const fits=await p.locator('#confirm-bids').evaluate(el=>el.scrollWidth<=el.clientWidth+1);assert.equal(fits,true,'confirmation values must fit the dialog');await p.screenshot({path:path.join(out,download?'declaration-confirmation.png':'declaration-confirmation-390.png')});await p.getByRole('button',{name:'确 定',exact:true}).click();await p.waitForFunction(()=>document.querySelector('#auction-message').textContent.includes('申报已确认'));}

 await bid(buyer.p,200,true);await bid(seller.p,100,false);
 const rowFor=p=>p.locator('tr[data-product="2026-10:12"]');
 async function submitVisible(p){await p.getByRole('button',{name:'申 报',exact:true}).click();await p.getByRole('button',{name:'确 定',exact:true}).click();}
 // Lost request: preserve exact intent across reload, retry the same ID.
 let abortedIntent,seenRetry;
 await buyer.p.route('**/api/manage/preseason-submit',async route=>{const body=route.request().postDataJSON();if(!abortedIntent){abortedIntent=body;return route.abort('failed');}seenRetry=body;return route.continue();});
 await rowFor(buyer.p).locator('[data-field="quantity_mwh"]').fill('2');await submitVisible(buyer.p);
 await buyer.p.getByRole('button',{name:'重试原申报',exact:true}).waitFor();await buyer.p.evaluate(()=>window.scrollTo(0,0));await buyer.p.screenshot({path:path.join(out,'uncertain-submission.png')});
 await buyer.p.reload();await buyer.p.locator('#open-notice').waitFor();await buyer.p.getByRole('button',{name:'集中竞价申报',exact:true}).click();
 await buyer.p.getByRole('button',{name:'重试原申报',exact:true}).click();await buyer.p.waitForFunction(()=>document.querySelector('#auction-message').textContent.includes('申报已确认'));
 assert.deepEqual(seenRetry,abortedIntent);await buyer.p.unroute('**/api/manage/preseason-submit');
 // Lost response after successful commit must reconcile via receipt, not duplicate.
 let delivered=0;
 await buyer.p.route('**/api/manage/preseason-submit',async route=>{delivered++;await route.fetch();await route.abort('failed');});
 await rowFor(buyer.p).locator('[data-field="quantity_mwh"]').fill('3');await submitVisible(buyer.p);await buyer.p.getByRole('button',{name:'重试原申报',exact:true}).waitFor();
 await buyer.p.getByRole('button',{name:'核查提交状态'}).click();await buyer.p.waitForFunction(()=>document.querySelector('#retry-bids').hidden);assert.equal(delivered,1);await buyer.p.unroute('**/api/manage/preseason-submit');
 // Another tab supersedes a dirty draft: reject stale revision, explicitly reload.
 const other=await login('buyer');await other.p.getByRole('button',{name:'集中竞价申报',exact:true}).click();
 await rowFor(buyer.p).locator('[data-field="quantity_mwh"]').fill('1');
 await rowFor(other.p).locator('[data-field="quantity_mwh"]').fill('2');await submitVisible(other.p);await other.p.waitForFunction(()=>document.querySelector('#auction-message').textContent.includes('申报已确认'));
 await submitVisible(buyer.p);await buyer.p.waitForFunction(()=>document.querySelector('#auction-message').textContent.includes('申报已更新'));
 buyer.p.once('dialog',d=>d.accept());await buyer.p.getByRole('button',{name:'载入已提交版本'}).click();await buyer.p.waitForFunction(()=>document.querySelector('#auction-message').textContent.includes('已载入服务器'));
 assert.equal(await rowFor(buyer.p).locator('[data-field="quantity_mwh"]').inputValue(),'2');
 await rowFor(buyer.p).locator('[data-field="quantity_mwh"]').fill('3');await submitVisible(buyer.p);await buyer.p.waitForFunction(()=>document.querySelector('#auction-message').textContent.includes('申报已确认'));await other.c.close();
 // Keep an unsubmitted dirty edit while organizer closes; phase must still refresh.
 await rowFor(buyer.p).locator('[data-field="quantity_mwh"]').fill('1');

 // The member API must not reveal the other side's bids, even through organizer flag spoofing.
 const privateState=await seller.p.evaluate(async()=>{const r=await fetch('/api/manage/preseason?room_id=fixture00001&organizer=true',{headers:{Authorization:'Bearer '+sessionStorage.getItem('arena-management-token')}});return r.json();});assert.equal(privateState.organizer,false);assert.equal(privateState.own_bids['2026-10:12'].price_ticks,100000);assert.equal('bids'in privateState,false);
 admin.p.once('dialog',d=>d.accept());await admin.p.getByRole('button',{name:'截止并出清'}).click();await admin.p.waitForFunction(()=>document.querySelector('#auction-message').textContent.includes('已完成出清'));
 await buyer.p.waitForFunction(()=>document.querySelector('#submit-bids').disabled);assert.equal(await rowFor(buyer.p).locator('[data-field="quantity_mwh"]').inputValue(),'1');await buyer.p.getByRole('button',{name:'核查提交状态'}).click();await buyer.p.getByRole('button',{name:'交易结果查询'}).click();await buyer.p.waitForFunction(()=>document.querySelector('#results-body').textContent.includes('150'));assert.match(await buyer.p.locator('#results-body').innerText(),/150/);
 await buyer.p.evaluate(()=>window.scrollTo(0,0));await buyer.p.screenshot({path:path.join(out,'buyer-results-1440.png'),fullPage:true});await seller.p.getByRole('button',{name:'核查提交状态'}).click();await seller.p.getByRole('button',{name:'交易结果查询'}).click();await seller.p.evaluate(()=>window.scrollTo(0,0));await seller.p.screenshot({path:path.join(out,'seller-results-390.png'),fullPage:true});
 await admin.p.getByRole('link',{name:'返回管理开赛'}).click();await admin.p.getByRole('button',{name:'开赛',exact:true}).click();await admin.p.waitForFunction(()=>document.querySelector('#message').textContent.includes('比赛已开始'),null,{timeout:90000});
 await admin.p.screenshot({path:path.join(out,'fusion-started.png'),fullPage:true});assert.deepEqual(errors,[]);fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({passed:true,scope:'real small-room UI open, XLSX export/import, sealed bid, seller narrow-screen, clear, start; with lost-request/response, reload, stale-tab and close-during-edit regressions; not1350-scale blind acceptance',errors},null,2));
 for(const x of [admin,buyer,seller])await x.c.close();
})().catch(e=>{console.error(e);fs.writeFileSync(path.join(out,'failure.txt'),String(e.stack));process.exitCode=1;}).finally(async()=>{if(browser)await browser.close();server.kill();fs.closeSync(log);});
