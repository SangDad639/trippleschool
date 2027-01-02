'use strict';
(async () => {
  const version = new URL(document.currentScript.src).search; // ?v= ที่ index.html ใช้เรียกไฟล์นี้
  const byId = id => document.getElementById(id);
  const school = byId('school');
  const studio = byId('aff9');
  let token, account, busy = false, loaded = false, showing = false, pending = 0;
  async function request(action = '', body = {}) {
    const response = await fetch('/api/account' + action, action ? {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-App-Token': token },
      body: JSON.stringify(body)
    } : { cache: 'no-store' });
    const data = await response.json();
    if (!response.ok) throw Object.assign(Error(data.error || 'ติดต่อ Triple School ไม่สำเร็จ'), {code: data.code});
    if (data.token) token = data.token;
    return data;
  }
  function render(data) {
    if (loaded && !data.allowed) {
      studio.hidden = true;
      location.reload();
      return;
    }
    account = data;
    const locked = showing || !data.allowed;
    school.hidden = !locked;
    studio.hidden = locked;
    byId('loginForm').hidden = data.loggedIn;
    byId('loggedIn').hidden = !data.loggedIn;
    byId('accountEmail').textContent = data.email;
    byId('logout').hidden = byId('recheck').hidden = !(data.saved || data.loggedIn);
    byId('backToStudio').hidden = !data.allowed;
    byId('schoolAccount').textContent = data.email || 'บัญชี';
    byId('googleBtn').hidden = !data.googleReady;
    school.querySelector('.login-or').hidden = !data.googleReady;
    byId('loginErr').textContent = data.error || '';
    if (data.allowed && !loaded) {
      loaded = true;
      const script = document.createElement('script');
      script.src = '/app.js' + version;
      document.body.append(script);
    }
  }
  async function act(action, body) {
    if (busy) return;
    busy = true;
    pending = 0;
    const buttons = school.querySelectorAll('button');
    buttons.forEach(button => button.disabled = true);
    byId('loginErr').textContent = 'กำลังตรวจสอบ…';
    try {
      const data = await request('/' + action, body);
      if (data.opened) {
        pending = Date.now() + 600000;
        byId('loginErr').textContent = 'เลือกบัญชี Google ใน Chrome แล้วกลับมาที่นี่';
      } else {
        showing = false;
        render(data);
      }
    } catch (e) {
      byId('loginErr').textContent = e.message;
    } finally {
      byId('loginPass').value = '';
      buttons.forEach(button => button.disabled = false);
      busy = false;
    }
  }
  try {
    const template = await fetch('/assets/account-view.html');
    if (!template.ok) throw Error();
    school.innerHTML = await template.text();
    byId('loginForm').onsubmit = event => {
      event.preventDefault();
      act('login', {email: byId('loginEmail').value.trim(), password: byId('loginPass').value});
    };
    byId('googleBtn').onclick = () => act('google');
    byId('logout').onclick = () => act('logout');
    byId('recheck').onclick = () => act('recheck');
    byId('schoolAccount').onclick = () => { showing = true; render(account); };
    byId('backToStudio').onclick = () => { showing = false; render(account); };
    render(await request());
    let disconnected = false;
    async function poll() {
      // update.js showUpdating(): the program closes and reopens on purpose; that page reloads itself.
      if (window.shopeeUpdating) return;
      if (!busy) {
        try {
          const data = await request();
          if (disconnected) {
            disconnected = false;
            if (!studio.hidden) byId('schoolAccount').textContent = data.email || 'บัญชี';
            else byId('loginErr').textContent = data.error || '';
          }
          if (!busy && (data.allowed !== account.allowed || data.email !== account.email ||
              data.error !== account.error || data.saved !== account.saved)) {
            pending = 0;
            render(data);
          }
          if (pending && Date.now() > pending) {
            pending = 0;
            byId('loginErr').textContent = 'หมดเวลา กรุณาเข้าสู่ระบบด้วย Google อีกครั้ง';
          }
        } catch (e) {
          // A reload while the server is down would replace this polling page with a browser error.
          if (e.code === 'PAGE_KEY') { location.reload(); return; }
          disconnected = true;
          const text = 'ขาดการเชื่อมต่อ · กำลังรอโปรแกรมกลับมา';
          if (!studio.hidden) byId('schoolAccount').textContent = text;
          else byId('loginErr').textContent = text;
        }
      }
      setTimeout(poll, pending ? 1200 : 4000);
    }
    setTimeout(poll, 2000);
  } catch (e) {
    // PAGE_KEY: the address was typed, or opened in another browser than the one the program opened.
    school.textContent = e.code === 'PAGE_KEY' ? e.message : 'เปิดหน้าบัญชีไม่สำเร็จ กรุณาเปิด Shopee Affiliate Auto ใหม่';
  }
})();
