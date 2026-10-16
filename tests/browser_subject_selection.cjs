/* New member category selection, using rendered controls and isolated accounts. */
const {chromium}=require('playwright'),{spawn}=require('node:child_process'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.join(root,'output/subject-selection');fs.mkdirSync(out,{recursive:true});
const port=18789,origin='http://127.0.0.1:'+port;let browser;
const log=fs.openSync(path.join(out,'service.log'),'w');
const service=spawn(process.env.PYTHON||'python',['tests/serve_live_fixture.py','--port',String(port),'--full','--selection'],{cwd:root,stdio:['ignore',log,log]});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 for(let i=0;i<120;i++){try{if((await fetch(origin+'/api/manage/bootstrap')).ok)break;}catch{}if(service.exitCode!==null)throw Error('fixture exited');await sleep(500);}
 browser=await chromium.launch({headless:true,chromiumSandbox:true});const errors=[],pages=[];
 for(const [index,username] of ['chooser1','chooser2'].entries()){
  const context=await browser.newContext({viewport:{width:index?390:1440,height:900}}),p=await context.newPage();p.on('pageerror',e=>errors.push(e.message));
  await p.goto(origin+'/login');await p.getByRole('textbox',{name:'训练账号'}).fill(username);await p.locator('input[type=password]').first().fill('fixture-password-123');await p.getByRole('button',{name:/^登\s*录$/}).click();await p.waitForURL('**/manage');
  await p.getByLabel('我的任务身份').selectOption('generator');await p.getByLabel('发电类型／用电行业').selectOption('solar');await p.locator('#self-panel').getByLabel('主体规模').selectOption('小型');
  assert.match(await p.locator('#self-selection').innerText(),/空闲主体共 \d+ 个/);
  assert.ok(await p.locator('#self-archetype option').count()<10,'categories must not list hundreds of equivalent identities');
  await p.screenshot({path:path.join(out,index?'mobile-choice.png':'desktop-choice.png'),fullPage:true});pages.push(p);
 }
 await Promise.all(pages.map(p=>p.getByRole('button',{name:'确认并分配主体'}).click()));
 for(const p of pages)await p.waitForFunction(()=>document.querySelector('#member-seat').textContent.includes('光伏'));
 const names=await Promise.all(pages.map(p=>p.locator('#member-seat').innerText()));assert.notEqual(names[0],names[1]);
 for(const p of pages){const name=await p.locator('#member-seat').innerText();await p.reload();await p.waitForFunction(v=>document.querySelector('#member-seat').textContent===v,name);assert.equal(await p.locator('#self-panel').isVisible(),false);}
 const ac=await browser.newContext({viewport:{width:1440,height:900}}),admin=await ac.newPage();admin.on('pageerror',e=>errors.push(e.message));
 await admin.goto(origin+'/login');await admin.getByRole('textbox',{name:'训练账号'}).fill('organizer');await admin.locator('input[type=password]').first().fill('fixture-password-123');await admin.getByRole('button',{name:/^登\s*录$/}).click();await admin.waitForURL('**/manage');
 const row=admin.locator('tr[data-user="chooser3"]');await row.locator('.assign-kind').selectOption('industrial');
 await row.locator('.assign-category').selectOption('cement');await row.locator('.assign-size').selectOption({label:await row.locator('.assign-size option').nth(1).innerText()});
 await row.getByRole('button',{name:'按条件分配'}).click();await admin.waitForFunction(()=>document.querySelector('tr[data-user="chooser3"]').textContent.includes('水泥'));
 await admin.screenshot({path:path.join(out,'organizer-assigned.png'),fullPage:true});
 await admin.locator('tr[data-user="chooser4"] .bulk-member').check();await admin.locator('tr[data-user="chooser5"] .bulk-member').check();
 await admin.locator('#bulk-assign summary').click();await admin.locator('#bulk-kind').selectOption('generator');await admin.locator('#bulk-category').selectOption('wind');await admin.locator('#bulk-size').selectOption('小型');
 await admin.getByRole('button',{name:'预览分配',exact:true}).click();await admin.getByRole('button',{name:'确认批量分配',exact:true}).click();
 await admin.waitForFunction(()=>['chooser4','chooser5'].every(u=>document.querySelector(`tr[data-user="${u}"]`).textContent.includes('风电')));
 await admin.screenshot({path:path.join(out,'bulk-assigned.png'),fullPage:true});
 assert.deepEqual(errors,[]);fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({passed:true,scope:'two real member browsers; category/size choice, simultaneous allocation, reload persistence, desktop and390px',names,errors},null,2));
})().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{await browser?.close();service.kill();});
