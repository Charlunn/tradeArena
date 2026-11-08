(() => {
  const $ = id => document.getElementById(id);
  const safe = value => String(value ?? '').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const token = sessionStorage.getItem('arena-management-token');
  const isLeaving=()=>window.TrainingOperation.isLeaving();
  if (!token) { location.replace('/login'); return; }
  let overview;
  let liveRoom=null,stopLive=null;
  let restoreTimer;
  let loadTask=null;
  let adminStructure=null;
  let adminDraftRoom=null;
  let syncTerminal=false;
  let restoreFailed=false;
  let createPreview = [];
  let assignPreview = [];
  let decisionReport;
  let selectedDecisionId;
  let evidenceDecisionId;
  let decisionReadSerial=0;
  const message = (text, error=false, leavingFeedback=false) => { if(isLeaving()&&!leavingFeedback)return; $('message').textContent = text; $('message').classList.toggle('error',error); };
  let trainingBusy=false;
  const clockButtons=['start-room','manage-ai','manage-tick','manage-day','manage-auction-clear','clock-pause','clock-resume','clock-step','clock-end-trading'];
  const trainingOperation=window.TrainingOperation.mount($('training-operation'),()=>window.TrainingOperation.context(overview?.account,overview?.room,new URLSearchParams(location.search).get('world')||new URLSearchParams(location.search).get('room')),{
    busy:()=>trainingBusy,check:()=>load(true),confirmed:()=>{message('最新房间进度已同步。');if(overview?.room)renderClock(overview.room);},
    retry:pending=>runTrainingAction(()=>roomAction(pending.action,pending.body,true),'正在核查后重试本次原状态…','推进状态已核实',true)
  });
  const secondsText=value=>{const n=Math.max(0,Math.ceil(Number(value)||0));return `${Math.floor(n/60)}分${String(n%60).padStart(2,'0')}秒`;};
  const phaseText=value=>({trading:'交易阶段',delivery:'交割阶段',review:'日结算',preparation:'开盘准备'})[value]||value||'待开赛';
  const friendlyError=value=>({'NPC attendance follows the shared training clock; advance that clock instead':'企业 NPC 由共享比赛时钟调度，请使用“推进一步”或恢复时钟。','training end must be within 366 days of the start':'最后交割日须在训练起始日后366天以内。','pause the clock before manual advance':'请先暂停时钟，再手动推进。','clock is not in an active phase':'当前阶段不能控制时钟。','clock is not in trading preparation':'当前已不在交易准备阶段。','clock already started':'时钟已经启动。','clock is already running':'时钟正在运行。','manual clock uses single steps':'手动模式请使用“推进一步”。','clock stopped after a processing error; inspect the saved room':'时钟因处理错误停止，请检查房间记录。','room clock is not in an active phase':'当前阶段不能推进时钟。','advance the clock before another AI round':'请先推进仿真时钟，再运行下一轮 AI。','room is not trading':'当前交易阶段已结束。','trading is closed':'合约窗口已关闭。','contract window is closed':'合约窗口已关闭。','only the organizer controls the room clock':'只有管理员可控制房间时钟。'})[value]||value;
  function renderClock(room){
    if(isLeaving())return;
    const clock=room?.clock;
    $('manage-clock-status').hidden=!clock;
    $('clock-controls').hidden=!clock||room.finished||!room.started;
    if(!clock)return;
    clockButtons.forEach(id=>$(id).disabled=trainingBusy||!!trainingOperation?.read()||!!room.finished);
    const running=!!clock.running, timed=clock.mode==='timed', phase=phaseText(clock.phase);
    const remaining=(clock.phase==='trading'?clock.phase_remaining_seconds:clock.remaining_seconds)==null?'—':secondsText(clock.phase==='trading'?clock.phase_remaining_seconds:clock.remaining_seconds);
    const timing=timed?`${running?'运行中':'已暂停'} · 阶段剩余 ${remaining}`:'手动单步，无自动计时';
    $('manage-clock-status').textContent=`${phase} · ${timing} · ${clock.phase==='preparation'?'盘前可查看信息、填写草稿；十点正式开盘后才能提交':clock.phase==='trading'?`交易步 ${clock.trade_step??0}/20 · 交易阶段仿真时间 ${clock.simulated_trading_time||'—'}`:`交割进度 ${room.trading_day} 第${room.current_point}/96点；交易阶段时间已停止，物理时间见世界管理`}${clock.error?` · 错误：${clock.error}`:''}`;
    const finalDay=room.trading_day>=(room.training_end_day||room.month_end);
    $('manage-day').textContent=finalDay?'完成最后交割并结束本局':'完成交割并进入下一训练日';
    $('clock-pause').hidden=!timed||!running;
    $('clock-resume').hidden=!timed||running||room.finished;
    const canStep=['preparation','trading','delivery'].includes(clock.phase)&&!(timed&&running)&&!room.finished;
    $('clock-step').hidden=!canStep;$('clock-step').textContent=clock.phase==='preparation'?'结束准备并开盘':'推进一步';
    $('clock-end-trading').disabled=running;
    $('clock-end-trading').hidden=clock.phase!=='trading'||room.finished;
    const delivery=clock.phase==='delivery';
    $('manage-tick').hidden=!delivery;
    $('manage-day').hidden=!delivery;
    const enterprise=room.npc_mode==='enterprise',staggered=room.npc_attention_protocol==='staggered-baseline-v1';
    $('manage-ai').hidden=enterprise||staggered||delivery;
    $('manage-ai').disabled=running||enterprise||staggered||delivery;
    $('npc-clock-hint').hidden=!(enterprise||staggered);
    $('npc-clock-hint').textContent=enterprise?'企业 NPC 随共享比赛时钟自动决策：手动模式请点“推进一步”，定时模式请恢复时钟。':staggered?'基础策略 NPC 随共享比赛时钟分散参与各交割日：手动模式请点“推进一步”，定时模式请恢复时钟。':'';
    $('manage-tick').disabled=running;
    $('manage-day').disabled=running;
    if(trainingBusy||trainingOperation?.read())clockButtons.forEach(id=>$(id).disabled=true);
    if(room.preseason?.enabled&&room.preseason.phase!=='cleared')$('start-room').disabled=true;
    trainingOperation?.draw();
  }
  const memberFeedback = (text, kind='') => { if(isLeaving())return; const node=$('member-feedback'); node.textContent=text; node.className=`form-feedback ${kind}`; };
  async function api(path, body) {
    if(isLeaving())throw new Error('正在退出登录，本页操作已停止。');
    const options={method:body===undefined?'GET':'POST',headers:{...window.ArenaUnit.headers(),'Content-Type':'application/json',Authorization:`Bearer ${token}`},...(body===undefined?{}:{body:JSON.stringify(body)})};
    const {response,payload}=body===undefined&&path.split('?')[0]==='/api/manage/overview'?await window.TrainingOperation.request(path,options):await fetch(path,options).then(async response=>({response,payload:await response.json()}));
    if(isLeaving())throw new Error('正在退出登录，本页操作已停止。');
    if(!response.ok || payload.code==='room_restoring') {const error=new Error(payload.error || '请求失败');error.code=payload.code;error.status=response.status;error.restoring=payload.restoring;throw error;}
    return payload;
  }
  function enterRoom(session) {
    if(!session){message('请先开培训房间；成员还需分配或自选主体后才能进入。');window.scrollTo({top:0,behavior:'smooth'});return;}
    localStorage.setItem('elec-trade-arena-room-v1',JSON.stringify(session));
    const params=new URLSearchParams({room:session.id});if(overview?.room?.earliest_delivery)params.set('delivery_day',overview.room.earliest_delivery);params.set('hour','12');window.ArenaUnit.addTo(params);location.href='/room?'+params;
  }
  function renderAdmin() {
    if(isLeaving())return;
    $('admin-panel').hidden=false;
    $('room-actions').append($('training-operation'));
    const isSuper=overview.account.role==='super_admin';
    $('role-label').textContent=isSuper?'超级管理员':'管理员';
    $('administrator-section').hidden=!isSuper;
    $('admin-section-link').hidden=!isSuper;
    const structure=JSON.stringify([overview.account.role,overview.administrators,overview.members,overview.seats,overview.room?.id,overview.room?.started,overview.room?.finished,overview.room?.preseason?.phase]);
    const structureChanged=structure!==adminStructure;
    if(isSuper&&structureChanged){
      $('administrators-body').innerHTML=overview.administrators.map(item=>`<tr data-user="${safe(item.username)}"><td>${safe(item.username)}</td><td>${safe(item.name)}</td><td>${item.role==='super_admin'?'超级管理员':'管理员'}</td><td>${item.enabled===false?'已停用':'正常'}</td><td><button type="button" class="reset-account">重置密码</button>${item.role==='super_admin'?'':`<button type="button" class="toggle-account">${item.enabled===false?'启用':'停用'}</button>`}</td></tr>`).join('');
    }
    const room=overview.room;
    const assignmentLocked=!!room?.started||!!(room?.preseason?.enabled&&room.preseason.phase!=="preparation");
    const ready=overview.members.filter(m=>m.enabled!==false&&m.room_id===room?.id&&m.seat_id).length;
    const waiting=overview.members.filter(m=>m.enabled!==false&&m.room_id===room?.id&&!m.seat_id).length;
    $('training-next').hidden=false;
    $('training-next').textContent=!room?'下一步：创建短练习房间，再创建成员并安排任务身份。':room.finished?'本局已结束：进入世界管理核对结算、复盘或同题重练。':!room.started?`本房已认领主体 ${ready} 人；账号池另有 ${waiting} 人尚未安排（含既有账号）。未安排账号不阻止已认领成员开赛；只需确认本次参加者已就绪。`:'成员可进入融合交易；组织者在下方控制训练进度，日结算与复盘见企业工作台。';
    const workspaceEntry=$('world-workspace-entry');
    if(workspaceEntry){workspaceEntry.hidden=false;const params=new URLSearchParams(location.search);params.delete('world');if(room&&!params.has('room'))params.set('room',room.id);workspaceEntry.href='/manage/world'+(params.size?'?'+params:'');}
    if(room&&document.activeElement!==$('manage-auction-day')){const day=room.earliest_delivery||room.month_end;$('manage-auction-day').min=day;$('manage-auction-day').max=room.month_end;if(!$('manage-auction-day').value||$('manage-auction-day').value<day)$('manage-auction-day').value=day;}
    $('summary-status').textContent=room?(room.finished?'已结束':room.started?'比赛进行中':'等待开赛'):'未创建';
    $('summary-id').textContent=room?`房间 ${room.id}`:'尚无培训房间';
    $('summary-day').textContent=room?.trading_day||'—';
    $('summary-members').textContent=overview.members.filter(m=>m.seat_id&&m.room_id===room?.id).length;
    $('create-room').hidden=!!room&&!room.finished;
    $('setup-summary').hidden=!!room&&!room.finished;
    if(workspaceEntry&&room?.finished){workspaceEntry.textContent='同题练习 / 原局复盘（'+room.id+'）';if($('create-room').previousElementSibling!==workspaceEntry)$('create-room').before(workspaceEntry);}else if(workspaceEntry)workspaceEntry.textContent='世界管理';
    $('room-actions').hidden=!room;
    $('management-training-controls').hidden=!room?.started||room.finished;
    $('enter-room').hidden=!room||(room.preseason?.enabled&&room.preseason.phase!=='cleared');
    $('bulk-assign').hidden=!room||room.started||(room.preseason?.enabled&&room.preseason.phase!=='preparation');
    const kinds=[...new Set((overview.seats||[]).filter(s=>s.available).map(s=>s.kind))];
    const selectedKind=$('bulk-kind').value;
    const kindNames={generator:'发电主体',industrial:'工业用户',retailer:'售电公司',vpp:'虚拟电厂'};
    if(structureChanged)$('bulk-kind').innerHTML='<option value="">全部类型</option>'+kinds.map(kind=>`<option value="${safe(kind)}">${safe(kindNames[kind]||kind)}</option>`).join('');
    $('bulk-kind').value=kinds.includes(selectedKind)?selectedKind:'';refreshBulkCategories();
    if(room){$('room-id').textContent=room.id;$('room-state').textContent=room.finished?'已结束':room.started?'进行中':'待开赛';$('room-details').textContent=`训练范围 ${room.start_day} 至 ${room.training_end_day||room.month_end} · 情景 ${{normal:'正常供需',cloudy:'多云新能源',outage:'火电检修/故障',congested:'线路受限',tight:'故障与线路受限',light_load:'低负荷'}[room.scenario]||'未记录'} · NPC ${room.npc_enabled===false?'关闭':room.npc_mode==='enterprise'?'企业计划（试验）':'基础策略'} · 合成规模 ${room.physical_quantity_multiplier||1} 倍 · 当前第 ${room.current_point}/96 点 · 已认领 ${room.participants} 人 · 合成主体 ${room.subjects} 个 · 规则 ${room.rules_version}`;$('start-room').hidden=room.started||room.finished;renderClock(room);}
    if(structureChanged){
    if(assignPreview.length){clearAssignPreview();message('成员或主体状态已更新，请重新生成批量分配预览。');}
    const drafts=new Map([...$('members-body').querySelectorAll('tr[data-user]')].map(row=>[row.dataset.user,{checked:row.querySelector('.bulk-member')?.checked,kind:row.querySelector('.assign-kind')?.value,category:row.querySelector('.assign-category')?.value,size:row.querySelector('.assign-size')?.value,focus:row.contains(document.activeElement)?document.activeElement.className:null,selection:document.activeElement.selectionStart}]));
    $('members-body').innerHTML=overview.members.length?overview.members.map(member=>{
      const seat=overview.seats.find(s=>s.id===(member.portfolio_id||member.seat_id));
      const canChange=room&&!assignmentLocked&&!member.seat_id&&member.enabled!==false;
      const accountActions=isSuper?`<button type="button" class="reset-account">重置密码</button><button type="button" class="toggle-account">${member.enabled===false?'启用':'停用'}</button>`:'';
      return `<tr data-user="${safe(member.username)}"><td data-label="选择"><input class="bulk-member" type="checkbox" aria-label="选择 ${safe(member.username)}" ${canChange?'':'disabled'}></td><td data-label="成员账号">${safe(member.username)}</td><td data-label="姓名">${safe(member.name)}</td><td data-label="主体分配方式">${member.seat_id?safe(member.mode==='self'?'成员自选':'管理方指定'):`<select class="mode-select" ${canChange?'':'disabled'}><option value="assigned" ${member.mode==='assigned'?'selected':''}>管理方指定</option><option value="self" ${member.mode==='self'?'selected':''}>成员自选</option></select>`}</td><td data-label="对应主体">${seat?safe(seat.name):member.mode==='self'?'待成员选择':'待指定'}</td><td data-label="状态">${member.enabled===false?'已停用':'正常'}</td><td data-label="操作">${canChange?`<div class="assignment-controls"><select class="assign-kind" aria-label="${safe(member.username)} 的任务身份"><option value="">全部身份</option><option value="generator">发电企业</option><option value="industrial">用电企业</option><option value="retailer">售电公司</option><option value="vpp">虚拟电厂</option></select><select class="assign-category" aria-label="${safe(member.username)} 的类型或行业"><option value="">请选择类型或行业</option></select><select class="assign-size" aria-label="${safe(member.username)} 的规模"><option value="">请选择规模</option></select><button type="button" class="assign">按条件分配</button><span class="selected-subject" aria-live="polite"></span></div>`:''}${accountActions||(!canChange?'—':'')}</td></tr>`;
    }).join(''):'<tr><td colspan="7">暂无成员。创建账号后即可安排交易主体。</td></tr>';
    for(const row of $('members-body').querySelectorAll('tr[data-user]')){
      const draft=adminDraftRoom===room?.id?drafts.get(row.dataset.user):null;if(!draft)continue;
      const box=row.querySelector('.bulk-member');if(box&&!box.disabled)box.checked=!!draft.checked;
      const kind=row.querySelector('.assign-kind');
      if(kind){kind.value=draft.kind||'';refreshAdminCategories(row,draft.category,draft.size);}

      if(draft.focus){const focus=[...row.querySelectorAll('input,select')].find(el=>el.className===draft.focus&&!el.disabled);if(focus){focus.focus({preventScroll:true});if(focus.type==='text'&&draft.selection!=null)focus.setSelectionRange(draft.selection,draft.selection);}}
    }
    adminDraftRoom=room?.id;
    adminStructure=structure;
    updateSelection();
    }
  }
  function updateSelection(){
    const boxes=[...document.querySelectorAll('.bulk-member:not(:disabled)')];
    const count=boxes.filter(box=>box.checked).length;
    $('selected-count').textContent=`已选 ${count} 人`;
    $('select-all-members').checked=boxes.length>0&&count===boxes.length;
    $('select-all-members').indeterminate=count>0&&count<boxes.length;
  }
  function clearAssignPreview(){assignPreview=[];$('bulk-assign-preview').hidden=true;$('bulk-assign-preview').innerHTML='';}
  function csvCell(value){
    const raw=String(value);
    const protectedValue=/^[\s]*[=+\-@]/.test(raw)?`'${raw}`:raw;
    return `"${protectedValue.replace(/"/g,'""')}"`;
  }
  function downloadCredentials(rows){
    const csv='\ufeff'+[['成员账号','姓名','初始密码','主体分配方式'],...rows.map(row=>[row.username,row.name,row.password,row.mode==='self'?'成员自选':'管理方指定'])].map(row=>row.map(csvCell).join(',')).join('\r\n');
    const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
    const link=document.createElement('a');link.href=url;link.download=`模拟训练成员账号-${new Date().toISOString().slice(0,10)}.csv`;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);
  }
  function renderMember() {
    if(isLeaving())return;
    $('world-workspace-entry').hidden=true;
    $('member-panel').hidden=false;
    $('role-label').textContent='成员';
    $('member-status').textContent=overview.room?(overview.room.finished?'已结束':overview.room.started?'比赛进行中':'等待开赛'):'等待开房';
    $('member-room-id').textContent=overview.room?.id||'—';
    if(overview.active_unit&&overview.room?.id){const contextURL=new URL(location.href);contextURL.searchParams.set('room',overview.room.id);history.replaceState(null,'',contextURL);}
    window.ArenaUnit.mount(overview.units,overview.active_unit,$('member-seat'),()=>trainingBusy||!!trainingOperation?.read());
    $('member-seat').textContent=overview.seat?.name||'待分配';
    $('member-mode-label').textContent=overview.account.mode==='self'?'成员自选':'管理方指定';
    $('training-next').hidden=false;
    $('training-next').textContent=overview.seat?`我的任务身份：${({generator:'发电企业 · 卖出',industrial:'用电企业 · 买入',retailer:'售电公司 · 为客户组合买入',vpp:'虚拟电厂 · 双向'})[overview.seat.kind]||overview.seat.name||'已分配主体'}。${overview.room?.finished?'本局已结束，可进入企业工作台查看账单与复盘。':overview.room?.started?'进入融合交易，选择交割日与小时进行申报。':'主体已就绪；企业工作台可对照计划与合同，交割后产生账单；交易台等待组织者开赛。'}`:'先确认任务身份与主体，再进入同一房间交易。';
    $('member-workbench-entry').hidden=!(overview.room_session&&overview.room?.id);
    if(overview.room_session&&overview.room?.id)$('member-workbench').href='/enterprise?'+window.ArenaUnit.addTo(new URLSearchParams({room:overview.room.id}));
    $('self-panel').hidden=!(overview.account.mode==='self'&&!overview.seat&&overview.room&&!overview.room.started&&(!overview.room.preseason?.enabled||overview.room.preseason.phase==='preparation'));
    $('waiting-panel').hidden=!!overview.seat||!$('self-panel').hidden;
    $('waiting-title').textContent=!overview.room?'等待组织者建房':overview.room.started?'本局已开赛，尚无主体':'等待组织者指定主体';
    $('waiting-help').textContent=!overview.room?'房间创建后会自动更新。':overview.room.started?'本局无法补选主体，请联系组织者安排下一局。':'主体分配后会自动显示入口，无需反复登录。';
    $('member-enter').hidden=!overview.room_session||(overview.room?.preseason?.enabled&&overview.room.preseason.phase!=='cleared');
    if(!$('self-panel').hidden)refreshSelfCategories();
  }
  function load(fresh=false) {
    if(isLeaving())return Promise.resolve(false);
    if(loadTask)return fresh?loadTask.then(()=>load()):loadTask;
    loadTask=loadOverview().finally(()=>{loadTask=null;});
    return loadTask;
  }
  async function loadOverview() {
    if(isLeaving())return false;
    clearTimeout(restoreTimer);
    if(!overview)message('正在加载比赛状态…');
    try {
      const pendingAtRead=trainingOperation?.read();
      const selectedRoom=new URLSearchParams(location.search).get('world')||new URLSearchParams(location.search).get('room');
      const fresh=await api('/api/manage/overview'+(selectedRoom&&selectedRoom!=='missing'?'?room_id='+encodeURIComponent(selectedRoom):''));
      if(isLeaving())return false;
      overview=fresh;
      if(overview.room?.id!==liveRoom){stopLive?.();liveRoom=overview.room?.id;stopLive=null;
        if(liveRoom)stopLive=window.connectRoomLive({session:{id:liveRoom,token},url:'/api/manage/events?room_id='+encodeURIComponent(liveRoom),
          blocked:()=>isLeaving()||trainingBusy||roomCreating||!!loadTask,
          refresh:async()=>{await load();return !!overview&&!syncTerminal&&!restoreFailed;},
          onStale:()=>{if(!isLeaving())message('实时连接中断，正在重连；当前显示上次同步。',true);},onReady:()=>{}});
      }
      $('preseason-entry').hidden=!overview.room?.preseason?.enabled;
      $('preseason-entry').href='/preseason?room='+encodeURIComponent(overview.room?.id||'')+(window.ArenaUnit.get()?'&unit='+encodeURIComponent(window.ArenaUnit.get()):'');
      restoreFailed=false;
      window.TrainingStatus.render(overview.room);
      $('restore-panel').hidden=true;
      $('nav-room').removeAttribute('aria-disabled');
      $('who').textContent=overview.account.name;
      const worldRoom=new URLSearchParams(location.search).get('world')||new URLSearchParams(location.search).get('room');
      if(['admin','super_admin'].includes(overview.account.role)&&worldRoom){const params=new URLSearchParams(location.search);params.delete('world');params.set('room',worldRoom);$('world-workspace-entry').href='/manage/world?'+params;}
      if(['admin','super_admin'].includes(overview.account.role))renderAdmin();else renderMember();
      if(overview.room?.clock_cursor)trainingOperation?.reconcile(overview.room.clock_cursor,pendingAtRead);
      if(overview.room)renderClock(overview.room);
      if(overview.room?.preseason?.enabled&&overview.room.preseason.phase!=='cleared'){$('training-next').hidden=false;$('training-next').textContent=overview.room.preseason.phase==='preparation'?'本场启用了开赛前集中竞价：先分配主体，再由组织者开放密封申报。':'集中竞价申报中：请从上方入口填写量价或选择不申报；统一截止出清后才能进入融合交易。';}
      if($('message').textContent==='正在加载比赛状态…')message('');
    } catch(error) {
      if(isLeaving())return false;
      if([401,403].includes(error.status)){syncTerminal=true;document.querySelectorAll('#admin-panel button,#admin-panel input,#admin-panel select,#member-panel button,#member-panel select').forEach(el=>el.disabled=true);const status=$('training-header-status');if(status)status.textContent='同步已停止 · 请重新登录核对权限';if(error.status===401){location.replace('/login');return false;}}
      if(['room_restoring','room_restore_busy'].includes(error.code)) {
        overview=undefined;
        $('admin-panel').before($('training-operation'));
        $('admin-panel').hidden=true;$('member-panel').hidden=true;$('training-next').hidden=true;
        $('restore-panel').hidden=false;$('nav-room').setAttribute('aria-disabled','true');
        $('restore-title').textContent='正在恢复培训房间';$('restore-help').hidden=false;$('restore-progress').hidden=false;
        const status=error.restoring||{stage:'queued',commands_total:null,commands_completed:0};
        $('restore-progress-text').textContent=window.RoomRecovery.describe(status);
        // One advance may replay an entire day; operation counts are not an ETA.
        $('restore-progress').removeAttribute('value');
        message('');restoreTimer=setTimeout(()=>load().catch(()=>{}),2000);
      } else if(error.code==='room_restore_failed') {
        restoreFailed=true;
        overview=undefined;$('admin-panel').hidden=true;$('member-panel').hidden=true;$('training-next').hidden=true;
        $('restore-panel').hidden=false;$('nav-room').setAttribute('aria-disabled','true');
        $('restore-title').textContent='房间恢复失败';$('restore-help').hidden=true;$('restore-progress').hidden=true;
        $('restore-progress-text').textContent='该房间恢复失败，已停止自动重试。组织者请先保留存档并检查版本兼容性；修复后需重启服务，再重新检查。';message(error.message,true);
      } else if(error.message.includes('登录'))location.replace('/login');else message(error.message,true);
      throw error;
    }
  }
  $('restore-check').onclick=()=>load().catch(()=>{});
  window.addEventListener('pagehide',()=>clearTimeout(restoreTimer));
  $('logout').onclick=()=>window.TrainingOperation.logout({token,stop:()=>{clearTimeout(restoreTimer);clearInterval(memberTimer);document.querySelectorAll('button,input,select').forEach(node=>{node.disabled=true;});},feedback:text=>message(text,false,true)});
  $('clock-mode').onchange=()=>{const manual=$('clock-mode').value==='manual';$('clock-trading-field').hidden=manual;$('clock-delivery-field').hidden=manual;$('clock-trading-seconds').disabled=manual;$('clock-delivery-seconds').disabled=manual;};$('clock-mode').onchange();
  function syncCreateFields(){
    const custom=$('room-range').value==='custom';$('room-end-field').hidden=!custom;$('room-end-day').disabled=!custom;
    const start=new Date(`${$('start-day').value}T00:00:00Z`);if(Number.isNaN(start.getTime()))return;
    const first=new Date(start);first.setUTCDate(first.getUTCDate()+2);const last=new Date(start);last.setUTCDate(last.getUTCDate()+366);
    $('room-end-day').min=first.toISOString().slice(0,10);$('room-end-day').max=last.toISOString().slice(0,10);
    if(!$('room-end-day').value||$('room-end-day').value<$('room-end-day').min)$('room-end-day').value=$('room-end-day').min;
    window.TrainingSetup?.update();
  }
  $('room-range').onchange=syncCreateFields;$('start-day').onchange=syncCreateFields;
  let roomCreating=false;
  $('retail-mode').onchange=()=>{$('retail-rate').value=$('retail-mode').value==='fixed_price'?'260':'5';};
  $('create-room').onsubmit=async e=>{e.preventDefault();if(isLeaving()||roomCreating||!$('create-room').reportValidity())return;roomCreating=true;const submit=$('create-room').querySelector('[type=submit]');submit.disabled=true;try{const clock={mode:$('clock-mode').value,preparation_seconds:Number($('clock-preparation-seconds').value),auto_continue:true,...($('clock-mode').value==='timed'?{trading_seconds:Number($('clock-trading-seconds').value),delivery_seconds_per_step:Number($('clock-delivery-seconds').value)}:{})};const result=await api('/api/manage/room',{start_day:$('start-day').value,seed:Number($('seed').value),clock,horizon_days:$('room-range').value==='single'?1:null,...($('room-range').value==='custom'?{training_end_day:$('room-end-day').value}:{}),npc_mode:$('room-npc').value==='enterprise'?'enterprise':'baseline',physical_quantity_multiplier:Number($('room-quantity-scale').value),physical_options:{retail_contract:{mode:$('retail-mode').value,rate_yuan_per_mwh:Number($('retail-rate').value)},preseason_auction:$('room-preseason').value==='true',scenario:$('room-scenario').value,npc_enabled:$('room-npc').value!=='false'}});const route=new URL(location.href);route.searchParams.delete('world');route.searchParams.set('room',result.room.id);history.replaceState(null,'',route);message('培训房间已创建，请分配主体后开赛。');await load(true);}catch(error){message(friendlyError(error.message),true);}finally{roomCreating=false;if(!isLeaving())submit.disabled=false;}};
  $('start-room').onclick=()=>runTrainingAction(()=>roomAction('start',{}),'正在提交开赛…','比赛已开始，成员可进入交易房间。');
  async function roomAction(action,body,retrying=false){
    if(isLeaving())throw new Error('正在退出登录，本页操作已停止。');
    if(action==='ai-round'&&overview?.room?.npc_mode==='enterprise')throw new Error('企业 NPC 随共享时钟自动决策，请使用“推进一步”或恢复时钟。');
    if(action==='ai-round'&&overview?.room?.npc_attention_protocol==='staggered-baseline-v1')throw new Error('基础策略 NPC 随共享时钟分散参与，请使用“推进一步”或恢复时钟。');
    const session=overview?.room_session;if(!session)throw new Error('请先创建培训房间');
    const progression=window.TrainingOperation.actions.has(action);
    const pending=progression?(retrying?trainingOperation.repeat():trainingOperation.begin(action,body||{})):null;
    const intent=pending?window.TrainingOperation.forEndpoint(pending,'room'):{action,body};
    const starting=intent.action==='start';
    const requestBody=progression?{...intent.body,expected_cursor:pending.cursor,...(starting?{room_id:pending.room}:{response_view:'cursor'})}:body;
    const path=starting?'/api/manage/start':`/api/rooms/${session.id}/${intent.action}`;
    const options={method:requestBody===undefined?'GET':'POST',headers:{...window.ArenaUnit.headers(),'Content-Type':'application/json',Authorization:`Bearer ${starting?token:session.token}`},...(requestBody===undefined?{}:{body:JSON.stringify(requestBody)})};
    try{
      const result=progression?await window.TrainingOperation.request(path,options):await fetch(path,options).then(async response=>({response,payload:await response.json()}));
      if(isLeaving())throw new Error('正在退出登录，本页操作已停止。');
      const {response,payload}=result;if(!response.ok || payload.code==='room_restoring'){const error=new Error(payload.error||'训练操作失败');error.code=payload.code;error.status=response.status;throw error;}
      if(progression)trainingOperation.acknowledge(pending);return payload;
    }catch(error){error.trainingPending=pending;throw error;}
  }
  async function runTrainingAction(operation,pending,success,retrying=false){
    if(isLeaving()||trainingBusy)return;
    if(trainingOperation?.read()&&!retrying){trainingOperation.draw();message('已有推进结果待核查，请在推进控件旁核查原状态。',true);return;}
    trainingBusy=true;clockButtons.forEach(id=>$(id).disabled=true);
    message(pending+' 正在等待服务端响应，勿重复提交。');
    const slow=setTimeout(()=>message(pending+' 响应尚未确认；等待时长不代表仍在计算，请保留本页核查。'),5000);
    let confirmed=false;
    try{const result=await operation();confirmed=true;clearTimeout(slow);if(isLeaving())return;message('服务端已确认操作，正在读取并显示最新房间状态…');await load(true);if(isLeaving())return;if(trainingOperation?.read()?.acknowledged){message('服务端已确认操作，但本页尚未核实新状态；请继续核查，勿重复提交。',true);return;}message(typeof success==='function'?success(result):success);}
    catch(error){trainingOperation?.failed(error,error.trainingPending);const detail=friendlyError(error.message);message((confirmed?'操作已确认，页面同步失败：':'操作响应尚未确认或被拒绝：')+detail+'；请核查已提交状态，勿重复提交。',true);if(!confirmed&&['room_restoring','room_restore_failed','room_restore_busy','progress_cursor_changed'].includes(error.code))try{await load();}catch{}}
    finally{clearTimeout(slow);trainingBusy=false;if(!isLeaving()){clockButtons.forEach(id=>$(id).disabled=false);if(overview?.room)renderClock(overview.room);trainingOperation?.draw();}}
  }
  for(const [id,action] of [['manage-ai','ai-round'],['manage-tick','tick'],['manage-day','advance']])$(id).onclick=()=>runTrainingAction(()=>roomAction(action,{}),action==='advance'?'正在推进到下一天…':'正在更新比赛…','比赛状态已更新');
  for(const [id,action] of [['clock-pause','clock-pause'],['clock-resume','clock-resume'],['clock-step','clock-step'],['clock-end-trading','clock-end-trading']])$(id).onclick=()=>runTrainingAction(()=>roomAction(action,{}),action==='clock-resume'?'正在恢复时钟…':'正在更新仿真时钟…',result=>result.clock?.error||'时钟状态已更新');
  $('manage-auction-clear').onclick=()=>runTrainingAction(()=>{const delivery_day=$('manage-auction-day').value;if(!delivery_day)throw new Error('请选择集中竞价交割日');return roomAction('auction-clear',{delivery_day});},'正在集中竞价出清…',result=>{const day=$('manage-auction-day').value,rows=result.auction.results.filter(r=>r.delivery_day===day);return `${day} 集中竞价已出清：${rows.length} 个时段，成交 ${rows.reduce((sum,r)=>sum+r.quantity_mwh,0).toFixed(3)} MWh`;});
  $('manage-room-export').onclick=async()=>{try{const payload=await roomAction('export');const url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download=`elec-room-${overview.room.id}.json`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(error){message(error.message);}};
  $('enter-room').onclick=()=>enterRoom(overview.room_session);
  $('member-enter').onclick=()=>enterRoom(overview.room_session);
  $('nav-room').onclick=e=>{e.preventDefault();enterRoom(overview?.room_session);};
  $('create-member').addEventListener('input',()=>memberFeedback('填写账号、姓名和至少 8 位的初始密码，然后创建成员。'));
  $('create-member').onsubmit=async e=>{e.preventDefault();const username=$('member-username').value.trim(),name=$('member-name').value.trim(),password=$('member-password').value,selfSelection=$('member-mode').value==='self';if(!username||!name){memberFeedback('请填写成员账号和显示姓名。','error');return;}if(password.length<8){memberFeedback('请填写至少 8 位的初始密码。','error');return;}memberFeedback('正在创建成员…');try{await api('/api/manage/member',{username,name,password,mode:$('member-mode').value});$('create-member').reset();memberFeedback(selfSelection?'成员账号已创建，已开放自选；请成员用自己的账号登录并选择任务主体。':'成员账号已创建，可在下方按任务身份筛选并分配交易主体。','success');await load();}catch(error){memberFeedback(error.message,'error');}};
  $('create-administrator').onsubmit=async e=>{e.preventDefault();const username=$('admin-username').value.trim(),name=$('admin-name').value.trim(),password=$('admin-password').value;if(!username||!name||password.length<8){message('请填写管理员账号、姓名和至少 8 位的初始密码。');return;}try{await api('/api/manage/administrator',{username,name,password});$('create-administrator').reset();message(`管理员 ${username} 已创建。`);await load();}catch(error){message(error.message);}};
  async function accountAction(e){const row=e.target.closest('tr[data-user]');if(!row)return;const username=row.dataset.user;
    if(e.target.matches('.reset-account')){$('reset-password-form').dataset.user=username;$('password-target').textContent=`账号：${username}`;$('new-account-password').value='';$('password-dialog').showModal();}
    if(e.target.matches('.toggle-account')){const item=[...(overview.administrators||[]),...(overview.members||[])].find(a=>a.username===username);try{await api('/api/manage/account-status',{username,enabled:item.enabled===false});message(`账号 ${username} 已${item.enabled===false?'启用':'停用'}。`);await load();}catch(error){message(error.message);}}
  }
  $('administrators-body').onclick=accountAction;
  $('cancel-password').onclick=()=>$('password-dialog').close();
  $('reset-password-form').onsubmit=async e=>{e.preventDefault();const username=e.currentTarget.dataset.user,password=$('new-account-password').value;try{await api('/api/manage/account-password',{username,password});$('password-dialog').close();message(`账号 ${username} 的密码已重置，原登录会话已失效。`);}catch(error){message(error.message);}};
  $('bulk-create-form').onsubmit=e=>{
    e.preventDefault();
    const prefix=$('bulk-prefix').value.trim().toLowerCase(), namePrefix=$('bulk-name-prefix').value.trim();
    const start=Number($('bulk-start').value),count=Number($('bulk-count').value);
    const preview=$('bulk-create-preview');
    if(!/^[a-z0-9_.-]+$/.test(prefix)||!namePrefix||!Number.isInteger(start)||!Number.isInteger(count)||start<0||start+count-1>999999||count<1||count>100){message('请检查账号前缀、序号和数量。');return;}
    const width=Math.max(3,String(start+count-1).length);
    createPreview=Array.from({length:count},(_,index)=>({username:`${prefix}${String(start+index).padStart(width,'0')}`,name:`${namePrefix}${String(start+index).padStart(width,'0')}`}));
    if(createPreview.some(row=>row.username.length>32||row.username.length<3||row.name.length>30||overview.members.some(member=>member.username===row.username))){message('账号已存在，或账号、姓名超过长度限制。');createPreview=[];preview.hidden=true;return;}
    preview.hidden=false;
    preview.innerHTML=`<p>将创建 <b>${count}</b> 个账号，范围 <b>${safe(createPreview[0].username)}</b> 至 <b>${safe(createPreview.at(-1).username)}</b>，${$('bulk-mode').value==='self'?'成员自选':'管理方指定'}主体。</p><div class="bulk-samples">${createPreview.slice(0,8).map(row=>`<span>${safe(row.username)} · ${safe(row.name)}</span>`).join('')}${count>8?`<span>另有 ${count-8} 个</span>`:''}</div><button id="confirm-bulk-create" type="button" class="primary">确认生成并下载账号清单</button>`;
  };
  $('bulk-create-form').oninput=()=>{$('bulk-create-preview').hidden=true;createPreview=[];};
  $('bulk-create-preview').onclick=async e=>{
    if(e.target.id!=='confirm-bulk-create'||!createPreview.length)return;
    e.target.disabled=true;
    try{const result=await api('/api/manage/members-bulk',{prefix:$('bulk-prefix').value.trim(),name_prefix:$('bulk-name-prefix').value.trim(),start:Number($('bulk-start').value),count:Number($('bulk-count').value),mode:$('bulk-mode').value});downloadCredentials(result.created);createPreview=[];$('bulk-create-preview').hidden=true;message(`已创建 ${result.count} 个成员账号，账号清单已下载。`);await load();}
    catch(error){message(error.message);if(!isLeaving())e.target.disabled=false;}
  };
  $('select-all-members').onchange=e=>{document.querySelectorAll('.bulk-member:not(:disabled)').forEach(box=>{box.checked=e.target.checked;});updateSelection();clearAssignPreview();};
  $('members-body').addEventListener('change',e=>{if(e.target.matches('.bulk-member')){updateSelection();clearAssignPreview();}});
  function refreshBulkCategories(){
    const kind=$('bulk-kind').value,category=$('bulk-category'),size=$('bulk-size'),oldCategory=category.value,oldSize=size.value;
    const seats=(overview?.seats||[]).filter(s=>s.available&&s.kind===kind),groups=new Map(seats.map(s=>[s.archetype,s.category_name||s.archetype]));
    category.innerHTML='<option value="">请选择类型或行业</option>'+[...groups].map(([k,v])=>`<option value="${safe(k)}">${safe(v)}</option>`).join('');category.value=groups.has(oldCategory)?oldCategory:'';
    const matches=seats.filter(s=>s.archetype===category.value),sizes=['大型','中大型','中型','小型'].filter(v=>matches.some(s=>s.size===v));
    size.innerHTML='<option value="">请选择规模</option>'+sizes.map(v=>`<option value="${safe(v)}">${safe(v)} · ${matches.filter(s=>s.size===v).length} 个</option>`).join('');size.value=sizes.includes(oldSize)?oldSize:'';
  }
  $('bulk-kind').onchange=()=>{$('bulk-category').value='';$('bulk-size').value='';refreshBulkCategories();clearAssignPreview();};
  $('bulk-category').onchange=()=>{$('bulk-size').value='';refreshBulkCategories();clearAssignPreview();};
  $('bulk-size').onchange=clearAssignPreview;
  $('preview-assign').onclick=()=>{
    const selected=[...document.querySelectorAll('.bulk-member:checked')].map(box=>box.closest('tr').dataset.user);
    const kind=$('bulk-kind').value,category=$('bulk-category').value,size=$('bulk-size').value;
    if(!kind||!category||!size){message('请选择身份、类型或行业及规模。');return;}
    const seats=(overview.seats||[]).filter(seat=>seat.available&&seat.kind===kind&&seat.archetype===category&&seat.size===size);
    if(!selected.length){message('请先勾选成员。');return;}
    if(selected.length>100){message('每批最多分配 100 个成员。');return;}
    if(seats.length<selected.length){message(`符合条件的空闲主体只有 ${seats.length} 个，少于已选成员 ${selected.length} 人。`);return;}
    assignPreview=selected.map((username,index)=>({username,seat_id:seats[index].id}));
    const preview=$('bulk-assign-preview');preview.hidden=false;
    preview.innerHTML=`<p>系统按条件为以下 ${selected.length} 位成员各分配一个空闲主体，请核对：</p><div class="bulk-preview-scroll"><table><thead><tr><th>成员</th><th>分配主体</th></tr></thead><tbody>${assignPreview.map((row,index)=>`<tr><td>${safe(row.username)}</td><td>${safe(seats[index].name)} · ${safe(seats[index].size)}</td></tr>`).join('')}</tbody></table></div><button id="confirm-bulk-assign" type="button" class="primary">确认批量分配</button>`;
  };
  $('bulk-assign-preview').onclick=async e=>{
    if(e.target.id!=='confirm-bulk-assign'||!assignPreview.length)return;
    if(new Set(assignPreview.map(row=>row.seat_id)).size!==assignPreview.length){message('同一个主体不能分配给多个成员。');return;}
    e.target.disabled=true;
    try{const result=await api('/api/manage/assign-bulk',{room_id:overview.room.id,assignments:assignPreview});clearAssignPreview();message(`已为 ${result.count} 个成员分配主体。`);await load(true);}
    catch(error){clearAssignPreview();message(error.message+'；请重新核对空闲主体后生成预览。');await load(true);}
  };
  $('members-body').onchange=async e=>{if(!e.target.matches('.mode-select'))return;const tr=e.target.closest('tr');try{await api('/api/manage/permission',{username:tr.dataset.user,mode:e.target.value});message('主体权限已更新。');await load();}catch(error){message(error.message);await load();}};
  function refreshAdminCategories(row,categoryValue='',sizeValue=''){
    const kind=row.querySelector('.assign-kind').value,category=row.querySelector('.assign-category'),size=row.querySelector('.assign-size');
    const seats=(overview.seats||[]).filter(s=>s.available&&s.kind===kind),groups=new Map(seats.map(s=>[s.archetype,s.category_name||s.archetype]));
    category.innerHTML='<option value="">请选择类型或行业</option>'+[...groups].map(([key,label])=>`<option value="${safe(key)}">${safe(label)}</option>`).join('');category.value=groups.has(categoryValue)?categoryValue:'';
    const candidates=seats.filter(s=>s.archetype===category.value),sizes=['大型','中大型','中型','小型'].filter(v=>candidates.some(s=>s.size===v));
    size.innerHTML='<option value="">请选择规模</option>'+sizes.map(v=>`<option value="${safe(v)}">${safe(v)} · ${candidates.filter(s=>s.size===v).length} 个</option>`).join('');size.value=sizes.includes(sizeValue)?sizeValue:'';
    row.querySelector('.selected-subject').textContent=size.value?'确认后系统分配一个符合条件的空闲主体':'';
  }
  $('members-body').addEventListener('change',e=>{
    if(e.target.matches('.assign-kind,.assign-category,.assign-size')){
      const row=e.target.closest('tr');refreshAdminCategories(row,e.target.matches('.assign-kind')?'':row.querySelector('.assign-category').value,e.target.matches('.assign-size')?row.querySelector('.assign-size').value:'');
    }
  });
  $('members-body').onclick=async e=>{
    if(e.target.matches('.reset-account,.toggle-account')){await accountAction(e);return;}
    if(!e.target.matches('.assign')||e.target.disabled)return;
    const tr=e.target.closest('tr'),criteria={kind:tr.querySelector('.assign-kind').value,archetype:tr.querySelector('.assign-category').value,size:tr.querySelector('.assign-size').value};
    if(Object.values(criteria).some(v=>!v)){message('请选择身份、类型或行业及规模。');return;}
    e.target.disabled=true;
    try{await api('/api/manage/assign',{room_id:overview.room.id,username:tr.dataset.user,criteria});message('主体已分配。');await load(true);}
    catch(error){message(error.message+'；请核对当前分配状态。');await load(true);e.target.disabled=false;}
  };
  const annotationValues={strategy_intent:[['hedge','套保'],['rebalance','调整持仓'],['liquidity','提供流动性'],['speculate','投机'],['unknown','无法判断']],decision_quality:[['sound','合理'],['questionable','需复核'],['poor','明显欠妥'],['uncertain','无法判断']],market_regime:[['scarce','供给偏紧'],['balanced','大体平衡'],['surplus','供给偏松'],['uncertain','无法判断']],anomaly:[['yes','异常'],['no','正常'],['uncertain','无法判断']]};
  function renderAnnotationValues(){$('annotation-value').innerHTML=annotationValues[$('annotation-key').value].map(([value,label])=>`<option value="${value}">${label}</option>`).join('');}
  $('annotation-key').onchange=renderAnnotationValues;renderAnnotationValues();
  async function loadDecisionRooms(){
    const result=await api('/api/manage/rooms');
    $('decision-room').innerHTML=result.rooms.map(room=>`<option value="${safe(room.id)}" ${room.current?'selected':''}>${safe(room.start_day)} · ${safe(room.id)}${room.current?' · 当前':''}</option>`).join('');
    if(result.rooms.length)await loadDecisionReport();else $('decision-summary').textContent='尚无赛事记录。';
  }
  function assessmentOutcome(row){
    const labels={proposed_order:'拟申报',no_uncovered_exposure:'无未覆盖敞口',covered_by_working_orders:'已有挂单占用',no_economic_improvement:'无预期收益改善',quota_exhausted:'操作次数不足',reserved_action_budget:'保留调整机会，暂不新增申报',missing_reference:'参考信息不足',below_quantity_precision:'不足最小电量精度',position_limit_rejected:'超出可申报范围'};
    if(row.kind==='enterprise_plan_blocked')return safe(labels[row.outcome.reason_code]||row.outcome.reason_code)+' · 尚未逐时段评估';
    const counts=row.outcome.reason_counts||{};
    return Object.entries(counts).map(([key,count])=>`${safe(labels[key]||key)} ${safe(count)}个时段`).join('；')+' · 评估不等于成交';
  }
  function analysisAmountStatus(row){
    const s=row.settlement_financial_status;
    const label=({not_billed:'尚未出账',unknown:'状态未知',pending_reference:'待参考价',provisional:'暂计',final_modeled:'已出账范围内模型金额已确认'})[s?.phase]||'状态未知';
    return `${label}${s?.pending_reference_points==null?'':` · ${Number(s.pending_reference_points)}点待参考`}；费用部分覆盖，非全口径结清`;
  }
  async function loadDecisionReport(){
    const roomId=$('decision-room').value;if(!roomId)return;
    const serial=++decisionReadSerial;
    const seat=$('decision-seat').value.trim();
    const fresh=await api(`/api/manage/decision-report?room_id=${encodeURIComponent(roomId)}${seat?`&seat_id=${encodeURIComponent(seat)}`:''}`);
    if(serial!==decisionReadSerial||isLeaving())return;
    decisionReport=fresh;
    const {summary,subjects,recent}=decisionReport;
    $('decision-summary').innerHTML=`<span>决策证据 <b>${summary.total}</b> 条</span><span>真人 <b>${summary.by_controller.human||0}</b></span><span>策略 AI <b>${summary.by_controller.ai||0}</b></span><span>人工标注 <b>${summary.expert_annotations}</b></span><small>AI 来源为确定性策略；旧赛事若缺记录，不能反推当时的观察信息。</small>`;
    const matching=subjects.filter(row=>!seat||`${row.seat_id} ${row.name}`.toLowerCase().includes(seat.toLowerCase()));
    $('subject-analysis').innerHTML=`<p>主体表现（显示 ${Math.min(40,matching.length)} / ${matching.length}，按主体编号筛选）；金额为已出日账及已有调整的累计，待参考费用可能未计齐，不代表全口径结清或企业净利润。</p><table><thead><tr><th>主体</th><th>来源</th><th>决策记录</th><th>委托</th><th>成交次数</th><th>成交电量 MWh</th><th>已出日账累计 元</th></tr></thead><tbody>${matching.slice(0,40).map(row=>`<tr><td>${safe(row.name)}<small> ${safe(row.seat_id)}</small></td><td>${row.controller==='human'?'真人':'策略 AI'}</td><td>${row.decision_records}</td><td>${row.orders}</td><td>${row.trades}</td><td>${row.traded_mwh}</td><td>${row.simulated_settlement_yuan}<small>${safe(analysisAmountStatus(row))}</small></td></tr>`).join('')}</tbody></table>`;
    const actionNames={enterprise_assessment:'企业交易计划评估',enterprise_plan_blocked:'企业计划暂缓',enterprise_batch:'企业批量申报',enterprise_amendment:'企业调整委托',participation_selection:'活动池选择',quote_decision:'融合报价',seat_assignment:'主体分配',start:'开赛',orders:'真人挂单',cancel:'撤单','production-plan':'排产计划','generation-plan':'发电计划',curtail:'负荷压减',advance:'推进交易日',tick:'推进时钟','ai-round':'AI 报价轮次'};
    $('decision-body').innerHTML=recent.length?recent.map(row=>`<tr><td>${row.controller==='human'?'真人':row.controller==='ai'?'策略 AI':'管理操作'}</td><td>${safe(row.seat_id||'—')}</td><td>${safe(row.trading_day||'—')} / ${row.point??'—'}</td><td>${safe(actionNames[row.kind]||row.kind)}${row.intent.side?` · ${row.intent.side==='buy'?'买':'卖'}`:''}${row.intent.price!==undefined?` · 报价 ${safe(row.intent.price)}`:''}</td><td>${['enterprise_assessment','enterprise_plan_blocked'].includes(row.kind)?assessmentOutcome(row):row.outcome.accepted===true?'已执行':row.outcome.accepted===false?`已拒绝 · ${safe(row.outcome.reason_code||'')}`:row.outcome.selected===true?'入选':'未入选'}</td><td><button class="show-decision" type="button" data-id="${safe(row.id)}">证据</button><button class="review-decision" type="button" data-id="${safe(row.id)}">标注</button></td></tr>`).join(''):'<tr><td colspan="6">这场比赛暂无新格式的决策记录。</td></tr>';
    $('annotation-form').hidden=true;
    if(!recent.some(row=>row.id===selectedDecisionId))selectedDecisionId=null;
    if(!recent.some(row=>row.id===evidenceDecisionId)){
      evidenceDecisionId=null;
      $('decision-evidence').hidden=true;
    }
  }
  $('decision-panel').ontoggle=async()=>{if($('decision-panel').open)try{await loadDecisionRooms();}catch(error){message(error.message);}};
  $('load-decisions').onclick=async()=>{try{await loadDecisionReport();}catch(error){message(error.message);}};
  $('decision-room').onchange=async()=>{try{await loadDecisionReport();}catch(error){message(error.message);}};
  $('export-decisions').onclick=async()=>{
    if(isLeaving())return;
    const roomId=$('decision-room').value;if(!roomId)return;
    try{const response=await fetch(`/api/manage/decision-archive?room_id=${encodeURIComponent(roomId)}`,{headers:{...window.ArenaUnit.headers(),Authorization:`Bearer ${token}`}});
      if(!response.ok){const error=await response.json();throw new Error(error.error||'导出失败');}
      const blob=await response.blob();if(isLeaving())return;
      const url=URL.createObjectURL(blob);
      const link=document.createElement('a');link.href=url;link.download=`模拟训练决策数据-${roomId}.zip`;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);message('赛事训练数据 ZIP 已导出。');}
    catch(error){message(error.message);}
  };
  $('decision-body').onclick=e=>{
    if(!e.target.matches('.review-decision,.show-decision'))return;
    selectedDecisionId=e.target.dataset.id;
    const record=decisionReport.recent.find(row=>row.id===selectedDecisionId);
    if(e.target.matches('.show-decision')){
      const observation=record.observation,intent=record.intent,outcome=record.outcome;
      const evidence=$('decision-evidence');evidenceDecisionId=record.id;evidence.hidden=false;
      evidence.innerHTML=`<h3>决策证据 · ${safe(record.seat_id||'管理操作')}</h3><div class="evidence-grid"><div><b>决策前</b><p>交易日 ${safe(observation.trading_day)} · 第 ${observation.point??'—'} 点 · 市场事件序号 ${observation.market_event_index??'—'}</p><p>交割日 ${safe(observation.delivery_day||'—')} · 时段 ${observation.period??'—'} · 预测 ${observation.forecast_mwh??'—'} MWh · 持仓 ${observation.position_mwh??'—'} MWh</p><p>买卖盘口量 ${observation.book_depth_mwh?.buy??'—'} / ${observation.book_depth_mwh?.sell??'—'} MWh · 剩余操作 ${observation.actions_remaining??'—'}</p></div><div><b>动作与即时结果</b><p>${safe(record.kind==='enterprise_assessment'?'企业交易计划评估':record.kind==='enterprise_plan_blocked'?'企业计划暂缓':intent.action||record.kind)} ${intent.side?intent.side==='buy'?'买':'卖':''} ${intent.price??''} ${intent.quantity_mwh??''}</p><p>${['enterprise_assessment','enterprise_plan_blocked'].includes(record.kind)?assessmentOutcome(record):outcome.accepted===true?'已执行':outcome.accepted===false?'已拒绝':outcome.selected===true?'已入选':'未入选'}${outcome.reason_code&&!['enterprise_assessment','enterprise_plan_blocked'].includes(record.kind)?` · ${safe(outcome.reason_code)}`:''}${outcome.order_id?` · 订单 ${outcome.order_id}`:''}</p><p>来源 ${record.controller==='ai'?safe(record.policy.policy_id||'规则策略'):'真人操作'} · 观察口径 ${safe(observation.visibility||'系统状态')}</p></div></div><p class="evidence-note">成交与结算是事后结果，完整盘口和原始数据请下载赛事训练数据。</p>`;
      evidence.scrollIntoView({block:'nearest'});
    }else{$('annotation-target').textContent=`决策 ${selectedDecisionId}`;$('annotation-form').hidden=false;$('annotation-form').scrollIntoView({block:'nearest'});}
  };
  $('annotation-form').onsubmit=async e=>{e.preventDefault();if(!selectedDecisionId)return;try{await api('/api/manage/annotate-decision',{room_id:$('decision-room').value,decision_id:selectedDecisionId,label_key:$('annotation-key').value,label_value:$('annotation-value').value,confidence:Number($('annotation-confidence').value),rationale:$('annotation-rationale').value.trim()});message('人工标注已保存。');$('annotation-rationale').value='';await loadDecisionReport();}catch(error){message(error.message);}};
  function refreshSelfCategories(){
    const seats=(overview?.seats||[]).filter(s=>s.available),kind=$('self-kind').value;
    const category=$('self-archetype'),size=$('self-size'),previousCategory=category.value,previousSize=size.value;
    const kinds=seats.filter(s=>s.kind===kind),groups=new Map();
    kinds.forEach(s=>groups.set(s.archetype,s.category_name||s.archetype));
    category.innerHTML='<option value="">请选择类型或行业</option>'+[...groups].map(([key,label])=>`<option value="${safe(key)}">${safe(label)}</option>`).join('');
    category.value=groups.has(previousCategory)?previousCategory:'';category.disabled=!kind;
    const matching=kinds.filter(s=>s.archetype===category.value),sizes=['大型','中大型','中型','小型'].filter(v=>matching.some(s=>s.size===v));
    size.innerHTML='<option value="">请选择规模</option>'+sizes.map(v=>`<option value="${safe(v)}">${safe(v)} · 可分配 ${matching.filter(s=>s.size===v).length} 个</option>`).join('');
    size.value=sizes.includes(previousSize)?previousSize:'';size.disabled=!category.value;
    const count=matching.filter(s=>s.size===size.value).length;
    $('claim-seat').disabled=claimingSubject||!count;
    $('self-selection').textContent=count?`符合条件的空闲主体共 ${count} 个，确认后由系统分配一个；本场不可更换。`:kind&&!groups.size?'该身份暂无可分配主体，请选择其他身份。':'请选择身份、类型或行业及规模。';
  }
  $('members-body').addEventListener('change',event=>{if(event.target.matches('.assign-select')){const option=event.target.selectedOptions?.[0];event.target.closest('.assignment-controls').querySelector('.selected-subject').textContent=event.target.value?'当前选择：'+option.textContent:'';}});
  $('self-kind').onchange=()=>{$('self-archetype').value='';$('self-size').value='';refreshSelfCategories();};
  $('self-archetype').onchange=()=>{$('self-size').value='';refreshSelfCategories();};
  $('self-size').onchange=refreshSelfCategories;
  let claimingSubject=false;
  $('claim-seat').onclick=async()=>{
    if(claimingSubject)return;
    const criteria={kind:$('self-kind').value,archetype:$('self-archetype').value,size:$('self-size').value};
    if(Object.values(criteria).some(v=>!v)){message('请先选择身份、类型或行业及规模。');return;}
    claimingSubject=true;$('claim-seat').disabled=true;
    try{const result=await api('/api/manage/claim',{room_id:overview.room.id,criteria});message('已分配：'+result.seat.name);await load(true);}
    catch(error){message(error.message+'；请先核对当前主体状态。');await load(true);}
    finally{claimingSubject=false;if(!$('self-panel').hidden)refreshSelfCategories();}
  };
  const usableStart=value=>{const day=new Date(value+'T00:00:00Z');while([0,6].includes(day.getUTCDay()))day.setUTCDate(day.getUTCDate()+1);return day.toISOString().slice(0,10);};
  let createDateEdited=false;$('start-day').addEventListener('input',()=>{createDateEdited=true;});
  const now=new Date();$('start-day').value=usableStart(now.toISOString().slice(0,10));syncCreateFields();
  fetch('/api/meta').then(r=>r.json()).then(meta=>{if(!isLeaving()&&!createDateEdited&&document.activeElement!==$('start-day')){$('start-day').value=usableStart(meta.default_start_day);syncCreateFields();}}).catch(()=>{});
  load().then(()=>{if(new URLSearchParams(location.search).get('room')==='missing')message('请先开培训房间；成员还需分配或自选主体后才能进入。');}).catch(()=>{});
  const memberTimer=setInterval(()=>{if(!isLeaving()&&!syncTerminal&&!restoreFailed&&!trainingBusy&&!roomCreating&&!trainingOperation?.isChecking?.()&&!document.hidden)load().catch(()=>{});},30000);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!isLeaving()&&!syncTerminal&&!restoreFailed&&!trainingBusy&&!roomCreating)load().catch(()=>{});});
  window.addEventListener('pagehide',()=>{clearInterval(memberTimer);stopLive?.();});
})();
