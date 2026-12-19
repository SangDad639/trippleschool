/* MV Studio account modal and login flow, adapted only for Auto Motion Post endpoints. */
(() => {
  if(new URLSearchParams(location.search).get('demo')==='1'){
    window.motionAccountReady=Promise.resolve(true)
    return
  }
  let resolveReady,ACCOUNT=null,googleWait=0,checking=false
  window.motionAccountReady=new Promise(resolve=>{resolveReady=resolve})
  const $=selector=>document.querySelector(selector)
  const api=async(path,body)=>{
    const res=await fetch('/api/account'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
    const data=await res.json()
    if(!res.ok)throw Error(data.error||'ตรวจสิทธิ์ Triple School ไม่สำเร็จ')
    return data
  }
  const openModal=id=>$('#'+id).classList.add('on')
  const closeModal=id=>$('#'+id).classList.remove('on')
  const toast=text=>{if(typeof say==='function')say(text)}
  function lock(locked){
    document.body.dataset.accountLocked=String(locked)
    for(const selector of ['#aff9','#supportRoot'])if($(selector))$(selector).inert=locked
    if(locked)document.querySelectorAll('dialog[open]').forEach(d=>d.close())
  }
  function show(a){
    ACCOUNT=a
    $('#regLink').href=a.registerUrl
    $('#acctPill').hidden=!a.loggedIn
    const accountLabel=document.documentElement.hasAttribute('data-guide-workspace')?'บัญชีของฉัน':(a.email||'')
    $('#acctPill').textContent='👤 '+accountLabel+' · '+(a.allowed?'ตัวเต็ม':'ยังไม่มีสิทธิ์')
    $('#recheckPill').hidden=!a.loggedIn
    $('#licenseEmail').textContent=accountLabel
    $('#buyLink').href=a.buyUrl
    if(!a.loggedIn){
      lock(true);closeModal('licenseModal');openModal('loginModal')
      if(!$('#loginModal').contains(document.activeElement))$('#loginEmail').focus()
      if(a.error&&!a.error.includes('ก่อนใช้งาน'))$('#loginErr').textContent=a.error
      return false
    }
    if(!a.allowed){
      lock(true);closeModal('loginModal');openModal('licenseModal')
      $('#licenseErr').textContent=a.error||'บัญชีนี้ยังไม่มีสิทธิ์ Auto Motion Post'
      return false
    }
    closeModal('loginModal');closeModal('licenseModal');lock(false)
    return true
  }
  async function loadAccount(){
    try{return show(await api(''))}
    catch(err){$('#loginErr').textContent=err.message;lock(true);openModal('loginModal');return false}
  }
  // Same submit behavior and element IDs as MV Studio.
  async function doLogin(e){
    e.preventDefault()
    $('#loginErr').textContent=''
    $('#loginBtn').disabled=true
    try{
      const a=await api('/login',{email:$('#loginEmail').value,password:$('#loginPass').value})
      $('#loginPass').value=''
      if(show(a)){toast('เข้าสู่ระบบแล้ว 👋');location.reload()}
    }catch(err){$('#loginErr').textContent=err.message}
    $('#loginBtn').disabled=false
  }
  async function googleLogin(){
    const button=$('#googleBtn')
    if(button.disabled)return
    button.disabled=true
    $('#loginErr').textContent='กำลังเปิด Google Chrome…'
    let result
    try{result=await api('/google',{})}
    catch(err){$('#loginErr').textContent=err.message;return}
    finally{button.disabled=false}
    $('#loginErr').textContent='เลือกบัญชี Google ใน Chrome แล้วกลับมาที่นี่ โปรแกรมจะเข้าใช้งานให้อัตโนมัติ'
    clearTimeout(googleWait)
    const until=Date.now()+result.expiresIn*1000
    const wait=async()=>{
      try{
        const a=await api('')
        if(a.loggedIn){
          if(show(a)){toast('เข้าสู่ระบบแล้ว 👋');location.reload()}
          return
        }
      }catch{}
      if(Date.now()<until)googleWait=setTimeout(wait,1500)
      else $('#loginErr').textContent='หมดเวลาล็อกอิน กดเข้าสู่ระบบด้วย Google อีกครั้ง'
    }
    googleWait=setTimeout(wait,1500)
  }
  async function recheck(){
    if(checking)return
    checking=true
    try{if(show(await api('/recheck',{})))location.reload()}
    catch(err){$('#licenseErr').textContent=err.message}
    finally{checking=false}
  }
  async function logout(){
    if(!window.confirm('ออกจากระบบ '+(ACCOUNT?.email||'')+' ?'))return
    try{await api('/logout',{})}catch{}
    location.reload()
  }
  async function boot(){
    const link=document.createElement('link')
    link.rel='stylesheet';link.href='/account.css';document.head.appendChild(link)
    const res=await fetch('/account-view.html')
    if(!res.ok)throw Error('โหลดหน้าล็อกอินไม่ได้')
    const root=document.createElement('div')
    root.id='account-ui';root.className='motion-account-ui';root.innerHTML=await res.text()
    document.body.appendChild(root)
    root.insertAdjacentHTML('beforeend',[
      '<div class="modal" id="licenseModal" role="dialog" aria-labelledby="licenseTitle" aria-modal="true"><div class="sheet login-sheet">',
      '<div class="sheet-head"><h3 id="licenseTitle">สิทธิ์ Auto Motion Post</h3></div><div class="sheet-body login-body">',
      '<p class="hint" id="licenseEmail"></p><p class="hint login-err" id="licenseErr"></p>',
      '<a class="btn btn-y" id="buyLink" target="_blank" rel="noopener">ซื้อ Auto Motion Post / สมาชิกรายปี</a>',
      '<button class="btn" id="licenseRecheck">↻ ซื้อแล้ว? ตรวจสิทธิ์</button><button class="btn" id="licenseSwitch">เปลี่ยนบัญชี</button></div></div></div>'
    ].join(''))
    const session=document.createElement('div')
    session.id='account-session';session.className='motion-account-ui'
    session.innerHTML='<button class="pill acct" id="acctPill" hidden title="กดเพื่อออกจากระบบ"></button><button class="pill" id="recheckPill" hidden>↻ ซื้อแล้ว? ตรวจสิทธิ์</button>'
    $('#aff9 .bar').insertAdjacentElement('afterend',session)
    $('#loginModal').setAttribute('role','dialog')
    $('#loginModal').setAttribute('aria-label','เข้าสู่ระบบ Triple School')
    $('#loginModal').setAttribute('aria-modal','true')
    $('#loginEmail').setAttribute('aria-label','อีเมล')
    $('#loginPass').setAttribute('aria-label','รหัสผ่าน')
    $('#loginForm').onsubmit=doLogin
    $('#googleBtn').onclick=googleLogin
    $('#acctPill').onclick=logout
    $('#recheckPill').onclick=recheck
    $('#licenseRecheck').onclick=recheck
    $('#licenseSwitch').onclick=logout
    resolveReady(await loadAccount())
    setInterval(async()=>{
      if(checking)return
      const wasAllowed=ACCOUNT?.allowed
      const ok=await loadAccount()
      if(ok&&!wasAllowed)location.reload()
    },30000)
  }
  boot().catch(err=>{
    lock(true)
    document.body.insertAdjacentHTML('beforeend','<p id="accountLoadError" role="alert"></p>')
    $('#accountLoadError').textContent=err.message
    resolveReady(false)
  })
})()
