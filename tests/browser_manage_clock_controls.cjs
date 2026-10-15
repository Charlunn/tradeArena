/* Controlled UI regression, not full physical-market acceptance. */
const {chromium}=require('playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=process.argv[2]||'output/manage-clock-controls';fs.mkdirSync(out,{recursive:true});
(async()=>{const browser=await chromium.launch({headless:true,chromiumSandbox:true});const evidence=[];try{
for(const width of [1440,390])for(const mode of ['enterprise','baseline','failed']){
 const c=await browser.newContext({viewport:{width,height:900}});await c.addInitScript(()=>sessionStorage.setItem('arena-management-token','fixture-token'));
 const page=await c.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));let reads=0,actions=[];
 const room={id:'testroom0001',npc_mode:mode,npc_enabled:true,started:true,finished:false,start_day:'2026-10-01',trading_day:'2026-10-01',training_end_day:'2026-10-03',month_end:'2026-10-03',earliest_delivery:'2026-10-03',current_point:40,participants:1,subjects:3,clock:{mode:'manual',phase:'trading',running:false,trade_step:0},clock_cursor:{trading_day:'2026-10-01',is_trading_day:true,current_point:40,started:true,finished:false}};
 const overview={account:{role:'admin',username:'fixture',name:'仿真组织者'},room,members:[],seats:[],room_session:{id:room.id,token:'fixture-host-token',host:true}};
 await c.route('**/*',async route=>{const req=route.request(),u=new URL(req.url());if(u.origin!=='http://127.0.0.1:18783')return route.abort();
 if(u.pathname==='/api/meta')return route.fulfill({json:{default_start_day:'2026-10-01'}});
 if(u.pathname==='/api/manage/overview'){reads++;return mode==='failed'?route.fulfill({status:503,json:{code:'room_restore_failed',error:'恢复失败'}}):route.fulfill({json:overview});}
 if(req.method()==='POST'){actions.push(u.pathname);if(u.pathname.endsWith('/clock-step')){room.current_point++;room.clock_cursor.current_point++;room.clock.trade_step++;}return route.fulfill({json:{clock:room.clock,clock_cursor:room.clock_cursor}});}
 const name=u.pathname==='/manage'?'manage.html':u.pathname.replace(/^\/static\//,'');const file=path.join(root,'static',name);if(fs.existsSync(file)&&fs.statSync(file).isFile())return route.fulfill({path:file});return route.abort();});
 await page.goto('http://127.0.0.1:18783/manage');
 if(mode==='failed'){await page.getByRole('heading',{name:'房间恢复失败'}).waitFor();await page.waitForTimeout(6500);assert.equal(reads,1);await page.getByRole('button',{name:'重新检查状态'}).click();await page.waitForTimeout(200);assert.equal(reads,2);}
 else{await page.locator('#manage-clock-status').waitFor();if(mode==='enterprise'){assert.equal(await page.getByRole('button',{name:'运行一轮 AI'}).count(),0);await page.getByText('企业 NPC 随共享比赛时钟自动决策：手动模式请点“推进一步”，定时模式请恢复时钟。').waitFor();await page.getByRole('button',{name:'推进一步',exact:true}).click();await page.waitForFunction(()=>document.querySelector('#message').textContent.includes('时钟状态已更新'));assert.deepEqual(actions,['/api/rooms/testroom0001/clock-step']);}else{assert.equal(await page.getByRole('button',{name:'运行一轮 AI'}).isVisible(),true);}}
 assert.deepEqual(errors,[]);await page.screenshot({path:path.join(out,`${mode}-${width}.png`),fullPage:true});evidence.push({mode,width,reads,actions,errors});await c.close();
}}finally{await browser.close();fs.writeFileSync(path.join(out,'results.json'),JSON.stringify(evidence,null,2));}})().catch(e=>{console.error(e);process.exit(1)});
