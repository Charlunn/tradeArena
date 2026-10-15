/* Actual multi-browser visible-book acceptance; synthetic accounts only. */
const {chromium}=require('playwright'),{spawn}=require('node:child_process'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.join(root,'output/live-market-ui');fs.mkdirSync(out,{recursive:true});
const port=18785,origin='http://127.0.0.1:'+port;let browser;const log=fs.openSync(path.join(out,'service.log'),'w');const server=spawn(process.env.PYTHON||'python',['tests/serve_live_fixture.py','--port',String(port)],{cwd:root,stdio:['ignore',log,log]});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{for(let i=0;i<90;i++){try{if((await fetch(origin+'/api/manage/bootstrap')).ok)break;}catch{}if(server.exitCode!==null)throw Error('fixture exited');await sleep(500);}
 browser=await chromium.launch({headless:true,chromiumSandbox:true});const errors=[],timings={};
 async function login(user){const c=await browser.newContext({viewport:{width:1440,height:900}}),p=await c.newPage();p.on('pageerror',e=>errors.push(e.message));await p.goto(origin+'/login');await p.getByRole('textbox',{name:'训练账号'}).fill(user);await p.locator('input[type=password]').first().fill('fixture-password-123');await p.getByRole('button',{name:/^登\s*录$/}).click();await p.waitForURL('**/manage');return {c,p};}
 const admin=await login('organizer'),buyer=await login('buyer'),seller=await login('seller');
 await admin.p.getByRole('button',{name:'开赛',exact:true}).click();await admin.p.waitForFunction(()=>document.querySelector('#message').textContent.includes('比赛已开始'),null,{timeout:90000});
 for(const x of [buyer,seller]){await x.p.getByRole('button',{name:'进入融合交易房间',exact:true}).click();await x.p.getByRole('link',{name:'滚动撮合交易申报',exact:true}).click();await x.p.locator('[data-room-trade="12"]').waitFor();}
 await buyer.p.locator('[data-room-trade="12"]').click();await buyer.p.getByLabel('买入',{exact:true}).check();await buyer.p.locator('#room-quick-qty').fill('0.1');await buyer.p.locator('#room-quick-price').fill('284');
 assert.match(await buyer.p.locator('#room-quick-window').innerText(),/盘前准备/);assert.equal(await buyer.p.getByRole('button',{name:'确 定',exact:true}).isDisabled(),true);
 await buyer.p.screenshot({path:path.join(out,'prepared-draft.png')});
 await buyer.p.getByRole('button',{name:'确 定',exact:true}).waitFor();await buyer.p.waitForFunction(()=>!document.querySelector('#room-quick-form [type=submit]').disabled,null,{timeout:45000});
 assert.equal(await buyer.p.locator('#room-quick-price').inputValue(),'284');assert.equal(await buyer.p.locator('#room-quick-qty').inputValue(),'0.1');
 const start=Date.now();await buyer.p.getByRole('button',{name:'确 定',exact:true}).click();
 await seller.p.waitForFunction(()=>{const r=document.querySelector('[data-row-hour="12"]');return r&&r.textContent.includes('284');},null,{timeout:15000});timings.submit_to_remote_visible_ms=Date.now()-start;assert.ok(timings.submit_to_remote_visible_ms<3000,'remote book must update faster than old polling');
 await seller.p.screenshot({path:path.join(out,'remote-bid-visible.png')});
 // Seller drafts remain untouched while another client's market updates arrive.
 await seller.p.locator('[data-room-trade="12"]').click();await seller.p.getByLabel('卖出',{exact:true}).check();await seller.p.locator('#room-quick-qty').fill('0.1');await seller.p.locator('#room-quick-price').fill('284');
 await buyer.p.locator('#room-my-trades').click();await buyer.p.getByRole('button',{name:'成交信息',exact:true}).click();assert.match(await buyer.p.locator('#my-trades-body').innerText(),/暂无数据/);
 const fillStart=Date.now();await seller.p.getByRole('button',{name:'确 定',exact:true}).click();
 await buyer.p.waitForFunction(()=>{const cells=document.querySelectorAll('#my-trades-body tr td');return cells.length===7&&cells[3].textContent==='0.100'&&cells[4].textContent==='284.000';},null,{timeout:15000});
 timings.sell_submit_response_ms=Date.now()-fillStart;
 await buyer.p.screenshot({path:path.join(out,'after-match.png')});
 await buyer.p.locator('#fusion-room-modal-close').click();
 await buyer.p.locator('[data-room-trade="11"]').click();await buyer.p.getByLabel('买入',{exact:true}).check();await buyer.p.locator('#room-quick-qty').fill('0.1');await buyer.p.locator('#room-quick-price').fill('283');await buyer.p.getByRole('button',{name:'确 定',exact:true}).click();
 await seller.p.waitForFunction(()=>document.querySelector('[data-row-hour="11"]')?.textContent.includes('283'));
 await seller.p.locator('[data-room-trade="10"]').click();await seller.p.getByLabel('卖出',{exact:true}).check();await seller.p.locator('#room-quick-qty').fill('0.1');await seller.p.locator('#room-quick-price').fill('282');
 await buyer.p.locator('[data-room-cancel="11"]').click();await buyer.p.locator('.cancel-order').first().check();const cancelStart=Date.now();await buyer.p.getByRole('button',{name:'撤销选中',exact:true}).click();
 await seller.p.waitForFunction(()=>!document.querySelector('[data-row-hour="11"]')?.textContent.includes('283'));timings.cancel_to_remote_visible_ms=Date.now()-cancelStart;
 assert.equal(await seller.p.locator('#room-quick-price').inputValue(),'282');assert.equal(await seller.p.locator('#room-quick-qty').inputValue(),'0.1');
 await seller.p.screenshot({path:path.join(out,'draft-preserved-after-remote-cancel.png')});
 let posts=0;buyer.p.on('request',req=>{if(req.method()==='POST'&&/\/orders(?:-batch)?$/.test(new URL(req.url()).pathname))posts++;});
 await buyer.c.setOffline(true);await buyer.p.waitForFunction(()=>document.querySelector('#room-status')?.textContent.includes('连接'),null,{timeout:25000});
 await seller.p.getByRole('button',{name:'确 定',exact:true}).click();await seller.p.locator('#room-quick-form').waitFor({state:'hidden'});
 await buyer.c.setOffline(false);const reconnectStart=Date.now();await buyer.p.waitForFunction(()=>document.querySelector('[data-row-hour="10"]')?.textContent.includes('282'),null,{timeout:15000});timings.reconnect_to_current_book_ms=Date.now()-reconnectStart;assert.equal(posts,0);
 await buyer.p.screenshot({path:path.join(out,'reconnected-current-book.png')});
 assert.equal(await admin.p.locator('#clock-mode').inputValue(),'timed');await admin.p.locator('#clock-pace').selectOption('custom');await admin.p.locator('#clock-speed').fill('90');assert.match(await admin.p.locator('#setup-summary').innerText(),/90.00/);
 await admin.p.screenshot({path:path.join(out,'custom-automatic-speed.png')});
 assert.deepEqual(errors,[]);fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({passed:true,timings,scope:'small-room real browsers, pre-opening draft retained, auto opening, committed remote bid/fill/cancel visibility, draft preservation and reconnect without resubmission; not full-scale performance certification'},null,2));
 for(const x of [admin,buyer,seller])await x.c.close();
})().catch(e=>{console.error(e);fs.writeFileSync(path.join(out,'failure.txt'),String(e.stack));process.exitCode=1;}).finally(async()=>{if(browser)await browser.close();server.kill();fs.closeSync(log);});
