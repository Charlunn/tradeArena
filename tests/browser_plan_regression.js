// Run with the existing Playwright CLI against a synthetic industrial member
// logged into a started room with an eligible delivery day. No direct API writes.
async (page) => {
  await page.goto(new URL('/enterprise',page.url()).href);
  const mode=page.locator('#world-plan-mode');
  await mode.waitFor({state:'visible',timeout:10000});
  const original=await mode.inputValue();
  const selected=original==='avoid_peak'?'normal':'avoid_peak';
  await mode.focus();
  await mode.press(original==='normal'?'ArrowDown':'ArrowUp');
  if(await mode.inputValue()!==selected)throw new Error('Keyboard production selection did not change');
  await page.locator('#world-own-help').click();
  await page.waitForTimeout(4200);
  if(await mode.inputValue()!==selected)throw new Error('Unsaved production selection was overwritten by polling');
  await page.locator('#world-plan-form button[type=submit]').click();
  await page.waitForFunction(()=>document.querySelector('#world-message').textContent==='状态已更新。',{},{timeout:15000});
  await page.reload();
  await page.waitForFunction(value=>document.querySelector('#world-plan-mode').value===value,selected,{timeout:10000});
  return {draft_preserved_across_poll:true,saved_plan_survives_reload:true};
}
