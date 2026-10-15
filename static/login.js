(() => {
  const $ = id => document.getElementById(id);
  const message = text => { $('login-message').textContent = text; };
  const logoutFeedback=window.TrainingOperation.consumeLogoutFeedback()||(new URLSearchParams(location.search).get('logout')==='feedback-unavailable'?'退出结果无法保存，请重新登录。':'');
  if(logoutFeedback)message(logoutFeedback);
  async function send(path, body) {
    const response = await fetch(path, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || '操作失败');
    return payload;
  }
  async function prepare() {
    try {
      const response = await fetch('/api/manage/bootstrap');
      const payload = await response.json();
      if (payload.required) {
        $('login-tab').textContent = '创建超级管理员';
        $('login-account').placeholder = '设置超级管理员账号';
        $('login-password').placeholder = '设置密码（至少 8 位）';
        $('login-password').autocomplete = 'new-password';
        $('login-form').dataset.bootstrap = 'true';
        $('login-form').querySelector('button[type=submit]').textContent = '创建超级管理员';
        message([logoutFeedback,'首次使用：创建超级管理员后，可在管理页创建其他管理员和成员。'].filter(Boolean).join(' '));
      }
    } catch (error) { message([logoutFeedback,error.message].filter(Boolean).join(' ')); }
  }
  $('login-form').addEventListener('submit', async event => {
    event.preventDefault();
    const button = event.submitter || $('login-form').querySelector('button');
    if(button.disabled)return;
    button.disabled = true;
    message('正在验证账号…');
    try {
      const path = $('login-form').dataset.bootstrap === 'true' ? '/api/manage/bootstrap' : '/api/manage/login';
      const payload = await send(path, {username:$('login-account').value.trim(),password:$('login-password').value});
      sessionStorage.setItem('arena-management-token',payload.token);
      sessionStorage.setItem('arena-management-username',payload.account.username);
      sessionStorage.setItem('arena-training-session','1');
      localStorage.removeItem('elec-trade-arena-room-v1');
      location.replace('/manage');
    } catch (error) { message(error.message); button.disabled = false; }
  });
  prepare();
})();
