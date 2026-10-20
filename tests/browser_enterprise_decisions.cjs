/* Real rendered administrator/member flow with synthetic NPCs.
   This is guided regression, not an unfamiliar-user blind test. */
const {chromium}=require('playwright'),{spawn}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.join(root,'output/enterprise-decisions-ui');
fs.mkdirSync(out,{recursive:true});
const origin='http://127.0.0.1:18887';
const log=fs.openSync(path.join(out,'service.log'),'w');
const service=spawn(process.env.PYTHON||'python',['tests/serve_live_fixture.py','--port','18887','--npc'],{cwd:root,stdio:['ignore',log,log]});
let browser;
(async()=>{
 for(let i=0;i<90;i++){
  try{if((await fetch(origin+'/api/manage/bootstrap')).ok)break;}catch{}
  if(service.exitCode!==null)throw Error('service exited');
  await new Promise(r=>setTimeout(r,500));
 }
 browser=await chromium.launch({headless:true,chromiumSandbox:true});
 const errors=[];
 async function login(user){
  const ctx=await browser.newContext({viewport:{width:1440,height:900}});
  const page=await ctx.newPage();page.on('pageerror',e=>errors.push(e.message));
  await page.goto(origin+'/login');
  await page.getByRole('textbox',{name:'训练账号'}).fill(user);
  await page.locator('input[type=password]').first().fill('fixture-password-123');
  await page.getByRole('button',{name:/^登\s*录$/}).click();
  await page.waitForURL('**/manage');return page;
 }
 const admin=await login('organizer'),member=await login('buyer');
 await admin.getByRole('button',{name:'开赛',exact:true}).click();
 await admin.waitForFunction(()=>document.querySelector('#message').textContent.includes('比赛已开始'),null,{timeout:90000});
 await member.getByRole('button',{name:'进入融合交易房间',exact:true}).click();
 await member.getByRole('link',{name:'滚动撮合交易申报',exact:true}).click();
 await member.locator('[data-room-trade="12"]').waitFor();
 // Preparation opens automatically; UI waits observe published state, not a
 // hidden request to advance or manipulate the market.
 await admin.locator('#clock-end-trading').waitFor({state:'visible',timeout:45000});
 await admin.locator('#clock-pause').click();
 await admin.waitForFunction(()=>!document.querySelector('#clock-end-trading').disabled);
 await admin.locator('#clock-end-trading').click();
 await admin.locator('#manage-day').waitFor({state:'visible',timeout:120000});
 await admin.locator('#decision-panel summary').click();
 await admin.locator('#decision-body').waitFor();
 await admin.getByRole('button',{name:'查看分析',exact:true}).click();
 await admin.waitForFunction(()=>document.querySelector('#decision-body').textContent.includes('企业交易计划评估'),null,{timeout:30000});
 const row=admin.locator('#decision-body tr').filter({hasText:'企业交易计划评估'}).first();
 assert.match(await row.innerText(),/评估不等于成交/);
 assert.doesNotMatch(await row.innerText(),/未入选/);
 await row.getByRole('button',{name:'证据',exact:true}).click();
 await admin.locator('#decision-evidence').waitFor({state:'visible'});
 assert.match(await admin.locator('#decision-evidence').innerText(),/评估不等于成交/);
 await admin.screenshot({path:path.join(out,'teacher-assessment-desktop.png'),fullPage:true});
 await member.reload();await member.locator('[data-room-trade="12"]').waitFor();
 assert.doesNotMatch(await member.locator('body').innerText(),/hypothetical_objective_improvement_yuan|reason_counts/);
 await member.setViewportSize({width:390,height:900});
 await member.waitForFunction(()=>document.body.classList.contains('sidebar-collapsed'));
 assert.ok(await member.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 assert.equal(await member.getByRole('button',{name:'展开菜单',exact:true}).isVisible(),true);
 await member.screenshot({path:path.join(out,'member-mobile-no-private-diagnostics.png'),fullPage:true});
 assert.deepEqual(errors,[]);
 fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({
  passed:true,scope:'NPC-enabled UI: opening, close, teacher decision explanations, member visibility, mobile layout',
  errors},null,2));
})().catch(async e=>{
 fs.writeFileSync(path.join(out,'failure.txt'),e.stack);console.error(e);
 if(browser)for(const [i,c] of browser.contexts().entries())for(const [j,p] of c.pages().entries())
  await p.screenshot({path:path.join(out,`failure-${i}-${j}.png`),fullPage:true}).catch(()=>{});
 process.exitCode=1;
}).finally(async()=>{if(browser)await browser.close();service.kill();fs.closeSync(log);});
