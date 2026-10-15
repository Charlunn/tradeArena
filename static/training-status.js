(()=>{'use strict';
const phases={waiting:'待开赛',preparation:'待开赛',trading:'交易',delivery:'交割',review:'已结束'};
function describe(r){
 if(!r)return {time:'尚无比赛',detail:'等待创建房间'};
 const c=r.clock||{},start=r.start_day,end=r.training_end_day||r.end_day||r.month_end;
 const total=r.total_steps||r.total_physical_steps||(start&&end?(Date.parse(end+'T00:00:00Z')-Date.parse(start+'T00:00:00Z'))/86400000+1:1)*96;
 const step=r.physical_step??r.committed_physical_steps??r.committed_step??0;
 const physical=start?new Date(Date.parse(start+'T00:00:00Z')+step*900000).toISOString().slice(0,16).replace('T',' '):'—';
 const time=c.phase==='trading'&&r.trading_day?r.trading_day+' '+c.simulated_trading_time:physical;
 const finished=r.finished||r.completed;
 return {time,detail:`${finished?'已结束':phases[c.phase]||'待开赛'} · ${Math.min(100,step/Math.max(1,total)*100).toFixed(1)}%${!finished&&c.phase!=='waiting'?' · '+(c.mode==='manual'?'手动':c.running?'运行中':'暂停'):''}`,step,total};
}
function render(r){
 let el=document.getElementById('source-header-date')||document.getElementById('training-header-status');
 if(!el){const parent=document.querySelector('.header-right')||document.querySelector('header .tools');if(!parent)return;el=document.createElement('span');el.id='training-header-status';parent.prepend(el);}
 const info=describe(r);el.classList.add('training-header-status');el.replaceChildren();const a=document.createElement('span'),b=document.createElement('small');a.textContent=info.time;b.textContent=info.detail;el.append(a,b);el.title=`仿真北京时间 · 已实现 ${info.step||0}/${info.total||0} 个15分钟区间`;el.setAttribute('aria-label',el.title+' '+info.time+' '+info.detail);
}
window.TrainingStatus={describe,render};
})();
