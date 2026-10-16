/* Real visible UI under full-roster automatic NPC opening, isolated synthetic data. */
const {chromium}=require('playwright'),{spawn}=require('node:child_process'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.join(root,'output/live-scale-ui');fs.mkdirSync(out,{recursive:true});
const origin='http://127.0.0.1:18787',log=fs.openSync(path.join(out,'service.log'),'w');
const service=spawn(process.env.PYTHON||'python',['tests/serve_live_fixture.py','--port','18787','--full','--npc'],{cwd:root,stdio:['ignore',log,log]});let browser;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 for(let i=0;i<240;i++){try{if((await fetch(origin+'/api/manage/bootstrap')).ok)break;}catch{}if(service.exitCode!==null)throw Error('fixture exited');await sleep(500);}
 browser=await chromium.launch({headless:true,chromiumSandbox:true});const errors=[],snapshots=[],requests=[],contexts=[];
 async function login(user){const c=await browser.newContext({viewport:{width:1440,height:900}});contexts.push(c);const p=await c.newPage();p.setDefaultTimeout(90000);p.on('pageerror',e=>errors.push(e.message));
 p.on('response',r=>{if(new URL(r.url()).pathname==='/api/rooms/fixture00001')r.json().then(x=>snapshots.push({user,at:Date.now(),point:x.current_point,phase:x.clock?.phase,tradeCount:x.query_data?.trades?.length,bookRows:x.market?.length})).catch(()=>{});});
 await p.goto(origin+'/login');await p.getByRole('textbox',{name:'训练账号'}).fill(user);await p.locator('input[type=password]').first().fill('fixture-password-123');await p.getByRole('button',{name:/^登\s*录$/}).click();await p.waitForURL('**/manage');return p;}
 const admin=await login('organizer'),buyer=await login('buyer'),seller=await login('seller');
 await admin.getByRole('button',{name:'开赛',exact:true}).click();await admin.waitForFunction(()=>document.querySelector('#message').textContent.includes('比赛已开始'),null,{timeout:120000});
 for(const p of [buyer,seller]){await p.getByRole('button',{name:'进入融合交易房间',exact:true}).click();await p.getByRole('link',{name:'滚动撮合交易申报',exact:true}).click();await p.locator('[data-room-trade="12"]').waitFor();}
 await buyer.locator('[data-room-trade="12"]').click();await buyer.getByLabel('买入',{exact:true}).check();await buyer.locator('#room-quick-qty').fill('1');await buyer.locator('#room-quick-price').fill('284');
 await buyer.waitForFunction(()=>!document.querySelector('#room-quick-form [type=submit]').disabled,null,{timeout:90000});
 const started=Date.now();const response=buyer.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname.endsWith('/orders'));await buyer.getByRole('button',{name:'确 定',exact:true}).click();const r=await response;const body=await r.json();requests.push({status:r.status(),ms:Date.now()-started,receipt:body.request_receipt});assert.ok(r.ok(),JSON.stringify(body));
 await buyer.screenshot({path:path.join(out,'full-opening-order.png')});
 const observe=Date.now();await sleep(65000);
 await seller.screenshot({path:path.join(out,'full-npc-visible-book.png')});
 const seen=snapshots.filter(x=>x.user==='seller'&&x.at>=observe);assert.ok(seen.length>=2,'NPC changes must reach second browser without refresh');
 assert.deepEqual(errors,[]);assert.ok(!/异常|失败/.test(await buyer.locator('#room-clock-status').innerText()),'clock must not freeze with an error');
 fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({passed:true,scope:'1350 entities, automatic enterprise NPC arrivals, visible browser order at opening and 65 seconds of unrefreshed second-client observation; not a many-human concurrency benchmark',requests,snapshots,errors},null,2));
 for(const c of contexts)await c.close();
})().catch(e=>{console.error(e);fs.writeFileSync(path.join(out,'failure.txt'),String(e.stack));process.exitCode=1;}).finally(async()=>{if(browser)await browser.close();service.kill();fs.closeSync(log);});
