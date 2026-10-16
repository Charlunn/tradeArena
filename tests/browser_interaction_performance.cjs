/* Real visible UI under full-roster automatic NPC opening, isolated synthetic data. */
const {chromium}=require('playwright'),{spawn}=require('node:child_process'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.join(root,'output/interaction-performance');fs.mkdirSync(out,{recursive:true});
const origin='http://127.0.0.1:18787',log=fs.openSync(path.join(out,'service.log'),'w');
const service=spawn(process.env.PYTHON||'python',['tests/serve_live_fixture.py','--port','18787','--full','--npc','--days','5'],{cwd:root,stdio:['ignore',log,log]});let browser;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 for(let i=0;i<240;i++){try{if((await fetch(origin+'/api/manage/bootstrap')).ok)break;}catch{}if(service.exitCode!==null)throw Error('fixture exited');await sleep(500);}
 browser=await chromium.launch({headless:true,chromiumSandbox:true});const errors=[],snapshots=[],requests=[],contexts=[],interactions=[],network=[];
 async function measure(name,p,fn){const start=Date.now();await fn();await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));interactions.push({name,ms:Date.now()-start});}
 async function login(user){const c=await browser.newContext({viewport:{width:1440,height:900}});contexts.push(c);const p=await c.newPage();p.setDefaultTimeout(90000);p.on('pageerror',e=>errors.push(e.message));
 p.on('requestfinished',req=>{const u=new URL(req.url());if(u.pathname.startsWith('/api/')&&!u.pathname.endsWith('/events')){const t=req.timing();network.push({user,path:u.pathname,method:req.method(),ttfb_ms:t.responseStart>=0?t.responseStart-t.requestStart:null,total_ms:t.responseEnd});}});
 p.on('response',r=>{if(new URL(r.url()).pathname==='/api/rooms/fixture00001')r.json().then(x=>snapshots.push({user,at:Date.now(),point:x.current_point,phase:x.clock?.phase,tradeCount:x.query_data?.trades?.length,bookRows:x.market?.length})).catch(()=>{});});
 await p.goto(origin+'/login');await p.getByRole('textbox',{name:'训练账号'}).fill(user);await p.locator('input[type=password]').first().fill('fixture-password-123');await measure('login-'+user,p,async()=>{await p.getByRole('button',{name:/^登\s*录$/}).click();await p.waitForURL('**/manage');if(user==='organizer')await p.getByRole('button',{name:'开赛',exact:true}).waitFor();else await p.locator('#member-enter').waitFor({state:'visible'});});return p;}
 const admin=await login('organizer'),buyer=await login('buyer'),seller=await login('seller');
 await admin.getByRole('button',{name:'开赛',exact:true}).click();await admin.waitForFunction(()=>document.querySelector('#message').textContent.includes('比赛已开始'),null,{timeout:120000});
 for(const [i,p] of [buyer,seller].entries()){await measure('enter-room-'+i,p,async()=>{await p.getByRole('button',{name:'进入融合交易房间',exact:true}).click();await p.getByRole('link',{name:'滚动撮合交易申报',exact:true}).click();await p.locator('[data-room-trade="12"]').waitFor();});}
 await measure('expand-details',buyer,async()=>{await buyer.locator('#room-details-toggle').click();await buyer.locator('#room-detail-box').waitFor({state:'visible'});});
 await measure('doubleclick-period',buyer,async()=>{await buyer.locator('[data-row-hour="12"] td').nth(1).dblclick();await buyer.waitForFunction(()=>document.querySelector('#room-detail-box .depth-heading')?.textContent.includes('12:00'));});
 await buyer.locator('#room-details-toggle').click();
 await buyer.locator('[data-room-trade="12"]').click();await buyer.getByLabel('买入',{exact:true}).check();await buyer.locator('#room-quick-qty').fill('1');await buyer.locator('#room-quick-price').fill('284');
 await buyer.waitForFunction(()=>!document.querySelector('#room-quick-form [type=submit]').disabled,null,{timeout:90000});
 const started=Date.now();const response=buyer.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname.endsWith('/orders'));await buyer.getByRole('button',{name:'确 定',exact:true}).click();const r=await response;const body=await r.json();requests.push({status:r.status(),ms:Date.now()-started,receipt:body.request_receipt});assert.ok(r.ok(),JSON.stringify(body));
 await buyer.screenshot({path:path.join(out,'full-opening-order.png')});
 const observe=Date.now();await sleep(65000);
 await measure('switch-delivery-date',buyer,async()=>{await buyer.locator('[data-delivery-day="2026-10-04"]').click();await buyer.waitForFunction(()=>document.querySelector('#fusion-room-day')?.value==='2026-10-04'&&!document.querySelector('[data-room-trade="12"]').disabled);});
 await measure('open-own-trades',buyer,async()=>{await buyer.locator('#room-my-trades').click();await buyer.locator('#my-trades-body').waitFor();});await buyer.locator('#fusion-room-modal-close').click();
 await measure('pause-clock',admin,async()=>{await admin.locator('#clock-pause').click();await admin.locator('#clock-resume').waitFor({state:'visible'});});
 await buyer.locator('[data-room-trade="0"]').click();await buyer.getByLabel('买入',{exact:true}).check();await buyer.locator('#room-quick-qty').fill('1');await buyer.locator('#room-quick-price').fill('80');
 await measure('submit-standing-order',buyer,async()=>{await buyer.getByRole('button',{name:'确 定',exact:true}).click();await buyer.locator('#room-quick-form').waitFor({state:'hidden'});});
 await buyer.locator('[data-room-cancel="0"]').click();await buyer.locator('.cancel-order').first().check();
 await measure('cancel-standing-order',buyer,async()=>{await buyer.getByRole('button',{name:'撤销选中',exact:true}).click();await buyer.locator('#room-cancel-confirm').waitFor({state:'hidden'});});
 await measure('resume-clock',admin,async()=>{await admin.locator('#clock-resume').click();await admin.locator('#clock-pause').waitFor({state:'visible'});});
 await seller.screenshot({path:path.join(out,'full-npc-visible-book.png')});
 const seen=snapshots.filter(x=>x.user==='seller'&&x.at>=observe);assert.ok(seen.length>=2,'NPC changes must reach second browser without refresh');
 assert.deepEqual(errors,[]);assert.ok(!/异常|失败/.test(await buyer.locator('#room-clock-status').innerText()),'clock must not freeze with an error');
 fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({passed:true,scope:'1350 entities, automatic enterprise NPC arrivals, visible browser order at opening and 65 seconds of unrefreshed second-client observation; not a many-human concurrency benchmark',requests,snapshots,errors,interactions,network},null,2));
 for(const c of contexts)await c.close();
})().catch(e=>{console.error(e);fs.writeFileSync(path.join(out,'failure.txt'),String(e.stack));process.exitCode=1;}).finally(async()=>{if(browser)await browser.close();service.kill();fs.closeSync(log);});
