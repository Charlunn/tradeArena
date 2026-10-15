/* Shared presentation of the existing room calendar and server clock options. */
(() => {
  'use strict';
  const form = document.querySelector('[data-training-setup]');
  if (!form) return;
  const world = form.dataset.trainingSetup === 'world', prefix = world ? 'world-' : '';
  const $ = id => document.getElementById(prefix + id);
  const dateInput = document.getElementById(world ? 'world-date' : 'start-day');
  const range = document.getElementById(world ? 'world-horizon-days' : 'room-range');
  const endInput = document.getElementById(world ? 'world-end-day' : 'room-end-day');
  const summary = $('setup-summary');
  const paceField=$('clock-pace-field');
  const speedField=document.createElement('label');speedField.id=prefix+'clock-speed-field';speedField.innerHTML='现实1秒推进盘中（虚拟秒）<input id="'+prefix+'clock-speed" type="number" min="0.25" max="300" step="any" value="60" required>';
  const prepField=document.createElement('label');prepField.innerHTML='每日开盘前准备（现实秒）<input id="'+prefix+'clock-preparation-seconds" type="number" min="5" max="3600" value="60" required>';
  paceField.after(speedField,prepField);
  $('clock-mode').value='timed';
  const presets = {practice: [300, 5], class: [900, 5], demo: [60, 2]};
  const iso = day => day.toISOString().slice(0, 10);
  function update() {
    const timed = $('clock-mode').value === 'timed', custom = $('clock-pace').value === 'custom';
    $('clock-pace-field').hidden = !timed;
    speedField.hidden=!timed||!custom;$('clock-speed').disabled=!timed;
    for (const part of ['trading', 'delivery']) {
      $('clock-' + part + '-field').hidden = part==='trading'||!timed||!custom;
      $('clock-' + part + '-seconds').disabled = !timed;
    }
    const chosen = new Date(dateInput.value + 'T00:00:00Z');
    if (!Number.isFinite(chosen.getTime())) { summary.textContent = '选择日期后显示本场训练范围与节奏。'; return; }
    const start = new Date(chosen), first = new Date(chosen);
    if (world) start.setUTCDate(start.getUTCDate() - 2); else first.setUTCDate(first.getUTCDate() + 2);
    const single = ['1', 'single'].includes(range.value);
    const end = range.value === 'custom' ? new Date(endInput.value + 'T00:00:00Z') : single ? first : new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0));
    // Management's full-month range ends in the start month, as enforced by the server.
    if (!world && range.value === 'full_month') end.setTime(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 0));
    const days = Math.floor((end - start) / 86400000) + 1;
    let text = `起始交易日 ${iso(start)}；首个 D+2 交割日 ${iso(first)}。仿真范围 ${iso(start)} 至 ${Number.isFinite(end.getTime()) ? iso(end) : '待选择'}，共 ${days > 0 ? days : '—'} 个仿真日（包含前两日）；训练截止交割日 ${Number.isFinite(end.getTime()) ? iso(end) : '待选择'}。`;
    if (single && [0, 6].includes(start.getUTCDay())) text += ' 起始交易日为周末，请调整日期以提供申报窗口。';
    else if (end < first) text += ' 截止日早于首个 D+2 交割日，请调整日期或选择自定义范围。';
    if (start.getUTCMonth() !== first.getUTCMonth()) text += ' D+2 已跨月；实际申报还受当前交易月窗口限制，请核对日期或调整起始日。';
    const prep=Number($('clock-preparation-seconds').value), duration=Number($('clock-trading-seconds').value), speed=18000/duration;
    text += timed ? ` 现实1秒＝盘中${speed.toFixed(2)}秒；每日盘前准备${prep}秒、交易${(duration/60).toFixed(1)}分钟，交割步${$('clock-delivery-seconds').value}秒。一个仿真日目标约${((prep+duration+36*Number($('clock-delivery-seconds').value))/60).toFixed(1)}分钟；阶段自动衔接，计算耗时另计，不追赶跳步。` : ' 手动模式由组织者推进，无倒计时，适合首次熟悉操作。';
    if (timed && $('clock-pace').value === 'demo') text += ' 快速演示留给阅读与交易的时间较短。';
    summary.textContent = text;
  }
  $('clock-pace').addEventListener('change', () => {
    const values = presets[$('clock-pace').value];
    if (values) [$('clock-trading-seconds').value, $('clock-delivery-seconds').value] = values;
    $('clock-speed').value=String(18000/Number($('clock-trading-seconds').value));
    update();
  });
  $('clock-speed').addEventListener('input',()=>{const speed=Number($('clock-speed').value);if(speed>0)$('clock-trading-seconds').value=String(18000/speed);});
  form.addEventListener('input', update);
  // Run after page-specific field toggles so both entry points keep the same presentation.
  form.addEventListener('change', update);
  window.TrainingSetup = {update};
  update();
})();
