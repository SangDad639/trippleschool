'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const esc=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const icon=n=>icons[n]||'';
const button=(a,label,cls='',disabled=false)=>'<button type="button" data-action="'+a+'" class="'+cls+'" '+(disabled?'disabled':'')+'>'+label+'</button>';
const opt=(v,l,chosen)=>'<option value="'+esc(v)+'" '+(v===chosen?'selected':'')+'>'+esc(l)+'</option>';
const routeTab=()=>['home','input','flow','dashboard'].includes(location.hash.slice(1))?location.hash.slice(1):'home';
let state,catalog,token,tab=routeTab(),current,draft,preset='',filter='',query='',poll,updateTimer,timer,photo='',connection='';
let productPreview={items:[]},productPreviewFilter='pass';
const shownRuleAlerts=new Set();
let startPending=false,activityRow='',launchRequestId='';
const services={tm:'Thaimart',fb:'Facebook',ai:'Meta AI'};
const inputAccounts={};
const modal=$('dialog');
const at=s=>new Date(s).toLocaleTimeString('th-TH',{hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZone:'Asia/Bangkok'});
const taskDate=s=>new Date(s).toLocaleDateString('th-TH',{day:'numeric',month:'short',year:'numeric',timeZone:'Asia/Bangkok'});
const taskWhen=t=>taskDate(t.at)+' · '+at(t.at)+' น.';
const jobs=r=>state.tasks.filter(t=>t.row===r.id);
const terminal=t=>['done','review','cancelled'].includes(t.stage);
const acct=id=>state.accounts.find(a=>a.id===id);
const page=r=>acct(r.fb)?.pages?.find(p=>p.id===r.page);
const name=r=>r.name||page(r)?.name||'เพจใหม่';
const pic=r=>{const p=r.photo||page(r)?.picture||'';const safe=/^data:image\/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$/.test(p)||/^https:\/\/(?:[a-z0-9-]+\.)*(?:fbcdn\.net|facebook\.com)\//i.test(p);return '<span class="avatar">'+(safe?'<img referrerpolicy="no-referrer" src="'+esc(p)+'" alt="">':icon('CircleUserRound'))+'</span>'};
const design=id=>catalog.templates.find(t=>t.id===id);
const thumb=id=>design(id)?'<img class="thumb" src="'+esc(design(id).preview)+'" alt="'+esc(design(id).name)+'">':'';
const dot=color=>'<i class="dot '+color+'"></i>';
const linkPlacement=r=>r?.linkPlacement==='caption'?'caption':'comment';
const isAlbum=t=>t?.photoFormat==='album';
const formatNames={single:'ภาพเดี่ยว',album:'ชุด 4 ภาพ',video:'วิดีโอ'};
// หนึ่ง Row โพสต์แบบเดียว และเลือกได้เฉพาะเทมเพลตชนิดเดียวกัน
const rowFormat=r=>Object.hasOwn(formatNames,r?.formats?.[0])?r.formats[0]:'single';
const formatCount=r=>rowFormat(r)==='video'?'30 วิ':rowFormat(r)==='album'?'4':'1';
const formatLabel=r=>formatNames[rowFormat(r)];
const ofFormat=(t,kind)=>(t?.video?'video':isAlbum(t)?'album':'single')===kind;
const rowDesigns=r=>r.designs.filter(id=>!design(id)||ofFormat(design(id),rowFormat(r)));
const placementName=value=>value==='caption'?'ท้ายแคปชัน':'คอมเมนต์แรก';
const placementIcon=value=>value==='caption'?icon('Link2'):'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" class="placement-icon"><path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8z"/></svg>';
function notify(message,error=false){
 $('#toast').textContent=message;$('#toast').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('#toast').hidden=true,4500);
 if(modal.open){
  let notice=$('#modalNotice');
  if(!notice){notice=document.createElement('p');notice.id='modalNotice';$('.content').prepend(notice)}
  notice.className='modal-notice'+(error?' is-error':'');
  notice.setAttribute('role',error?'alert':'status');notice.textContent=message;
 }
}
async function fetchJSON(url,options={},timeout=12000){
 const controller=new AbortController(),deadline=setTimeout(()=>controller.abort(),timeout);
 try{
  const res=await fetch(url,{...options,signal:controller.signal});
  const data=await res.json();
  if(!res.ok)throw Error(data.error||'ทำรายการไม่สำเร็จ');
  return data;
 }catch(error){
  if(error.name==='AbortError')throw Error('ยังไม่ได้รับคำตอบจากโปรแกรม กรุณาดูสถานะคิวก่อนเริ่มซ้ำ');
  if(error instanceof TypeError)throw Error('การเชื่อมต่อกับโปรแกรมขาด กรุณาดูสถานะคิวก่อนเริ่มซ้ำ');
  throw error;
 }finally{clearTimeout(deadline)}
}
async function request(value){
  return fetchJSON('/api/action',{method:'POST',headers:{'Content-Type':'application/json','X-App-Token':token},body:JSON.stringify(value)});
}
async function refresh(drawPage=true){
  const data=await fetchJSON('/api/state');state=data.state;token=data.token;
  if(drawPage)draw();
}
async function act(action,extra={}){
  try{const result=await request({action,...extra});await refresh();return result}
  catch(error){notify(error.message,true);throw error}
}
// ⟳ อัปเดต: templates first, then the program itself (updater.py). The program closes and opens again.
async function updateRequest(kind,timeout=30000){
  return fetchJSON('/api/update/'+kind,{method:'POST',headers:{'Content-Type':'application/json','X-App-Token':token},body:'{}'},timeout);
}
function markUpdate(info){
  const el=$('[data-action=updateAll]');if(!el||el.disabled)return;
  el.classList.toggle('has-update',!!info?.latest);
  el.textContent=info?.latest?'⟳ อัปเดต · มีรุ่นใหม่':'⟳ อัปเดต';
}
async function watchUpdate(){
  try{
    const info=await fetchJSON('/api/update');markUpdate(info);
    const r=info.result;
    if(r)notify(r.ok?'อัปเดตโปรแกรมเป็นรุ่น v'+r.version+' แล้ว':r.message||'อัปเดตไม่สำเร็จ ใช้รุ่นเดิมต่อ',!r.ok);
  }catch{}
}
async function updateAll(el){
  el.disabled=true;el.textContent='กำลังอัปเดต…';
  let info;
  try{
    let templates;
    try{
      const r=await request({action:'syncCatalog'});catalog=await fetchJSON('/api/catalog');await refresh();
      const c=r?.center||{};templates=c.ok?'อัปเดตเทมเพลตแล้ว':c.busy?'กำลังอัปเดตเทมเพลตอยู่':'ใช้เทมเพลตเดิมต่อ ('+(c.message||'อัปเดตไม่สำเร็จ')+')';
    }catch(error){templates='ใช้เทมเพลตเดิมต่อ ('+error.message+')'}
    try{info=await updateRequest('check')}
    catch(error){return notify(templates+' · ตรวจรุ่นโปรแกรมไม่สำเร็จ: '+error.message,true)}
    if(!info.enabled)return notify(templates+' · ชุดนี้เป็นโค้ดสำหรับพัฒนา ไม่อัปเดตตัวเอง');
    if(!info.latest)return notify(templates+' · โปรแกรมเป็นรุ่นล่าสุดแล้ว (v'+info.current+')');
    popup('มีโปรแกรมรุ่นใหม่ v'+esc(info.latest),'<div class="stack"><p>'+esc(templates)+'</p>'+
      '<p>ตอนนี้ใช้ v'+esc(info.current)+' กด "อัปเดตเลย" แล้วโปรแกรมจะดาวน์โหลดรุ่นใหม่ ปิดตัวเอง แล้วเปิดใหม่เอง หน้านี้จะโหลดใหม่เมื่อเสร็จ</p>'+
      '<p class="muted">บัญชี คิวงาน และตารางโพสต์อยู่ครบเหมือนเดิม</p>'+
      (info.notes?'<p class="muted" style="white-space:pre-wrap">'+esc(info.notes)+'</p>':'')+
      (info.busy?'<p class="modal-notice is-error" id="updateBusy" role="alert">รอขั้นตอนที่กำลังทำอยู่ให้จบก่อน ปุ่มอัปเดตจะกดได้เองเมื่อเสร็จ</p>':'')+'</div>',
      button('close','ไว้ทีหลัง')+button('installUpdate','อัปเดตเลย','hot',info.busy));
    if(info.busy)waitUntilIdle();
  }finally{el.disabled=false;markUpdate(info)}
}
// The popup opened while a step ran (e.g. the Facebook check after opening): enable it once that ends.
function waitUntilIdle(){
  const wait=setInterval(async()=>{
    const install=$('dialog[open] [data-action=installUpdate]');
    if(!install){clearInterval(wait);return}
    try{
      const info=await fetchJSON('/api/update');
      if(info.busy||!info.latest)return;
      clearInterval(wait);install.disabled=false;$('#updateBusy')?.remove();
    }catch{}
  },3000);
}
function showUpdating(version){
  window.thaimartUpdating=true;clearInterval(poll);clearInterval(updateTimer);
  popup('กำลังอัปเดตเป็น v'+esc(version),'<div class="stack"><p>โปรแกรมกำลังปิดแล้วเปิดใหม่ หน้านี้จะโหลดใหม่เองเมื่อเสร็จ</p><p class="muted">ไม่ต้องปิดหน้านี้ ถ้ามีหน้าต่างดำเปิดขึ้นมาใหม่ ปล่อยไว้ได้เลย นั่นคือโปรแกรมรุ่นใหม่</p></div>');
  // Every start makes a new page token: a different one, seen twice, is the reopened program.
  const before=token;let ups=0;const started=Date.now();
  const tick=setInterval(async()=>{
    let now='';
    try{const res=await fetch('/api/account',{cache:'no-store'});if(res.ok)now=(await res.json()).token||''}catch{}
    ups=now&&now!==before?ups+1:0;
    if(ups>=2){clearInterval(tick);location.replace('/?v='+encodeURIComponent(version))}
    if(Date.now()-started>10*60*1000){clearInterval(tick);notify('โปรแกรมยังไม่เปิดขึ้นมาใหม่ ลองเปิดจากไอคอน เปิด Thaimart Affiliate Auto อีกครั้ง',true)}
  },2000);
}
function title(text,sub,action=''){return '<div class="pair heading"><div><h1>'+text+'</h1><p>'+sub+'</p></div>'+action+'</div>'}
function empty(text,desc,action){return '<div class="block empty"><span class="symbol">'+icon('Workflow')+'</span><h2>'+text+'</h2><p>'+desc+'</p>'+action+'</div>'}
function popup(text,body,foot='',large=false){
  activityRow='';
  modal.className=large?'large':'';
  $('#modal').innerHTML='<div class="pair modalHead"><h2 id="modalTitle">'+text+'</h2>'+button('close',icon('X'),'bare')+'</div><div class="content">'+body+'</div>'+(foot?'<footer>'+foot+'</footer>':'');
  if(!modal.open)modal.showModal();
}
const footer=(a,label='บันทึก')=>button('close','ยกเลิก')+button(a,label,'hot');
const renderMedia=t=>t.format==='video'||t.creative?.video||t.video?'วิดีโอ':'ภาพ';
const canContinue=(r,t)=>t.test||(r.active&&!r.scheduleWaitingForRun);
const retryTime=t=>Number(t.retryAt)*1000;

function activityTask(r){
  const pending=jobs(r).filter(t=>!terminal(t));
  const eligible=pending.filter(t=>canContinue(r,t));
  const now=Date.now();
  return pending.find(t=>t.running)||eligible.find(t=>t.test||Date.parse(t.start)<=now)||eligible[0]||pending[0];
}

function status(r,task=activityTask(r)){
  if(r.hold==='rules')return ['รอแก้กฎสินค้า','orange'];
  if(r.hold)return [{login:'เข้าสู่ระบบอีกครั้ง',captcha:'ยืนยัน CAPTCHA',credit:'เติมเครดิต',template:'เลือกเทมเพลตใหม่'}[r.hold],'red'];
  if(task?.running){
    const albumProgress=task.format==='album'?' '+Math.min((task.shotsDone||0)+1,4)+'/4':'';
    const renderAction=renderMedia(task)==='วิดีโอ'?'ผลิตวิดีโอ':'สร้างภาพ'+albumProgress;
    const action={search:'ค้นหาสินค้า',creative:'คิดแคปชัน',render:renderAction,publish:'โพสต์',comment:'แปะลิงก์'}[task.stage];
    return task.error?['กำลังลองใหม่ · '+action,'purple']:['กำลัง'+action,'blue'];
  }
  if(r.waitingForRun)return [task&&(r.active||task.test)?'พักงาน · '+stage(task):'รอเริ่มงาน','dim'];
  if(task&&canContinue(r,task)){
    const now=Date.now();
    if(task.waitingTemplates)return ['รอเทมเพลต','dim'];
    if(retryTime(task)>now)return task.error?['รอลองใหม่','purple']:['รอตรวจอีกครั้ง','dim'];
    if(task.error)return ['รอคิวลองใหม่','purple'];
    if(!task.test&&task.stage==='publish'&&Date.parse(task.at)>now)return ['รอเวลาโพสต์','green'];
    if(task.test||Date.parse(task.start)<=now)return ['รอคิว · '+stage(task),'dim'];
  }
  if(r.active&&r.scheduleWaitingForRun)return ['รอเริ่มตาราง','dim'];
  return r.active?['รอรอบถัดไป','green']:['พัก / ยังไม่เริ่ม','dim'];
}
function draw(){
  const scroll=$('.scroll')?.scrollLeft||0;
  const focusedFlowScroll=document.activeElement?.matches('.flow-scroll');
  $('nav').innerHTML=[['home','Link2','หน้าแรก'],['input','Plug','บัญชี'],['flow','Workflow','Flow'],['dashboard','LayoutDashboard','Dashboard']].map(([k,i,n])=>button('tab:'+k,icon(i)+n,tab===k?'active':'')).join('');
  $('nav .active')?.setAttribute('aria-current','page');
  $('main').innerHTML=({home:homeView,input:inputView,flow:flowView,dashboard:dashboard})[tab]();
  const held=state.rows.filter(r=>r.hold==='rules');
  if(held.length&&tab!=='dashboard'){
    $('main').insertAdjacentHTML('afterbegin',held.map(r=>'<div class="rule-banner pair"><span>'+icon('TriangleAlert')+' <b>'+esc(name(r))+'</b> · รอแก้กฎสินค้า · พักการค้นหาแล้ว</span>'+button('activity:'+r.id,'ดูเหตุผลและแก้กฎ')+'</div>').join(''));
  }
  const pendingAlert=held.find(r=>!shownRuleAlerts.has(r.ruleHold?.token));
  if(pendingAlert&&!modal.open&&!startPending&&!document.activeElement?.matches('input,select,textarea'))edit('activity',pendingAlert);
  if(state.runtimeMode==='settings')$('main').insertAdjacentHTML('afterbegin','<div class="block" role="status"><small>เปิดเฉพาะหน้าตั้งค่า · คิวงานยังไม่เริ่มทำงาน</small></div>');
  if($('.scroll'))$('.scroll').scrollLeft=scroll;
  if(focusedFlowScroll)$('.flow-scroll')?.focus({preventScroll:true});
  if(tab==='flow')filterRows();
}
function homeView(){
 const ready=Object.keys(services).every(key=>state.accounts.some(a=>a.service===key&&a.connected));
 const looks=catalog.templates.slice(0,3).map(t=>'<figure><img src="'+esc(t.preview)+'" alt="'+esc(t.name)+'" width="240" height="240"><figcaption>'+esc(t.name)+'</figcaption></figure>').join('');
 const steps=[['input','01','เชื่อมบัญชี','Thaimart · Facebook · Meta AI'],['flow','02','ตั้งค่าแต่ละเพจ','สินค้า · Preset · เทมเพลต'],['flow','03','เริ่ม Flow','ผลิตภาพ · โพสต์ · แปะลิงก์'],['dashboard','04','ติดตามผล','ดูคิวและผลงานทุกเพจ']];
 const cards=state.rows.map(r=>{const [text,color]=status(r);return button('tab:flow',pic(r)+'<span class="grow"><b>'+esc(name(r))+'</b><small class="blockline">'+r.schedule.times.length+' โพสต์ / วัน</small></span><span class="'+color+'">'+dot(color)+text+'</span>'+icon('ChevronRight'),'home-page')}).join('');
 return '<section class="hero affiliate-intro home-intro" aria-label="แนะนำ Thaimart Affiliate Auto"><div class="home-intro-main"><div class="hero-in"><span class="badge">Thaimart Affiliate Auto</span><h1>ทำโพสต์ Affiliate ด้วย AI<br><span class="home-accent">ดูแลหลายเพจในที่เดียว</span></h1><span class="home-tagline">ตั้งค่าเพจครั้งเดียว วางคิวโพสต์ได้ทุกวัน</span><p>กำหนดกฎสินค้า Thaimart เลือกเทมเพลต ให้ AI สร้างภาพและแคปชัน แล้วโพสต์พร้อมแปะลิงก์ Affiliate ใต้โพสต์ตามเวลาที่ตั้งไว้</p><div class="home-benefits"><span>'+icon('Check')+' แยกบัญชีได้ทุกเพจ</span><span>'+icon('Check')+' บันทึกตารางเป็น Preset</span></div><div class="line wrap">'+button('tab:'+(ready?'flow':'input'),icon('Plus')+(ready?' เริ่มตั้งค่าเพจ':' เริ่มเชื่อมบัญชี'),'hot')+button('tab:dashboard',icon('LayoutDashboard')+' ดู Dashboard')+'</div></div><div class="home-motion-preview" aria-label="ตัวอย่างเทมเพลตภาพนิ่ง">'+(looks||'<p role="status">กำลังดึงเทมเพลตจาก Server</p>')+'</div></div><div class="hero-steps">'+steps.map(([view,n,title,hint])=>button('tab:'+view,'<span class="num">'+n+'</span><b>'+title+'</b><small>'+hint+'</small>','')).join('')+'</div></section><section class="home-workspace"><div class="pair channels-head"><div><h2>เพจของฉัน</h2><small>'+state.rows.length+' เพจ · กำลังทำงาน '+state.rows.filter(r=>r.active&&!r.hold).length+' เพจ</small></div>'+button('tab:flow',icon('Workflow')+' จัดการ Flow')+'</div>'+(cards?'<div class="home-pages">'+cards+'</div>':'<div class="home-empty"><span class="symbol">'+icon('Workflow')+'</span><div><h3>เริ่มสร้าง Flow สำหรับเพจแรก</h3><small>เชื่อมบัญชี แล้วเพิ่ม Row เพื่อเลือกเพจ สินค้า และเวลาโพสต์</small></div>'+button('tab:'+(ready?'flow':'input'),ready?'เพิ่มเพจแรก':'เชื่อมบัญชีก่อนเริ่ม','hot')+'</div>')+'</section>';
}
function inputAccount(key){
 const rows=state.accounts.filter(a=>a.service===key);
 const selected=rows.find(a=>a.id===inputAccounts[key])||rows.find(a=>a.connected)||rows.at(-1);
 if(selected)inputAccounts[key]=selected.id;
 return selected;
}
function connectionStatus(a){
 if(a?.progress)return a.progress.startsWith('pages:')?'กำลังโหลดเพจ':'กำลังเชื่อมต่อ';
 return a?.connected?'เชื่อมแล้ว':'ยังไม่เชื่อม';
}
function accountOptionLabel(a){
 return (a.connected&&!a.progress?'✓ ':'')+(a.email||a.name)+' · '+connectionStatus(a);
}
function connectionText(a){
 if(a?.progress?.startsWith('pages:'))return 'กำลังโหลดเพจ พบแล้ว '+a.progress.slice(6)+' เพจ…';
 const progress={opening:'กำลังเปิด Chrome…',login:'รอเข้าสู่ระบบในแท็บ Thaimart โปรแกรมจะทำต่ออัตโนมัติ',checking:'กำลังตรวจบัญชีเดิม…'};
 if(a?.progress)return progress[a.progress]||'กำลังเชื่อมบัญชี…';
 if(a?.error)return a.error.includes('Target page')?'กรุณาเข้าสู่ระบบอีกครั้ง':a.error;
 return a?.pagesError||'';
}
function facebookPageSummary(account){
 if(!account)return '';
 const count=account.pages?.length||0;
 let note='เลือกเพจในแต่ละ Row ที่หน้า Flow';
 if(account.pagesUnresolved)note='กำลังตรวจรหัสเพจเพิ่มเติม '+account.pagesUnresolved+' รายการ';
 else if(account.pagesScanComplete===false)note='รายการอาจยังโหลดไม่ครบ กรุณาอัปเดตเพจอีกครั้ง';
 return '<div class="connection-pages-summary"><div class="pair"><span>'+icon('Workflow')+' <b>'+count+' เพจ</b></span>'+button('reloadPages:'+account.id,icon('RefreshCw')+' อัปเดตเพจ','bare',!!account.progress||!account.connected)+'</div><small>'+note+'</small></div>';
}
function connectionCard(key){
 const rows=state.accounts.filter(a=>a.service===key),selected=inputAccount(key);
 const tone=selected?.connected&&!selected.progress?'green':'orange';
 const hint={tm:'เลือกสินค้าและสร้างลิงก์ Affiliate',fb:'โพสต์ภาพและแปะลิงก์ใต้โพสต์',ai:'สร้างภาพสินค้าจากเทมเพลต'}[key];
 const detail=connectionText(selected);
 return '<section class="social-account-card connection-card '+(selected?.connected?'selected':'')+'" aria-label="บัญชี '+services[key]+'">'+
 '<div class="pair connection-card-head"><h3>'+services[key]+'</h3><span class="connection-state '+tone+'" role="status">'+dot(tone)+connectionStatus(selected)+'</span></div>'+
 '<small class="connection-hint">'+hint+'</small>'+
 '<label for="input-'+key+'">อีเมล / บัญชี '+services[key]+'</label><select id="input-'+key+'" data-input-account="'+key+'"><option value="" disabled '+(!selected?'selected':'')+'>เลือกบัญชี '+services[key]+'</option>'+
 rows.map(a=>opt(a.id,accountOptionLabel(a),selected?.id)).join('')+'</select>'+
 (key==='fb'?facebookPageSummary(selected):'')+
 (detail?'<small class="connection-detail orange" role="status">'+esc(detail)+'</small>':'')+
 '<div class="line connection-actions">'+
 (selected?button('connect:'+selected.id,selected.progress?'กำลังเชื่อมต่อ…':selected.connected?'เข้าสู่ระบบอีกครั้ง':'เข้าสู่ระบบ',selected.connected?'':'hot',!!selected.progress):'')+
 button('addAccount:'+key,icon('Plus')+' เพิ่มบัญชี')+'</div>'+
 '<div class="pair connection-card-foot"><small>'+(selected?.source?'จาก '+esc(selected.source):selected?'บัญชีในโปรแกรมนี้':'ยังไม่มีบัญชี')+'</small>'+
 (selected?button('deleteAccount:'+selected.id,icon('Trash2')+' ลบบัญชี','bare red'):'')+'</div></section>';
}
function inputView(){
 const ready=Object.keys(services).filter(key=>state.accounts.some(a=>a.service===key&&a.connected)).length;
 return '<div class="pair account-heading"><div><h2>เชื่อมต่อบัญชี</h2><small>เชื่อมบัญชีที่นี่ แล้วเลือกบัญชีและเพจในแต่ละ Row ที่หน้า Flow</small></div>'+
 (state.removedAccounts?.length?button('removedAccounts',icon('Trash2')+' บัญชีที่ลบ','bare'):'')+'</div>'+
 '<div class="affiliate-connections">'+Object.keys(services).map(connectionCard).join('')+'</div>'+
 '<div class="pair end connection-footer"><div class="line">'+button('tab:home','กลับหน้าแรก')+'<small>'+icon('CircleCheck')+' เชื่อมแล้ว '+ready+' จาก 3 บริการ</small></div>'+button('tab:flow','ถัดไป → ตั้งค่า Flow','hot')+'</div>';
}
function flowView(){
 const top=title('ตั้งค่า Flow','1 Row ต่อ 1 เพจ · เวลาไทย (UTC+7)',button('add',icon('Plus')+' เพิ่ม Row','hot'));
 if(!state.rows.length)return top+empty('ยังไม่มีเพจใน Flow','เพิ่ม Row เพื่อเลือกบัญชี สินค้า และตารางเวลาโพสต์',button('add',icon('Plus')+' เพิ่ม Row แรก','hot'));
 const columns=[
  ['order','#','#'],['profile','โปรไฟล์',icon('CircleUserRound')],['tm','Thaimart','TM'],['fb','Facebook','FB'],
  ['page','เพจ','เพจ'],['schedule','โพสต์/วัน',icon('Clock')],['rules','สินค้า',icon('ListFilter')],
  ['format','รูปแบบ',icon('Image')],['templates','เทมเพลต',icon('Images')],['styles','สไตล์','Aa'],
  ['results','ผลลัพธ์',icon('Eye')],['activity','กำลังทำอะไรอยู่',icon('Activity')],['play','Play',icon('Play')],['delete','ลบ',icon('Trash2')]
 ];
 const headers=columns.map(([key,label,short])=>
  '<th scope="col" data-field="'+key+'" aria-label="'+label+'" title="'+label+'"><span class="flow-label">'+label+'</span><span class="flow-short" aria-hidden="true">'+short+'</span></th>'
 ).join('');
 const labels={profile:'แก้รูปโปรไฟล์และชื่อ',tm:'เลือกบัญชี Thaimart',fb:'เลือกบัญชี Facebook',page:'เลือกเพจ Facebook',schedule:'จำนวนโพสต์ต่อวัน',rules:'กฎสินค้า',format:'รูปแบบโพสต์',templates:'เลือกเทมเพลต',styles:'เลือกสไตล์คำพาด',results:'ดูผลลัพธ์',activity:'กำลังทำอะไรอยู่',play:'เริ่มหรือพัก Flow',delete:'ลบ Row'};
 return top+'<div class="pair tools flow-tools"><label class="search">'+icon('Search')+'<input id="search" aria-label="ค้นหาเพจ" placeholder="ค้นหาเพจหรือบัญชี" value="'+esc(query)+'"></label><select id="filter" aria-label="กรองสถานะ">'+[['','ทุกสถานะ'],['active','กำลังทำงาน'],['paused','พักงาน'],['hold','รอคุณแก้ไข']].map(([v,n])=>opt(v,n,filter)).join('')+'</select><small id="count"></small></div><div class="scroll flow-scroll" role="region" aria-label="ตารางตั้งค่า Flow" tabindex="0"><table class="flow"><thead><tr>'+headers+'</tr></thead><tbody>'+state.rows.map((r,i)=>{
 const cell=(action,text,cls='',detail='')=>{
  const label=esc(labels[action]+(detail?': '+detail:'')+' · '+name(r));
  return '<td data-field="'+action+'"><button type="button" data-action="'+action+':'+esc(r.id)+'" class="cell '+cls+'" aria-label="'+label+'" title="'+label+'">'+text+'</button></td>';
 };
 const choice=(key,value,placeholder='เลือก')=>cell(key,'<span>'+esc(value||placeholder)+'</span>'+icon('ChevronDown'),value?'chosen':'',value||'ยังไม่เลือก');
 const [s,color]=status(r),resultCount=jobs(r).filter(t=>t.image).length;
 const style=r.custom?'เขียนเอง':r.styles.length>1?r.styles.length+' สไตล์':r.styles[0];
 const designs=rowDesigns(r),preview=thumb(designs.find(id=>design(id)));
 const template=preview?preview+(designs.length>1?'<span class="extra-count">+'+(designs.length-1)+'</span>':''):'<span>เลือก</span>'+icon('ChevronDown');
 return '<tr><td data-field="order"><span>'+String(i+1).padStart(2,'0')+'</span></td>'+cell('profile',pic(r)+'<span>'+esc(name(r))+'</span>','profile')+
 choice('tm',acct(r.tm)?.name)+choice('fb',acct(r.fb)?.name)+choice('page',page(r)?.name,'เลือกเพจ')+
 cell('schedule','<b>'+r.schedule.times.length+'</b>','',String(r.schedule.times.length))+
 cell('rules',icon('ListFilter')+'<span>'+((r.productRules||r.rule)?'ตั้งกฎ':'สุ่ม')+'</span>',(r.productRules||r.rule)?'chosen':'',(r.productRules?.terms||r.rule||(!r.productRules?'สุ่มจากสินค้า Affiliate':'')).slice(0,300))+
 cell('format',icon(rowFormat(r)==='video'?'Video':'Image')+'<span>'+formatCount(r)+'</span><span class="format-link-mark" aria-hidden="true">'+placementIcon(linkPlacement(r))+'</span>','',formatLabel(r)+' · ลิงก์ใน'+placementName(linkPlacement(r)))+
 cell('templates',template,'',designs.map(id=>design(id)?.name||'กำลังโหลดเทมเพลต').join(', ')||'ยังไม่เลือก')+
 (rowFormat(r)==='video'?'<td data-field="styles"><span title="ใช้สไตล์จากเทมเพลตวิดีโอ">ตามเทมเพลต</span></td>':
 cell('styles','<span>'+esc(style||'เลือก')+'</span>'+icon('ChevronDown'),style?'chosen':'',r.custom.slice(0,300)||r.styles.join(', ')||'ยังไม่เลือก'))+
 cell('results','<span>'+resultCount+'</span>','',String(resultCount))+cell('activity',dot(color)+'<span>'+esc(s)+'</span>',color,s)+cell('play',icon(r.active?'Pause':'Play'),'run')+
 cell('delete',icon('Trash2'),'trash')+'</tr>';
 }).join('')+'</tbody></table></div><div class="pair bottom flow-bottom">'+button('add',icon('Plus')+' เพิ่ม Row','bare orange')+'<small>กดจำนวนโพสต์เพื่อเลือกหรือบันทึก Preset · กดสถานะเพื่อติดตามการทำงาน</small></div>';
}
function filterRows(){
 let count=0;
 $$('.flow tbody tr').forEach((tr,i)=>{const r=state.rows[i],group=r.hold?'hold':r.active?'active':'paused';
 tr.hidden=![name(r),acct(r.tm)?.name,acct(r.fb)?.name].join(' ').toLowerCase().includes(query.toLowerCase())||(filter&&filter!==group);
 if(!tr.hidden)count++});
 if($('#count'))$('#count').textContent=count+' จาก '+state.rows.length+' เพจ';
}
function dashboard(){
 const today=new Date().toLocaleDateString('sv-SE',{timeZone:'Asia/Bangkok'});
 const tasks=state.tasks.filter(t=>t.at.startsWith(today)&&!t.test);
 const done=tasks.filter(t=>t.stage==='done'),waiting=tasks.filter(t=>!terminal(t)),holds=state.rows.filter(r=>r.hold);
 const top=title('ภาพรวมวันนี้',today+' · เวลาไทย',button('tab:flow','จัดการ Flow','hot'));
 if(!state.rows.length)return top+empty('ยังไม่มีข้อมูลการโพสต์','เพิ่มเพจและเริ่ม Flow เพื่อดูความคืบหน้า',button('tab:flow','ไปที่ Flow','hot'));
 const stats=[['เพจทั้งหมด',state.rows.length],['กำลังทำงาน',state.rows.filter(r=>r.active&&!r.hold).length],['เป้าโพสต์วันนี้',tasks.length],['แปะลิงก์แล้ว',done.length],['รอโพสต์',waiting.length],['รอคุณแก้ไข',holds.length]];
 const queue=waiting.slice().sort((a,b)=>a.at.localeCompare(b.at)).slice(0,4);
 const recent=state.tasks.filter(t=>t.image).slice(-6).reverse();
 return top+'<div class="block metrics">'+stats.map(([text,n])=>'<div><small>'+text+'</small><strong>'+n+'</strong></div>').join('')+'</div>'+
 holds.map(r=>'<div class="pair alert"><span>'+icon('TriangleAlert')+' '+esc(name(r))+' · '+status(r)[0]+'</span>'+button('activity:'+r.id,'เปิดแก้ไข')+'</div>').join('')+
 '<div class="split"><section class="block"><h2>โพสต์สำเร็จย้อนหลัง 7 วัน</h2><div class="chart">'+Array.from({length:7},(_,i)=>{
 const day=new Date();day.setDate(day.getDate()-6+i);const key=day.toLocaleDateString('sv-SE',{timeZone:'Asia/Bangkok'}),n=state.tasks.filter(t=>t.stage==='done'&&!t.test&&t.at.startsWith(key)).length;
 const max=Math.max(1,...state.tasks.filter(t=>t.stage==='done').map(t=>state.tasks.filter(x=>x.at.slice(0,10)===t.at.slice(0,10)&&x.stage==='done').length));
 return '<div><b>'+n+'</b><i style="height:'+Math.max(2,n/max*75)+'%"></i><small>'+(i===6?'วันนี้':key.slice(5))+'</small></div>';
 }).join('')+'</div></section><section class="block"><h2>คิวถัดไป</h2>'+queue.map(t=>button('task:'+t.id,'<time>'+at(t.at)+'</time><span class="grow">'+esc(t.product?.name||t.name||'รอค้นหาสินค้า')+'<small class="blockline">'+esc(state.rows.find(r=>r.id===t.row)?name(state.rows.find(r=>r.id===t.row)):t.name)+'</small></span><small>'+stage(t)+'</small>','queue')).join('')+(!queue.length?'<p>ยังไม่มีคิว</p>':'')+'</section></div>'+
 '<section class="block report"><h2>ความคืบหน้ารายเพจ</h2><div class="scroll"><table><thead><tr><th>เพจ</th><th>เป้าหมาย</th><th>แปะลิงก์แล้ว</th><th>ความคืบหน้า</th><th>สถานะ</th></tr></thead><tbody>'+
 state.rows.map(r=>{const all=tasks.filter(t=>t.row===r.id),n=all.filter(t=>t.stage==='done').length;return '<tr><td>'+button('results:'+r.id,pic(r)+esc(name(r)),'bare')+'</td><td>'+all.length+'</td><td class="green">'+n+'</td><td><progress max="'+(all.length||1)+'" value="'+n+'"></progress></td><td>'+button('activity:'+r.id,dot(status(r)[1])+status(r)[0],'bare')+'</td></tr>'}).join('')+'</tbody></table></div></section>'+
 (recent.length?'<h2>ผลงานล่าสุด</h2><div class="gallery">'+recent.map(t=>button('task:'+t.id,'<img src="'+t.image+'" alt="'+esc(t.product?.name)+'"><b>'+esc(t.product?.name)+'</b><small>'+stage(t)+'</small>','tile')).join('')+'</div>':'');
}
const stage=t=>({search:'ค้นหาสินค้า',creative:'คิดแคปชัน',render:'ผลิต'+renderMedia(t),publish:'รอโพสต์',comment:'รอแปะลิงก์',done:'โพสต์พร้อมลิงก์แล้ว',review:'ทดสอบพร้อมตรวจ',cancelled:'หยุดงานแล้ว'})[t.stage];
async function saveRow(value){await act('row',{id:current.id,value});modal.close();notify('บันทึกแล้ว')}
function field(label,id,value,type='text',extra=''){return '<label>'+label+'<input id="'+id+'" type="'+type+'" value="'+esc(value)+'" '+extra+'></label>'}
function scheduleView(){
 const s=draft.schedule;
 popup('จำนวนโพสต์และเวลา','<div class="stack"><label>เลือก Preset<select id="preset">'+opt('','กำหนดเอง',preset)+state.presets.map(p=>opt(p.id,p.name+' · '+p.times.length+' โพสต์',preset)).join('')+'</select></label><div class="line wrap">'+button('newPreset',icon('Bookmark')+' บันทึกเป็น Preset ใหม่')+(preset?button('updatePreset','อัปเดต Preset')+button('deletePreset',icon('Trash2')+' ลบ Preset','bare red'):'')+'</div><div id="presetEdit"></div><div class="fields">'+field('โพสต์ต่อวัน','qty',s.times.length,'number','min="1" max="1440" required')+field('ผลิตล่วงหน้า (นาที)','lead',s.lead,'number','min="0" max="1440" required')+'<label>สุ่มเวลา<select id="jitter">'+[0,5,10,15].map(n=>opt(n,n?'± '+n+' นาที':'ปิด',s.jitter)).join('')+'</select></label></div><div><div class="slot dim"><span>ลำดับ</span><span>เวลาโพสต์ (24 ชม.)</span><span>เริ่มผลิต</span></div><div id="times"></div></div><small>เวลาไทย · ยืนยันจะเปลี่ยนเฉพาะ Row นี้ · อัปเดต Preset จะใช้กับการเลือกครั้งถัดไป</small></div>',footer('saveSchedule','ยืนยัน'));
 timeFields();
}
// A native time field can switch to AM/PM with the browser locale.
const clockTime=/^(?:[01]\d|2[0-3]):[0-5]\d$/;
const twoDigits=n=>String(n).padStart(2,'0');
const timeOfDay=minutes=>twoDigits(Math.floor(minutes/60)%24)+':'+twoDigits(minutes%60);
function minutesOfDay(t){
 const [h,m]=t.split(':').map(Number);
 return h*60+m;
}
function startTime(t,lead){
 if(!clockTime.test(t))return '—';
 const v=minutesOfDay(t)-lead;
 return timeOfDay(v+1440)+(v<0?' · วันก่อน':'');
}
function timeFields(){
 $('#times').innerHTML=draft.schedule.times.map((t,i)=>
  '<div class="slot"><span>'+twoDigits(i+1)+'</span><div class="slot-time">'+
  '<input type="text" inputmode="numeric" autocomplete="off" pattern="'+clockTime.source+'" placeholder="00:00" data-time="'+i+'" value="'+esc(t)+'" aria-label="เวลาโพสต์ '+(i+1)+' (24 ชั่วโมง)" required>'+
  '<button type="button" data-action="clock" aria-expanded="false" aria-label="เลือกเวลาโพสต์ '+(i+1)+'" title="เลือกเวลาแบบ 24 ชั่วโมง">'+icon('Clock')+'</button></div>'+
  '<output>'+startTime(t,draft.schedule.lead)+'</output></div>'
 ).join('');
}
function updateTime(input){
 const value=input.value;
 if(/^\d{4}$/.test(value))input.value=value.slice(0,2)+':'+value.slice(2);
 input.setCustomValidity(clockTime.test(input.value)?'':'กรอกเวลาแบบ 24 ชั่วโมง ตั้งแต่ 00:00 ถึง 23:59');
 draft.schedule.times[input.dataset.time]=input.value;
 input.closest('.slot').querySelector('output').textContent=startTime(input.value,draft.schedule.lead);
}
function closeClock(){
 const picker=$('#timePicker');
 if(!picker)return;
 picker.closest('.slot').querySelector('[data-action="clock"]').setAttribute('aria-expanded','false');
 picker.remove();
}
function toggleClock(slot){
 const open=slot.querySelector('#timePicker'),trigger=slot.querySelector('[data-action="clock"]');
 closeClock();
 if(open)return trigger.focus();
 const time=slot.querySelector('input').value;
 const [hour,minute]=clockTime.test(time)?time.split(':'):['',''];
 const options=(count,chosen)=>Array.from({length:count},(_,n)=>opt(twoDigits(n),twoDigits(n),chosen)).join('');
 const picker=document.createElement('div');
 picker.id='timePicker';
 picker.innerHTML='<select aria-label="ชั่วโมง">'+(!hour?'<option disabled selected value="">ชม.</option>':'')+options(24,hour)+'</select> : '+
  '<select aria-label="นาที">'+(!minute?'<option disabled selected value="">นาที</option>':'')+options(60,minute)+'</select>'+button('closeClock','ปิด');
 slot.append(picker);
 trigger.setAttribute('aria-expanded','true');
 picker.querySelector('select').focus();
}
const productRuleDefaults=r=>({terms:'',avoid:'',min:null,max:null,rate:r.commission||0,payout:0,order:'payout',pick:'all',repeat:r.repeat??7,...(r.productRules||{})});
function productRulesFromFields(){
 const optional=id=>$(id).value===''?null:Number($(id).value);
 return {terms:$('#product-terms').value.trim(),avoid:$('#product-avoid').value.trim(),min:optional('#product-min'),max:optional('#product-max'),
  rate:Number($('#commission').value)||0,payout:Number($('#product-payout').value)||0,order:$('#product-order').value,pick:$('#product-pick').value,repeat:Number($('#repeat').value)};
}
function productRulesValid(report=false){
 const min=$('#product-min'),max=$('#product-max');
 const keywords=[...new Set($('#product-terms').value.replaceAll('，',',').split(',').map(term=>term.trim()).filter(Boolean))];
 $('#product-terms').setCustomValidity(keywords.length>8||keywords.some(term=>Array.from(term).length>160)?'ใส่คำค้นได้ไม่เกิน 8 คำ คำละไม่เกิน 160 ตัวอักษร':'');
 max.setCustomValidity(min.value!==''&&max.value!==''&&Number(min.value)>Number(max.value)?'ราคาสูงสุดต้องไม่น้อยกว่าราคาต่ำสุด':'');
 const inputs=$$('#productRulesForm input,#productRulesForm select'),valid=inputs.every(el=>el.checkValidity());
 if(report&&!valid)inputs.find(el=>!el.checkValidity()).reportValidity();
 return valid;
}
function productMoney(value){
 return typeof value==='number'&&Number.isFinite(value)?'฿'+value.toLocaleString('th-TH',{minimumFractionDigits:2,maximumFractionDigits:2}):'—';
}
function safeProductImage(value){
 try{
  const url=new URL(value);
  return url.protocol==='https:'&&url.hostname==='img-cdn.thaimart.com'&&!url.username&&!url.password&&(!url.port||url.port==='443')?url.href:'';
 }catch{return ''}
}
function productPreviewImage(item){
 const src=safeProductImage(item.image),label='รูปสินค้า '+(item.name||'');
 return '<div class="product-preview-media">'+(src?'<button type="button" class="product-image-button" data-action="productImage" data-src="'+esc(src)+'" data-name="'+esc(item.name||'สินค้า')+'" aria-label="ขยาย'+esc(label)+'"><img data-product-thumbnail src="'+esc(src)+'" alt="'+esc(label)+'" width="56" height="56" loading="lazy" referrerpolicy="no-referrer"></button>':'')+
  '<span class="product-preview-fallback" '+(src?'hidden':'')+'>'+icon('Image')+'<span>รูปสินค้าไม่พร้อม</span></span></div>';
}
function productImageView(src,label){
 if(!safeProductImage(src))return;
 let preview=$('#productImageDialog');
 if(!preview){
  preview=document.createElement('dialog');preview.id='productImageDialog';preview.className='product-image-dialog';
  preview.setAttribute('aria-labelledby','productImageTitle');preview.addEventListener('close',()=>preview.remove(),{once:true});$('#aff9').append(preview);
 }
 preview.innerHTML='<div class="pair modalHead"><h2 id="productImageTitle">'+esc(label)+'</h2>'+button('closeProductImage',icon('X'),'bare')+'</div><div class="product-image-content"><img src="'+esc(src)+'" alt="'+esc(label)+'" referrerpolicy="no-referrer"></div>';
 preview.showModal();
}
function productPreviewReason(item,rules,estimate=false){
 const valid=v=>typeof v==='number'&&Number.isFinite(v);
 if(typeof item.immutableReason==='string'&&item.immutableReason&&!item.immutableReason.startsWith('ไม่ตรงคำค้น'))return item.immutableReason;
 const priceLow=item.priceMin??item.price_min??item.price,priceHigh=item.priceMax??item.price_max??item.price;
 const rate=item.rate,payout=item.payoutMin??item.payout_min??item.payout;
 const words=rules.avoid.toLocaleLowerCase().split(/[,，]/).map(x=>x.trim()).filter(Boolean);
 if(words.some(word=>String(item.name||'').toLocaleLowerCase().includes(word)))return 'มีคำที่ไม่ต้องการ';
 if(!valid(priceLow)||!valid(priceHigh))return 'ยังยืนยันราคาสินค้าไม่ได้';
 if((rules.min!==null&&priceLow<rules.min)||(rules.max!==null&&priceHigh>rules.max))return 'ราคาอยู่นอกช่วง';
 if(!valid(rate))return 'ไม่มีข้อมูลค่าคอม';
 if(rate<rules.rate)return 'ค่าคอมต่ำกว่า '+rules.rate+'%';
 if(!valid(payout))return 'ยังยืนยันค่าคอมเป็นบาทไม่ได้';
 if(payout<rules.payout)return 'รับเพียง '+productMoney(payout);
 const topics=rules.terms.replaceAll('，',',').split(',').map(s=>s.trim()).filter(Boolean);
 if(topics.length&&!estimate){
  const audit=item.relevance;
  if(!audit||!Array.isArray(audit.terms))return 'ยังไม่ได้ตรวจว่าสินค้าตรงกับคำค้น';
  const normalized=values=>JSON.stringify([...new Set(values)].sort());
  if(normalized(audit.terms)!==normalized(topics))return 'รอตรวจความเกี่ยวข้องตามคำค้นใหม่';
  if(audit.matched!==true)return 'ไม่ตรงคำค้น · '+(audit.reason||'ยังยืนยันความเกี่ยวข้องไม่ได้');
 }
 if(valid(item.daysSinceLastUse))return item.daysSinceLastUse<rules.repeat?'ใช้ในเพจนี้เมื่อ '+Math.floor(item.daysSinceLastUse)+' วันก่อน':'';
 return rules.repeat>0&&/ซ้ำ|เคยใช้|recent|repeat|duplicate/i.test(String(item.reason||''))?item.reason:'';
}
function drawProductPreview(){
 if(!$('#productRulesForm'))return;
 const rules=productRulesFromFields(),valid=productRulesValid();
 $('[data-action="saveRules"]').disabled=!valid;
 const invalidInput=$$('#productRulesForm input,#productRulesForm select').find(el=>!el.validity.valid);
 $('#productRuleError').textContent=valid?'':invalidInput?.validationMessage||'ตรวจข้อมูลในช่องที่กรอก';
 $('#productRuleError').hidden=valid;
 const estimating=current.hold==='rules';
 const items=Array.isArray(productPreview.items)?productPreview.items:[],results=items.map(item=>({...item,localReason:productPreviewReason(item,rules,estimating)}));
 const accepted=results.filter(item=>!item.localReason),rejected=results.filter(item=>item.localReason);
 const rankKey={payout:'payout',rate:'rate',sold:'sold',low:'price',high:'price'}[rules.order];
 accepted.sort((a,b)=>{
  const av=a[rankKey],bv=b[rankKey],direction=rules.order==='low'?1:-1;
  return Number(av==null)-Number(bv==null)||((av||0)-(bv||0))*direction||
   (b.payout||0)-(a.payout||0)||(a.url<b.url?-1:a.url>b.url?1:0);
 });
 for(const [key,list] of [['pass',accepted],['reject',rejected]]){
  const b=$('[data-action="productPreview:'+key+'"]');
  b.textContent=(key==='pass'?(estimating?'ผ่านเบื้องต้น ':'ผ่านกฎ '):'ไม่ผ่าน ')+list.length;
  b.setAttribute('aria-pressed',String(productPreviewFilter===key));
 }
 const shown=productPreviewFilter==='pass'?accepted:rejected;
 const summary=productPreview.updatedAt?'ผลค้นหาล่าสุด · '+at(productPreview.updatedAt):'ผลค้นหาล่าสุด';
 $('#productPreviewSource').textContent=items.length?summary:'ข้อมูลจากบัญชี Thaimart ของ Row นี้';
 $('#productPreviewMessage').textContent=items.length?(estimating?'ประเมินจากผลเดิม '+items.length+' รายการ · ยังต้องตรวจคำค้นและราคาหน้าสินค้าอีกครั้ง':'ผลจากการค้นหาครั้งก่อน · รอบถัดไปจะใช้กฎที่บันทึกใหม่'):productPreview.message||'ผลคัดสินค้าจะปรากฏเมื่อระบบค้นหาครั้งแรก';
 $('#productPreviewItems').innerHTML=shown.length?'<div class="product-preview-row product-preview-head"><span>สินค้า</span><span>ราคา</span><span>คอม</span><span>รับต่อชิ้น</span></div>'+shown.map((item,i)=>{
  const mark=!estimating&&productPreviewFilter==='pass'?(rules.pick==='first'&&i===0?'เลือกก่อน':rules.pick==='all'||rules.pick==='top'&&i<3?'อยู่ในชุดสุ่ม':''):'';
  return '<div class="product-preview-row"><div class="product-preview-name">'+productPreviewImage(item)+'<span>'+esc(item.name||'สินค้า')+(mark?'<small class="orange">'+mark+'</small>':'')+'</span></div><span>'+productMoney(item.price)+'</span><span>'+(typeof item.rate==='number'?esc(item.rate)+'%':'—')+'</span><span class="green">'+productMoney(item.payout)+'</span>'+(item.localReason?'<small class="product-preview-reason">'+esc(item.localReason)+'</small>':'')+'</div>';
 }).join(''):'<p class="product-preview-empty">'+(items.length?(productPreviewFilter==='pass'?'ยังไม่มีสินค้าผ่านกฎที่ตั้งไว้':'ไม่มีสินค้าที่ถูกตัดออก'):'ยังไม่มีผลค้นหา')+'</p>';
}
async function readRulePreview(row){
 const params=new URLSearchParams({row:row.id});
 if(row.ruleHold)params.set('task',row.ruleHold.taskId);
 const response=await fetch('/api/product-preview?'+params);
 const data=await response.json();
 if(!response.ok)throw Error(data.error||'อ่านผลค้นหาล่าสุดไม่ได้');
 return data;
}
function heldTask(row){
 return jobs(row).find(t=>t.id===row.ruleHold?.taskId);
}
function ruleSuggestions(items,rules){
 const result=[];
 for(const field of ['min','rate','payout','max']){
  const threshold=rules[field];
  if(threshold==null)continue;
  const relaxed={...rules,[field]:field==='max'||field==='min'?null:0};
  const key={min:'price',max:'priceMax',rate:'rate',payout:'payout'}[field];
  const values=items.filter(i=>!productPreviewReason(i,relaxed,true)).map(i=>i[key]).filter(Number.isFinite);
  if(!values.length)continue;
  const value=field==='max'?Math.min(...values):Math.max(...values);
  if(field==='max'?value<=threshold:value>=threshold)continue;
  const label={min:'ราคาขั้นต่ำ',max:'ราคาสูงสุด',rate:'คอมขั้นต่ำ',payout:'คอมต่อชิ้น'}[field];
  const unit=field==='rate'?'%':' บาท';
  result.push({field,value,label,unit,diff:Number(Math.abs(threshold-value).toFixed(2))});
 }
 return result;
}
async function ruleAlert(row){
 shownRuleAlerts.add(row.ruleHold.token);
 const task=heldTask(row),rules=productRuleDefaults(task?.config||row);
 popup(icon('TriangleAlert')+' รอแก้กฎสินค้า','<div class="stack rule-alert"><b>'+esc(name(row))+'</b><div id="ruleSummary" role="status">กำลังอ่านผลค้นหา…</div><p class="orange">พักเฉพาะเพจนี้แล้ว ระบบจะไม่ค้นหาซ้ำจนกว่าคุณจะสั่งค้นหาใหม่</p></div>',
  button('close','ไว้ทีหลัง')+button('rules:'+row.id,icon('ListFilter')+' แก้กฎสินค้า','hot'));
 const summary=$('#ruleSummary');
 try{
  const data=await readRulePreview(row);
  if(!summary.isConnected)return;
  const items=data.items||[],counts=new Map();
  for(const item of items){
   const reason=String(item.reason||'ตรวจสอบไม่ได้').replace(/^หน้ารายละเอียดสินค้าไม่ผ่านกฎ · /,'').split(' · ')[0];
   counts.set(reason,(counts.get(reason)||0)+1);
  }
  const hint=ruleSuggestions(items,rules)[0];
  const fields=[['คำค้น',rules.terms||'ทุกสินค้า'],['คำที่ไม่ต้องการ',rules.avoid||'ไม่มี'],['ราคาขั้นต่ำ',rules.min==null?'ไม่จำกัด':rules.min+' บาท'],['ค่าคอมขั้นต่ำ',rules.rate+'%']];
  if(rules.max!=null)fields.push(['ราคาสูงสุด',rules.max+' บาท']);
  if(rules.payout)fields.push(['คอมต่อชิ้น',rules.payout+' บาท']);
  fields.push(['ไม่ซ้ำในเพจ',rules.repeat+' วัน']);
  summary.innerHTML='<h3>'+(items.length?'ไม่มีสินค้าผ่านกฎจาก '+items.length+' รายการ':data.noMatch?'ไม่พบสินค้าตามคำค้น':'ไม่พบสินค้าเข้าเกณฑ์')+'</h3>'+
   (data.updatedAt?'<small>ค้นหาล่าสุด '+taskDate(data.updatedAt)+' · '+at(data.updatedAt)+' น.</small>':'')+
   (hint?'<p>ลองปรับ'+hint.label+'เป็น <b>'+hint.value+hint.unit+'</b> ต่างจากเกณฑ์เดิม '+hint.diff+hint.unit+' อาจมีสินค้าผ่านเบื้องต้น</p>':items.length?'':'<p>ลองเปลี่ยนคำค้นให้กว้างขึ้น</p>')+
   '<div class="rule-facts">'+fields.map(([label,value])=>'<div><small>'+label+'</small><b>'+esc(value)+'</b></div>').join('')+'</div>'+
   (counts.size?'<details><summary>ดูเหตุผลที่คัดออก</summary>'+[...counts].sort((a,b)=>b[1]-a[1]).map(([reason,n])=>'<div class="pair"><span>'+esc(reason)+'</span><b>'+n+'</b></div>').join('')+'</details>':'');
 }catch(error){summary.textContent='อ่านผลค้นหาไม่ได้ · '+error.message}
}
async function rulesView(){
 const row=current,editDraft=draft,task=heldTask(row),s=productRuleDefaults(task?.config||row);
 draft.productRules=s;productPreview={items:[],message:'กำลังอ่านผลค้นหาล่าสุด…'};productPreviewFilter='pass';
 popup('ค้นหาสินค้า','<div class="stack" id="productRulesForm"><small class="product-source">'+icon('Search')+' Thaimart Affiliate</small><small>เว้นกฎสินค้าว่างได้ ระบบจะสุ่มจากสินค้า Affiliate ที่ผ่านการตรวจสอบ</small><div class="product-rule-fields product-rule-terms">'+
  field('คำค้น · หลายคำเลือกจากคำใดคำหนึ่ง คั่นด้วยจุลภาค','product-terms',s.terms,'text','maxlength="2000" placeholder="เว้นว่างเพื่อค้นหาทุกสินค้า"')+
  field('คำที่ไม่ต้องการ','product-avoid',s.avoid,'text','maxlength="2000" placeholder="เช่น อะไหล่, เครื่องสำอาง"')+'</div>'+
  '<div class="product-rule-fields product-rule-numbers">'+field('ราคาต่ำสุด (฿)','product-min',s.min,'number','min="0" step=".01" placeholder="ไม่จำกัด"')+field('ราคาสูงสุด (฿)','product-max',s.max,'number','min="0" step=".01" placeholder="ไม่จำกัด"')+field('คอมขั้นต่ำ (%)','commission',s.rate||'','number','min="0" max="100" step=".01" placeholder="ไม่จำกัด"')+field('คอมขั้นต่ำ (฿)','product-payout',s.payout||'','number','min="0" step=".01" placeholder="ไม่จำกัด"')+'</div>'+
  '<div class="product-rule-fields product-rule-options"><label>เรียงสินค้าที่ผ่านกฎ<select id="product-order">'+[['payout','ค่าคอมสูงสุด (฿)'],['rate','ค่าคอมสูงสุด (%)'],['sold','ขายดี'],['low','ราคาต่ำไปสูง'],['high','ราคาสูงไปต่ำ']].map(([id,label])=>opt(id,label,s.order)).join('')+'</select></label><label>เลือกต่อโพสต์<select id="product-pick">'+[['first','อันดับแรก'],['top','สุ่ม 3 อันดับแรก'],['all','สุ่มจากที่ผ่าน']].map(([id,label])=>opt(id,label,s.pick)).join('')+'</select></label>'+field('ไม่ซ้ำในเพจ (วัน)','repeat',s.repeat,'number','min="0" max="3650" step="1" required')+'</div>'+
  '<small id="productRuleError" role="alert" class="red" hidden></small><section class="product-results"><div class="pair product-results-head"><div><h3>ผลคัดสินค้า</h3><small id="productPreviewSource"></small></div><div class="product-result-tabs">'+button('productPreview:pass','ผ่านกฎ')+button('productPreview:reject','ไม่ผ่าน')+'</div></div><small id="productPreviewMessage" role="status"></small><div id="productPreviewItems" aria-live="polite"></div></section></div>',footer('saveRules','บันทึกกฎ'));
 modal.classList.add('product-rules-dialog');
 if(task){
  $('#modalTitle').textContent='แก้กฎสินค้า · '+name(row);
  $('[data-action="saveRules"]').textContent='บันทึกและค้นหาใหม่';
  $('.product-source').textContent=task.test&&!task.publish?'ค้นหาใหม่ในงานเดิม · ทดสอบโดยไม่โพสต์':task.test?'หากผ่านกฎ งานเดิมจะทำต่อและโพสต์จริง 1 ครั้ง':'หากผ่านกฎ ระบบจะกลับมาทำงานและโพสต์ตามตารางเดิม';
  $('.product-source').classList.add('orange');
 }
 drawProductPreview();
 try{
  const data=await readRulePreview(row);
  if(draft!==editDraft||!modal.open||!$('#productRulesForm'))return;
  if(task){
   const hints=ruleSuggestions(data.items||[],s);
   $('.product-rule-numbers').insertAdjacentHTML('afterend','<div class="line wrap">'+hints.map(h=>button('tryRule:'+h.field+':'+h.value,'ลอง'+h.label+' '+h.value+h.unit)).join('')+'</div>');
  }
  productPreview=data;drawProductPreview();
 }catch(error){
  if(draft!==editDraft||!modal.open||!$('#productRulesForm'))return;
  productPreview={items:[],message:'อ่านผลค้นหาล่าสุดไม่ได้ · '+error.message};drawProductPreview();
 }
}
function safeRenderedImage(task){
 return /^[a-f0-9]{32}$/.test(task?.id)&&task.image==='/media/'+task.id+'/image.png'?task.image:'';
}
/** ภาพครบ 4 ใบของงานชุด หรือ [] ถ้าไม่ใช่งานชุด/ยังไม่ครบ/ที่อยู่ภาพแปลก */
function taskImages(task){
 if(!safeRenderedImage(task)||!Array.isArray(task.images)||task.images.length!==4)return [];
 const expected=['','shot-2/','shot-3/','shot-4/'].map(part=>'/media/'+task.id+'/'+part+'image.png');
 return task.images.every((src,i)=>src===expected[i])?expected:[];
}
function taskPhotos(task){
 if(/^[a-f0-9]{32}$/.test(task?.id)&&task.video==='/media/'+task.id+'/clip.mp4')return '<video controls playsinline preload="metadata" style="max-width:100%" src="'+esc(task.video)+'"></video>';
 const images=taskImages(task);
 if(!images.length)return task.image?'<img src="'+esc(task.image)+'" alt="'+esc(task.product?.name)+'">':'';
 const names=task.templatePin?.albumScenes?['ปก','ภาพ 2','ภาพ 3','ภาพ 4']:['ปก','รายละเอียด','ใช้งานจริง','มุมกว้าง'];
 return '<div class="album-grid">'+images.map((src,i)=>'<figure><img src="'+src+'" alt="ภาพที่ '+(i+1)+' · '+esc(task.product?.name)+'"><figcaption>'+names[i]+'</figcaption></figure>').join('')+'</div>';
}
function centerStatus(){
 const c=catalog?.center||{};
 if(c.usingFallback)return 'คลัง Template กลาง: ยังไม่ได้ดึงเทมเพลตจาก Server'+(c.lastError?' · '+c.lastError:'');
 const at=c.lastSuccessAt?new Date(c.lastSuccessAt*1000).toLocaleString('th-TH'):'-';
 return 'คลัง Template กลาง: รุ่น '+c.releaseId+' · '+c.items+' รายการ · อัปเดตล่าสุด '+at+(c.lastError?' · ล่าสุดใช้ของเดิมต่อ: '+c.lastError:'');
}
function templatePreviewImage(template){
 try{
  const url=new URL(template.preview,location.href);
  return !url.username&&!url.password&&(url.protocol==='https:'||(url.origin===location.origin&&(url.pathname.startsWith('/assets/')||/^\/template-center\/preview\/tpl_[a-f0-9]{12}\.jpg$/.test(url.pathname))))?url.href:'';
 }catch{return ''}
}
function previewTaskTime(task){
 const timestamp=value=>{
  if(typeof value==='number'&&Number.isFinite(value))return value<1e12?value*1000:value;
  const parsed=typeof value==='string'?Date.parse(value):NaN;
  return Number.isFinite(parsed)?parsed:null;
 };
 const rendered=timestamp(task.renderedAt);
 return {known:rendered!==null,milliseconds:rendered??timestamp(task.at)??0};
}
function formatPreview(row){
 const recent=jobs(row).filter(t=>t.stage!=='cancelled').slice().reverse().sort((a,b)=>{
  const first=previewTaskTime(a),second=previewTaskTime(b);
  return Number(second.known)-Number(first.known)||second.milliseconds-first.milliseconds;
 });
 const rendered=recent.find(task=>safeRenderedImage(task));
 const selected=(draft.designs||[]).map(id=>design(id)).find(template=>template&&!isAlbum(template)&&templatePreviewImage(template));
 const product=recent.map(task=>task.product).find(item=>item&&safeProductImage(item.image));
 const choices=[
  rendered?{image:safeRenderedImage(rendered),caption:rendered.creative?.caption||'รอสร้างแคปชัน',headline:rendered.creative?.headline||'',affiliate:rendered.affiliate||'',source:'ผลงานล่าสุดของเพจ'}:null,
  selected?{image:templatePreviewImage(selected),caption:'ตัวอย่างแคปชันแนะนำสินค้าและประโยชน์ที่ได้จากการใช้งาน',headline:'',affiliate:'',source:'ภาพตัวอย่างเทมเพลต · '+selected.name}:null,
  product?{image:safeProductImage(product.image),caption:'รอสร้างแคปชันและภาพตามเทมเพลต',headline:'',affiliate:'',source:rendered?'ภาพสินค้าต้นฉบับ · ไม่สามารถโหลดภาพผลงานล่าสุด':'ภาพสินค้าต้นฉบับ · รอสร้างภาพตามเทมเพลต'}:null
 ].filter(Boolean);
 const seen=new Set(),images=choices.filter(choice=>{
  if(seen.has(choice.image))return false;
  seen.add(choice.image);return true;
 });
 return {...(images[0]||{image:'',caption:'ตัวอย่างแคปชันแนะนำสินค้าและประโยชน์ที่ได้จากการใช้งาน',headline:'',affiliate:'',source:'เลือกเทมเพลตเพื่อดูตัวอย่างภาพ'}),fallbacks:images.slice(1).map(({image,source})=>({image,source}))};
}
function nextFormatImage(image){
 const photo=image.closest('.format-photo');
 if(!photo||!$('#formatPreviewSource'))return;
 let choices=[];
 try{choices=JSON.parse(photo.dataset.fallbacks||'[]')}catch{}
 const next=Array.isArray(choices)?choices.shift():null;
 photo.dataset.fallbacks=JSON.stringify(Array.isArray(choices)?choices:[]);
 $('#formatPreviewSource').textContent=next?.source||'รูปตัวอย่างไม่พร้อม';
 photo.innerHTML=next?.image?'<img class="format-photo-image" src="'+esc(next.image)+'" alt="'+esc(next.source)+'" referrerpolicy="no-referrer">':icon('Image')+'<span>รูปตัวอย่างไม่พร้อม</span>';
}
/** ตัวอย่างชุดจากงานจริงล่าสุด · ยังไม่มีงานจริง = ปกจากภาพตัวอย่าง และเว้นภาพ 2-4 ไว้ ไม่ใช้ภาพปลอม */
function albumSample(row){
 const done=jobs(row).filter(t=>t.stage!=='cancelled'&&taskImages(t).length).sort((a,b)=>previewTaskTime(a).milliseconds-previewTaskTime(b).milliseconds).pop();
 const example=!done&&[...(draft.designs||[]).map(id=>design(id)),...catalog.templates].find(template=>isAlbum(template)&&templatePreviewImage(template));
 // ภาพตัวอย่างของแบบชุดมี 4 ช่องอยู่แล้ว: แสดงช่องละภาพ
 if(example)return {source:'ภาพตัวอย่างเทมเพลต · '+example.name,html:['0 0','100% 0','0 100%','100% 100%'].map((spot,i)=>'<span class="album-cell" role="img" aria-label="ตัวอย่างภาพที่ '+(i+1)+' ของ '+esc(example.name)+'" style="background-image:url(&quot;'+esc(templatePreviewImage(example))+'&quot;);background-position:'+spot+'"></span>').join('')};
 const images=done?taskImages(done):['','','',''];
 return {source:done?'ผลงานล่าสุดของเพจ':'ยังไม่มีเทมเพลตชุด 4 ภาพ',html:images.map((src,i)=>src?'<img src="'+esc(src)+'" alt="ภาพที่ '+(i+1)+'" referrerpolicy="no-referrer">':'<span>ภาพ '+(i+1)+'<small>สร้างตอนทำงานจริง</small></span>').join('')};
}
function formatView(){
 draft.linkPlacement=linkPlacement(draft);draft.formats=[rowFormat(draft)];
 const preview=formatPreview(current),album=albumSample(current),link=preview.affiliate||'app.thaimart.com/p/ตัวอย่าง';
 popup('รูปแบบโพสต์','<div class="stack"><section><h3>แบบโพสต์</h3><div class="format-placements">'+Object.keys(formatNames).map(value=>'<button type="button" class="format-placement format-kind" data-action="formatKind:'+value+'">'+icon(value==='video'?'Video':value==='album'?'Images':'Image')+'<span><b>'+formatNames[value]+'</b><small>'+(value==='video'?'แนวตั้ง 30 วินาที':value==='album'?'ภาพปก 1 + ภาพสินค้า 3':'ภาพปกพร้อมหัวข้อ')+'</small></span><span class="format-radio" aria-hidden="true"></span></button>').join('')+'</div><small id="formatNote" role="status"></small></section><section><h3>วางลิงก์ Affiliate ที่ไหน</h3><div class="format-placements">'+['comment','caption'].map(value=>'<button type="button" class="format-placement" data-action="linkPlacement:'+value+'" aria-pressed="'+(draft.linkPlacement===value)+'">'+placementIcon(value)+'<span><b>'+placementName(value)+'</b><small>'+(value==='comment'?'ใต้โพสต์ของเพจ':'ท้ายข้อความในโพสต์')+'</small></span><span class="format-radio" aria-hidden="true"></span></button>').join('')+'</div></section><section><h3>ตัวอย่างบน Facebook</h3><small id="formatPreviewSource">'+esc(preview.source)+'</small><small id="formatAlbumSource">'+esc(album.source)+'</small><div class="format-post"><div class="format-post-content"><div class="line">'+pic(current)+'<div><b>'+esc(name(current))+'</b><small class="blockline">เมื่อสักครู่ · สาธารณะ</small></div></div><p class="format-caption">'+esc(preview.caption)+'</p><small>เพจอาจได้รับค่าคอมมิชชันเมื่อซื้อผ่านลิงก์นี้</small><div class="format-example-link" id="formatCaptionLink">ดูสินค้า → '+esc(link)+'</div>'+(preview.headline?'<b class="format-headline">'+esc(preview.headline)+'</b>':'')+'<div id="formatVideo" hidden></div><div class="format-album" id="formatAlbum" hidden>'+album.html+'</div><div class="format-photo" data-fallbacks="'+esc(JSON.stringify(preview.fallbacks))+'">'+(preview.image?'<img class="format-photo-image" src="'+esc(preview.image)+'" alt="'+esc(preview.headline||preview.source)+'" referrerpolicy="no-referrer">':icon('Image')+'<span>เลือกเทมเพลตเพื่อดูตัวอย่างภาพ</span>')+'</div></div><div class="format-comment" id="formatCommentLink">'+pic(current)+'<div><b>'+esc(name(current))+'</b><div class="format-example-link">ดูสินค้า → '+esc(link)+'</div></div></div></div></section><small>ใช้กับงานใหม่ของ Row นี้</small></div>',footer('saveFormat','บันทึกรูปแบบ'));
 drawFormat();
}
function videoExampleUrl(key){
 if(/^tpl_[a-f0-9]{12}$/.test(key))return '/template-center/video/'+key+'.mp4';
 if(/^local-[a-z0-9-]+$/.test(key))return '/assets/'+key+'.mp4';
 return '';
}
function drawFormat(){
 $$('[data-action^="formatKind:"]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.action.split(':')[1]===rowFormat(draft))));
 const album=rowFormat(draft)==='album',video=rowFormat(draft)==='video';
 $('#formatNote').textContent=video?'วิดีโอแนวตั้ง 30 วิ · เลือกจากเทมเพลตวิดีโอ':album?'ใช้เวลาสร้างนานขึ้น ควรตั้งเวลาผลิตล่วงหน้าเพิ่ม · เลือกได้เฉพาะเทมเพลตชุด 4 ภาพ':'เลือกได้เฉพาะเทมเพลตภาพเดี่ยว';
 $('#formatAlbum').hidden=$('#formatAlbumSource').hidden=!album;
 const videoPreview=$('#formatVideo'), heading=$('.format-headline');
 if(heading)heading.hidden=video;
 videoPreview.hidden=!video;
 if(video&&!videoPreview.childNodes.length){
  const chosen=rowDesigns(draft).map(design).find(t=>t?.video&&videoExampleUrl(t.centralId||t.id));
  videoPreview.innerHTML=chosen?'<video controls playsinline preload="none" style="max-height:420px;max-width:100%" poster="'+
    esc(chosen.preview)+'" src="'+videoExampleUrl(chosen.centralId||chosen.id)+'"></video>':'<small>เลือกเทมเพลตวิดีโอเพื่อดูตัวอย่าง</small>';
 }
 if(!video)videoPreview.querySelector('video')?.pause();
 $('.format-photo').hidden=$('#formatPreviewSource').hidden=album||video;
 $$('[data-action^="linkPlacement:"]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.action.split(':')[1]===draft.linkPlacement)));
 $('#formatCaptionLink').hidden=draft.linkPlacement!=='caption';
 $('#formatCommentLink').hidden=draft.linkPlacement!=='comment';
}
function chooseAccounts(key){
 popup('เลือกบัญชี '+services[key],'<div class="stack">'+state.accounts.filter(a=>a.service===key&&a.connected).map(a=>button('selectAccount:'+a.id,esc(a.name)+(current[key]===a.id?icon('Check'):''),'choice')).join('')+button('tab:input','＋ เชื่อมบัญชีเพิ่มเติม')+'</div>');
 connection=key;
}
function edit(action,r){
 current=r;draft=structuredClone(r);preset='';photo=r.photo;
 if(r.hold==='rules'&&action==='rules')return rulesView();
 if(r.hold==='rules'&&action==='play')return ruleAlert(r);
 const busy=r.active||jobs(r).some(t=>t.running);
 if(busy&&!['results','activity','play','delete'].includes(action))return popup('พัก Flow ก่อนแก้ไข','<p>ให้ขั้นตอนปัจจุบันจบก่อนเปลี่ยนบัญชีหรือการตั้งค่า</p>',button('pause','พัก Flow','hot'));
 if(action==='profile')return popup('รูปโปรไฟล์และชื่อ','<div class="stack"><div class="line" id="profilePic">'+pic(r)+button('upload',icon('Upload')+' อัปรูป')+'<input id="photo" type="file" accept="image/jpeg,image/png,image/webp" hidden></div>'+field('ชื่อที่แสดง','name',name(r),'text','maxlength="80"')+button('syncProfile','ดึงชื่อและรูปจากเพจ','',!page(r))+'<small>ชื่อและรูปนี้ใช้แสดงในโปรแกรม</small></div>',footer('saveProfile'));
 if(['tm','fb','ai'].includes(action))return chooseAccounts(action);
 if(action==='page')return popup('เลือกเพจ Facebook','<div class="stack"><input id="pageSearch" placeholder="ค้นหาเพจ" aria-label="ค้นหาเพจ">'+(acct(r.fb)?.pages||[]).map(p=>button('selectPage:'+p.id,esc(p.name)+(p.id===r.page?icon('Check'):''),'choice pageChoice')).join('')+(!acct(r.fb)?'<p>เลือกบัญชี Facebook ก่อน</p>':'')+'</div>');
 if(action==='schedule')return scheduleView();
 if(action==='rules')return rulesView();
 if(action==='format')return formatView();
 if(action==='templates'){picker(action);return refreshPicker()}
 if(action==='styles')return picker(action);
 if(action==='results')return results(r);
 if(action==='activity')return activity(r);
 if(action==='play'){
  const pending=jobs(r).find(t=>t.test&&!terminal(t))||jobs(r).find(t=>!terminal(t)),busy=jobs(r).some(t=>t.running);
  const notice=state.runtimeMode==='settings'?'<p class="modal-notice is-error" role="alert">ขณะนี้เปิดเฉพาะหน้าตั้งค่า ยังเริ่มงานไม่ได้</p>':pending?'<p class="modal-notice">มีคิวเดิมที่ขั้น '+esc(stage(pending))+' การเริ่มใหม่จะหยุดคิวค้างและค้นสินค้าใหม่ เก็บประวัติและโพสต์ที่ส่งแล้วไว้'+(busy?' โดยรอขั้นตอนปัจจุบันจบก่อน':'')+'</p>':'';
  const previewLabel=rowFormat(r)==='video'?'ดูวิดีโอและแคปชัน':'ดูภาพและแคปชัน';
  launchRequestId=crypto.randomUUID();
  return popup('เริ่มงาน · '+esc(name(r)),'<div class="stack">'+notice+button('run',icon('Play')+' เริ่ม Flow ใหม่ · ตามตาราง','choice')+button('test',icon('Eye')+' เริ่มใหม่ทันที 1 ครั้ง · '+previewLabel,'choice')+button('testPublish',icon('Play')+' เริ่มใหม่ทันที 1 ครั้ง · โพสต์และแปะลิงก์จริง','choice')+(pending?button('resume',icon('Play')+' ทำงานเดิมต่อ · '+esc(stage(pending)),'choice',busy):'')+((r.active||busy)?button('pause','พัก Flow','choice'):'')+'<label>บัญชี Meta AI<select id="ai">'+opt('','เลือกบัญชี',r.ai)+state.accounts.filter(a=>a.service==='ai'&&a.connected).map(a=>opt(a.id,a.name,r.ai)).join('')+'</select></label></div>');
 }
 if(action==='delete')return act('challenge',{id:r.id}).then(({code})=>popup('ลบ Row · '+esc(name(r)),'<div class="stack"><p>ยกเลิกคิวที่เหลือ เก็บประวัติที่แปะลิงก์แล้ว</p>'+field('กรอกรหัส '+code+' เพื่อยืนยัน','code','','text','maxlength="4" inputmode="numeric" autocomplete="off" data-code="'+code+'"')+'</div>',button('close','ยกเลิก')+button('deleteConfirm','ยืนยันลบ Row','danger',true)));
}
/** คลังอาจซิงก์เสร็จหลังเปิดโปรแกรม: เปิดหน้าเลือกทันที แล้ววาดใหม่ถ้ารายการเปลี่ยน โดยคงสิ่งที่เลือกค้างไว้ */
async function refreshPicker(){
 const row=current?.id,showing=()=>modal.open&&current?.id===row&&$('.templates');
 await loadTemplates(showing);
 while(!catalog.templates.length&&showing()){
  await new Promise(done=>setTimeout(done,3000));
  await loadTemplates(showing);
 }
}
async function loadTemplates(showing){
 const key=()=>JSON.stringify([catalog.templates.map(t=>[t.id,t.revision]),!!catalog.center?.usingFallback]),before=key();
 try{catalog=await fetchJSON('/api/catalog')}catch{return}
 if(key()===before||!showing())return;
 draft.autoTemplates=$('#autoTemplates')?.checked??draft.autoTemplates;
 picker('templates');
}
function videoTemplateCard(x,tile){
 const label='ดูวิดีโอ '+esc(x.video.seconds)+' วิ';
 const preview='<button type="button" class="template-play" data-action="videoExample:'+esc(x.centralId||x.id)+'" title="'+label+'" aria-haspopup="dialog" aria-label="'+label+' · '+esc(x.name)+'">'+icon('Play')+'</button>';
 return '<div class="video-template-card">'+tile+'<div class="template-overlay">'+preview+'</div></div>';
}
function picker(key){
 const tpl=key==='templates',list=tpl?catalog.templates:catalog.styles,available=new Set(list.map(x=>tpl?x.id:x.name));
 const waiting=tpl&&!list.length;
 // คลังยังมาไม่ถึง: เก็บแบบที่เคยเลือกไว้ ไม่ตัดทิ้ง
 const selected=[...new Set(tpl?draft.designs:draft.styles)].filter(id=>waiting||available.has(id));
 if(tpl)draft.designs=selected;else draft.styles=selected;
 const bulk='<div class="picker-bulk">'+button('selectAll:'+key,'เลือกทั้งหมด')+button('clearSelection:'+key,'ล้างการเลือก','bare')+'</div>';
 const tile=(x,i)=>{const id=tpl?x.id:x.name,on=selected.includes(id);
 return '<button type="button" class="tile '+(on?'on':'')+'" data-action="toggle:'+key+':'+i+'" aria-pressed="'+on+'"><span class="tick">'+icon('Check')+'</span>'+(tpl?'<img src="'+esc(x.preview)+'" alt="'+esc(x.name)+'">':'')+'<b>'+esc(x.name)+'</b>'+(!tpl?'<small>'+esc(x.text)+'</small>':'')+'</button>'};
 popup(tpl?'เลือกเทมเพลต · '+formatLabel(draft):'เลือกสไตล์คำพาดหัวและแคปชัน','<div class="stack"><div class="picker-note"><small>ระบบจะสุ่มใช้ 1 แบบจากที่เลือกไว้สำหรับแต่ละโพสต์</small><small data-picker-count="'+key+'" role="status" aria-live="polite"></small></div><div class="'+(tpl?'templates':'styles')+'">'+(tpl?templateTiles(list,tile):list.map(tile).join(''))+'</div>'+(tpl&&catalog.center?'<label class="picker-auto"><input type="checkbox" id="autoTemplates" '+(draft.autoTemplates?'checked':'')+(catalog.center.usingFallback&&!draft.autoTemplates?' disabled':'')+'><span>มีแบบใหม่เมื่อไหร่ ให้เพจนี้สุ่มใช้เองเลย<small>'+(catalog.center.usingFallback?'เปิดได้หลังดึงเทมเพลตจาก Server สำเร็จ':'ถ้าไม่ติ๊ก ต้องเข้ามาเลือกแบบใหม่เอง')+'</small></span></label>':'')+(!tpl?'<label>เขียนเองแทนการสุ่ม<textarea id="custom" rows="2" maxlength="1200">'+esc(draft.custom)+'</textarea></label>':'')+'</div>',bulk+'<div class="picker-confirm">'+footer('savePicker:'+key,'ยืนยัน')+'</div>',true);
 updatePicker(key);
}
/** แบบที่แสดงในหน้าเลือก: เทมเพลตเฉพาะชนิดของ Row · สไตล์ทั้งหมด */
const pickerItems=key=>key==='templates'?catalog.templates.filter(t=>ofFormat(t,rowFormat(draft))):catalog.styles;
function templateTiles(list,tile){
 const shown=pickerItems('templates'),kind=formatLabel(draft);
 if(!shown.length)return '<p class="picker-waiting" role="status">'+icon('RefreshCw')+(catalog.center&&!catalog.center.usingFallback?' ยังไม่มีเทมเพลต'+kind+'ใน Server':' กำลังดึงเทมเพลตจาก Server')+(catalog.center?.lastError?'<small>'+esc(catalog.center.lastError)+'</small>':'')+'</p>';
 return '<h3 class="picker-group">'+kind+' <small>'+shown.length+' แบบ</small></h3>'+shown.map(x=>{
  const card=tile(x,list.indexOf(x));
  return x.video?videoTemplateCard(x,card):card;
 }).join('');
}
function updatePicker(key){
 const tpl=key==='templates',list=tpl?catalog.templates:catalog.styles,shown=pickerItems(key),selected=new Set(tpl?draft.designs:draft.styles);
 const count=shown.filter(x=>selected.has(tpl?x.id:x.name)).length;
 $('[data-picker-count="'+key+'"]').textContent='เลือกแล้ว '+count+' จาก '+shown.length+' แบบ';
 $('[data-action="selectAll:'+key+'"]').disabled=count===shown.length;
 $('[data-action="clearSelection:'+key+'"]').disabled=count===0;
 $('[data-action="savePicker:'+key+'"]').disabled=count===0&&(tpl||!$('#custom').value.trim());
 $$('[data-action^="toggle:'+key+':"]').forEach(tile=>{
  const item=list[Number(tile.dataset.action.split(':')[2])],on=selected.has(tpl?item.id:item.name);
  tile.classList.toggle('on',on);
  tile.setAttribute('aria-pressed',String(on));
 });
}
function results(r){
 const list=jobs(r).slice().reverse();
 popup('ผลลัพธ์ · '+esc(name(r)),'<div class="stack"><small>วันที่และเวลาโพสต์ตามเวลาไทย</small>'+(list.map(t=>button('task:'+t.id,(t.image?'<span class="result-thumb"><img src="'+t.image+'" width="58" height="58" alt="">'+(taskImages(t).length?'<b>4</b>':'')+'</span>':'')+'<span class="grow"><b>'+esc(t.product?.name||'รอค้นหาสินค้า')+'</b><small>'+taskWhen(t)+' · '+stage(t)+'</small></span>'+icon('ChevronRight'),'choice')).join('')||'<p>ยังไม่มีผลงาน</p>')+'</div>');
}
function taskView(t){
 const r=state.rows.find(r=>r.id===t.row),inCaption=linkPlacement(t.config)==='caption';
 const pageId=String(t.config?.page??r?.page??''),postUrl=safeFB(t.post_url);
 const pageUrl=/^\d+$/.test(pageId)?'https://www.facebook.com/profile.php?id='+pageId:'';
 const notice=t.error?'<p class="modal-notice is-error" role="alert">'+esc(t.error)+'</p>':!postUrl?'<p class="modal-notice" role="status">ยังไม่มีลิงก์โพสต์ที่ยืนยันแล้ว</p>':'';
 const affiliate='<div class="format-example-link">'+esc(t.affiliate||'รอสร้างลิงก์')+'</div>';
 const timing='<small class="task-timing">'+(t.test?'งานทดสอบเมื่อ ':'กำหนดโพสต์ ') + taskWhen(t)+' · เวลาไทย</small>';
 popup(stage(t),'<div class="stack">'+timing+notice+'<div class="post"><div class="line">'+pic(r||{})+'<b>'+esc(r?name(r):t.name)+'</b></div><p>'+esc(t.creative?.caption||'รอสร้างแคปชัน')+'</p>'+(inCaption?affiliate:'')+taskPhotos(t)+(!inCaption?'<div class="comment"><b>พิกัดสินค้า · Affiliate</b>'+affiliate+'</div>':'')+'</div><small>ลิงก์ใน'+placementName(inCaption?'caption':'comment')+'</small></div>');
 const external=(url,label)=>'<a class="task-external-link" href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+label+' '+icon('ExternalLink')+'</a>';
 {
  const foot=document.createElement('footer');
  foot.className='task-actions';
  foot.innerHTML=button(r?'results:'+r.id:'close',icon('ArrowLeft')+' ย้อนกลับ','bare task-back')+(pageUrl?external(pageUrl,'เปิดหน้าเพจ Facebook'):'')+(postUrl?external(postUrl,'เปิดโพสต์จริง'):'')+(!terminal(t)?button('cancelTask:'+t.id,'หยุดงานนี้','danger'):'');
  $('#modal').append(foot);
 }
}
function safeFB(s){
 if(typeof s!=='string'||!s.trim())return '';
 try{const u=new URL(s,'https://www.facebook.com');return u.protocol==='https:'&&!u.username&&!u.password&&['www.facebook.com','facebook.com','m.facebook.com'].includes(u.host)?u.href:''}catch{return ''}
}
function activity(r){
 if(r.hold==='rules')return ruleAlert(r);
 popup('กำลังทำอะไรอยู่',activityContent(r),r.hold==='template'?button('templates:'+r.id,'เลือกเทมเพลต','hot'):r.hold?button('reconnectHold','เปิดบริการ')+button('resume','ตรวจสอบและทำต่อ','hot'):button('results:'+r.id,'ดูผลลัพธ์'));
 activityRow=r.id;
}
function activityContent(r){
 const task=activityTask(r);
 const [label,color]=status(r,task);
 const retryScheduled=task&&!task.running&&!r.hold&&!r.waitingForRun&&canContinue(r,task)&&retryTime(task)>Date.now();
 const latest=task||jobs(r).at(-1);
 const detail=latest?'<p class="activity-task">'+(task?'ขั้นงาน':'งานล่าสุด')+' · '+esc(stage(latest))+(retryScheduled?' · '+(task.error?'ลองใหม่':'ตรวจอีกครั้ง')+' '+at(retryTime(task)):'')+'</p>':'';
 const events=r.events.map(e=>{
  const message=e.text.replace(/^กำลังแก้ไขอัตโนมัติ(?= · )/,'พบข้อผิดพลาด')
    .replace(/^สร้างภาพพร้อมโพสต์แล้ว$/,'ผลิตสื่อเสร็จแล้ว')
    .replace(/^โพสต์ภาพแล้ว กำลังแปะลิงก์$/,'โพสต์แล้ว · รอแปะลิงก์')
    .replace(/^โพสต์ภาพพร้อมลิงก์ Affiliate แล้ว$/,'โพสต์พร้อมลิงก์ Affiliate แล้ว');
  return '<li><time>'+at(e.at)+'</time><span>'+esc(message)+'</span></li>';
 }).join('');
 return '<div class="pair"><b>'+esc(name(r))+'</b><span class="'+color+'">'+esc(label)+'</span></div>'+detail+
  (events?'<ol aria-label="ประวัติการทำงาน">'+events+'</ol>':'')+
  (r.hold==='template'?'<p>เลือกเทมเพลตใหม่ แล้วกด Play อีกครั้ง</p>':r.hold?'<p>แก้ไขในหน้าบริการ แล้วกดตรวจสอบและทำต่อ</p>':'');
}
async function startJob(action){
 if(startPending)return;
 const rowId=current.id,ai=$('#ai')?.value,previousAi=current.ai;
 startPending=true;
 const controls=$$('#modal button,#modal select'),disabled=controls.map(el=>el.disabled);
 controls.forEach(el=>el.disabled=true);modal.setAttribute('aria-busy','true');
 notify('กำลังรับคำสั่งเริ่มงาน…');
 try{
  if(action!=='resume'&&ai!==undefined&&ai!==previousAi){
   await request({action:'row',id:rowId,value:{ai}});
   current.ai=ai;
  }
  const fresh=action!=='resume';
  const command={action:action==='run'||action==='resume'?action:'test',id:rowId,publish:action==='testPublish'};
  if(action==='resume'){
   const pending=jobs(current).find(t=>t.test&&!terminal(t))||jobs(current).find(t=>!terminal(t));
   if(pending?.test){command.action='test';command.publish=pending.publish===true}
   else if(pending)command.action='run';
  }
  if(fresh){launchRequestId=launchRequestId||crypto.randomUUID();command.fresh=true;command.requestId=launchRequestId}
  const result=await request(command);
  try{await refresh()}catch{
   notify('รับคำสั่งแล้ว แต่ยังโหลดสถานะล่าสุดไม่ได้ กรุณาปิดหน้าต่างนี้แล้วดูที่กำลังทำอะไรอยู่',true);
   return;
  }
  current=state.rows.find(r=>r.id===rowId);
  launchRequestId='';
  if(current)activity(current);
  notify(action==='resume'?'ทำงานเดิมต่อแล้ว':result.reused?'รับคำสั่งเริ่มใหม่นี้แล้ว กำลังติดตามงาน':'เริ่ม Flow ใหม่แล้ว กำลังติดตามงาน');
 }catch(error){notify(error.message,true)}
 finally{
  startPending=false;modal.removeAttribute('aria-busy');
  controls.forEach((el,i)=>{if(el.isConnected)el.disabled=disabled[i]});
 }
}
modal.addEventListener('cancel',event=>{if(startPending)event.preventDefault()});
document.addEventListener('click',async event=>{
 const el=event.target.closest('button[data-action]');if(!el||el.disabled)return;
 const [action,key,index]=el.dataset.action.split(':');
 try{
 if(action==='productImage')return productImageView(el.dataset.src,el.dataset.name);
 if(action==='closeProductImage'){const preview=$('#productImageDialog');preview.close();preview.remove();return}
 if(action==='close')return modal.close();
 if(action==='tab'){tab=key;location.hash=key;modal.close();return draw()}
 if(action==='reload')return location.reload();
 if(action==='updateAll')return updateAll(el);
 if(action==='installUpdate'){
  el.disabled=true;el.textContent='กำลังดาวน์โหลด…';
  try{showUpdating((await updateRequest('apply',10*60*1000)).version)}
  catch(error){notify(error.message,true);el.disabled=false;el.textContent='อัปเดตเลย'}
  return;
 }
 if(action==='syncCatalog'){const label=el.textContent;el.disabled=true;el.textContent='กำลังอัปเดต…';try{const r=await act('syncCatalog');catalog=await (await fetch('/api/catalog')).json();const c=r?.center||{};notify(c.ok?'อัปเดตเทมเพลตแล้ว':(c.busy?'กำลังอัปเดตเทมเพลตอยู่':'ใช้เทมเพลตเดิมต่อ: '+(c.message||'อัปเดตไม่สำเร็จ')),!c.ok&&!c.busy&&!r?.legacy?.ok)}finally{el.disabled=false;el.textContent=label}return}
 if(action==='settings')return popup('ตั้งค่าโปรแกรม','<div class="stack">'+'<p class="muted">'+esc(centerStatus())+'</p>'+button('syncCatalog','อัปเดตคลัง Template')+field('คลัง Template ของคุณเอง (HTTPS URL ไม่บังคับ)','template_url',state.settings.template_url,'url')+field('Codex thread สำรอง','thread',state.settings.thread)+'<small>เลือกแชทล่าสุดของ workspace อัตโนมัติทุกครั้งที่ส่งเรื่อง · ใช้ thread สำรองเมื่ออ่านแชทล่าสุดไม่ได้</small><p>โปรแกรมใช้เวลาไทย และต้องเปิดบริการกับเครื่องไว้เพื่อรันตามตาราง</p></div>',footer('saveSettings'));
 if(action==='saveSettings'){await act('settings',{value:{template_url:$('#template_url').value.trim(),thread:$('#thread').value.trim()}});modal.close();return}
 if(action==='deleteAccount'){
  const a=acct(key);
  return popup('ลบบัญชี '+services[a.service],'<p>ย้าย <b>'+esc(a.name)+'</b> ไปบัญชีที่ลบ และยกเลิกการเชื่อมต่อที่กำลังรออยู่</p><small>สามารถกู้คืนบัญชีนี้ได้ภายหลัง</small>',button('close','ยกเลิก')+button('confirmAccountDelete:'+a.id,'ลบบัญชี','danger'));
 }
 if(action==='confirmAccountDelete'){await act('deleteAccount',{id:key});modal.close();notify('ลบบัญชีออกจากรายการแล้ว');return}
 if(action==='removedAccounts'){
  return popup('บัญชีที่ลบ','<div class="stack">'+(state.removedAccounts||[]).map(a=>'<div class="pair"><div><b>'+esc(a.name)+'</b><small class="blockline">'+services[a.service]+'</small></div>'+button('restoreAccount:'+a.id,'กู้คืน')+'</div>').join('')+'</div>');
 }
 if(action==='restoreAccount'){await act('restoreAccount',{id:key});modal.close();notify('กู้คืนบัญชีแล้ว');return}
 if(action==='addAccount'){connection=key;return popup('เพิ่มบัญชี '+services[key],field('ชื่อบัญชี','accountName','','text','maxlength="80"'),footer('createAccount','เชื่อมต่อ'))}
 if(action==='createAccount'||action==='connect'||action==='reloadPages'){
  const a=action==='createAccount'?await act('account',{service:connection,name:$('#accountName').value}):acct(key);
  inputAccounts[a.service]=a.id;
  modal.close();
  await act(action==='reloadPages'?'reloadPages':'connect',{id:a.id});
  if(action==='reloadPages')return notify('กำลังโหลดรายชื่อเพจจาก Facebook');
  return notify(a.service==='tm'?'กลับไปแท็บ Thaimart โปรแกรมจะตรวจบัญชีและทำต่ออัตโนมัติ':'กรุณาเข้าสู่ระบบในหน้าต่างที่เปิด');
 }
 if(action==='add')return await act('add');
 if(action==='selectAccount')return await saveRow({[connection]:key,...(connection==='fb'?{page:''}:{})});
 if(action==='selectPage')return await saveRow({page:key});
 if(action==='syncProfile'){$('#name').value=page(current).name;photo='';notify('ใช้ชื่อและรูปเริ่มต้นจากเพจแล้ว');return}
 if(action==='upload')return $('#photo').click();
 if(action==='saveProfile')return await saveRow({name:$('#name').value.trim(),photo});
 if(action==='tryRule'){
  const input=$({min:'#product-min',max:'#product-max',rate:'#commission',payout:'#product-payout'}[key]);
  input.value=index;productPreviewFilter='pass';drawProductPreview();input.focus();return;
 }
 if(action==='saveRules'){
  if(!productRulesValid(true)||startPending)return;
  const productRules=productRulesFromFields();
  if(current.hold!=='rules')return await saveRow({productRules});
  const id=current.id;
  startPending=true;el.disabled=true;
  try{
   await request({action:'retryRules',id,ruleHold:current.ruleHold,productRules});
   modal.close();
   await refresh();
   notify('บันทึกกฎแล้ว · เริ่มค้นหาใหม่ในงานเดิม');
  }finally{startPending=false;el.disabled=false}
  return;
 }
 if(action==='productPreview'){productPreviewFilter=key;return drawProductPreview()}
 if(action==='linkPlacement'){draft.linkPlacement=key;return drawFormat()}
 if(action==='videoExample'&&videoExampleUrl(key)){
  const dialog=document.createElement('dialog');
  dialog.className='template-player';
  dialog.setAttribute('aria-label','วิดีโอตัวอย่าง');

  const toolbar=document.createElement('div');
  toolbar.className='template-player-toolbar';
  const close=document.createElement('button');
  close.type='button';
  close.autofocus=true;
  close.textContent='ปิดวิดีโอ';
  close.addEventListener('click',()=>dialog.close());
  toolbar.append(close);

  const video=document.createElement('video');
  video.controls=true;
  video.playsInline=true;
  video.autoplay=true;
  video.src=videoExampleUrl(key);
  dialog.append(toolbar,video);
  dialog.addEventListener('click',event=>{
   if(event.target!==dialog)return;
   const {left,right,top,bottom}=dialog.getBoundingClientRect();
   if(event.clientX<left||event.clientX>right||event.clientY<top||event.clientY>bottom)dialog.close();
  });
  dialog.addEventListener('close',()=>{
   video.pause();
   dialog.remove();
   el.focus();
  },{once:true});
  $('#aff9').append(dialog);
  dialog.showModal();
  return;
 }
 if(action==='formatKind'){draft.formats=[key];return drawFormat()}
 if(action==='saveFormat'){
  const changed=rowFormat(draft)!==rowFormat(current);
  // ชนิดที่ยังไม่เคยเลือก: แบบที่มีอยู่ตอนนี้ต้องให้ผู้ใช้เลือกเอง ไม่นับเป็นแบบใหม่ที่สุ่มใช้อัตโนมัติ
  const unseen=changed&&!draft.designs.some(id=>design(id)&&ofFormat(design(id),rowFormat(draft)))?pickerItems('templates').map(t=>t.id):[];
  await saveRow({linkPlacement:draft.linkPlacement,formats:draft.formats,seenTemplates:[...new Set([...(draft.seenTemplates||[]),...unseen])].slice(-1000)});
  const saved=state.rows.find(r=>r.id===current.id);
  // เปลี่ยนชนิดแล้วยังไม่มีเทมเพลตของชนิดนั้น: พาไปเลือกต่อเลย
  if(changed&&saved&&!rowDesigns(saved).length){notify('บันทึกแล้ว เลือกเทมเพลต'+formatLabel(saved)+'ต่อได้เลย');return edit('templates',saved)}
  return;
 }
 if(action==='clock'||action==='closeClock')return toggleClock(el.closest('.slot'));
 if((action==='saveSchedule'||action==='commitPreset')&&!$$('#qty,#lead,#times input').every(input=>input.reportValidity()))return;
 if(action==='saveSchedule')return await saveRow({schedule:draft.schedule});
 if(action==='newPreset'||action==='updatePreset'){
  const p=state.presets.find(p=>p.id===preset);
  $('#presetEdit').innerHTML='<div class="stack">'+field('ชื่อ Preset (เปลี่ยนชื่อได้)','presetName',action==='updatePreset'?p.name:'','text','maxlength="60"')+button('commitPreset:'+action,'บันทึก','hot')+'</div>';return;
 }
 if(action==='commitPreset'){
  const value={...structuredClone(draft.schedule),name:$('#presetName').value.trim(),...(key==='updatePreset'?{id:preset}:{})};
  await act('preset',{value});preset=state.presets.find(p=>p.name===value.name).id;notify('บันทึก Preset แล้ว');return scheduleView();
 }
 if(action==='deletePreset'){await act('deletePreset',{id:preset});preset='';return scheduleView()}
 if(action==='selectAll'||action==='clearSelection'){
  const tpl=key==='templates',names=pickerItems(key).map(x=>tpl?x.id:x.name);
  const values=action==='selectAll'?[...new Set(names)]:[];
  // แบบของอีกชนิดที่เคยเลือกไว้ไม่แสดงในหน้านี้ จึงไม่ล้างให้โดยไม่รู้ตัว
  if(tpl)draft.designs=[...draft.designs.filter(id=>!names.includes(id)),...values];else draft.styles=values;
  return updatePicker(key);
 }
 if(action==='toggle'){
  const list=key==='templates'?catalog.templates:catalog.styles,id=key==='templates'?list[Number(index)].id:list[Number(index)].name,values=key==='templates'?draft.designs:draft.styles;
  const i=values.indexOf(id);if(i<0)values.push(id);else values.splice(i,1);return updatePicker(key);
 }
 if(action==='savePicker'){
  if(key==='templates'&&!pickerItems(key).some(t=>draft.designs.includes(t.id)))throw Error('เลือกอย่างน้อย 1 เทมเพลต');
  if(key==='styles'&&!draft.styles.length&&!$('#custom').value.trim())throw Error('เลือกสไตล์หรือเขียนเอง');
  return await saveRow(key==='templates'?{designs:draft.designs,autoTemplates:!!$('#autoTemplates')?.checked,seenTemplates:[...new Set([...(draft.seenTemplates||[]),...pickerItems(key).map(t=>t.id)])].slice(-1000)}:{styles:draft.styles,custom:$('#custom').value.trim()});
 }
 if(action==='task')return taskView(state.tasks.find(t=>t.id===key));
 if(action==='cancelTask'){
  const task=state.tasks.find(t=>t.id===key);
  await act('cancelTask',{id:task.row,taskId:task.id});
  current=state.rows.find(r=>r.id===task.row);
  results(current);notify('หยุดงานนี้แล้ว เก็บประวัติและหลักฐานเดิมไว้ครบ');return;
 }
 if(action==='pause'){await act('pause',{id:current.id});modal.close();return}
 if(action==='run'||action==='test'||action==='testPublish'){
  return await startJob(action);
 }
 if(action==='resume')return await startJob(action);
 if(action==='reconnectHold'){
  popup('เลือกบัญชีที่ต้องแก้ไข','<div class="stack">'+['tm','fb','ai'].map(k=>button('connect:'+current[k],services[k]+' · '+esc(acct(current[k])?.name),'choice')).join('')+'</div>');return;
 }
 if(action==='deleteConfirm'){await act('delete',{id:current.id,code:$('#code').value});modal.close();return}
 return await edit(action,state.rows.find(r=>r.id===key));
 }catch(error){notify(error.message,true)}
});
document.addEventListener('error',event=>{
 const image=event.target;
 if(image.matches?.('.format-photo-image'))return nextFormatImage(image);
 if(!image.matches?.('img[data-product-thumbnail]'))return;
 image.closest('.product-image-button').hidden=true;
 image.closest('.product-preview-media').querySelector('.product-preview-fallback').hidden=false;
},true);
document.addEventListener('input',event=>{
 const el=event.target;
 if(el.closest('#productRulesForm')&&el.tagName==='INPUT')drawProductPreview();
 if(el.id==='custom')updatePicker('styles');
 if(el.id==='search'){query=el.value;filterRows()}
 if(el.id==='code')$('[data-action=deleteConfirm]').disabled=el.value!==el.dataset.code;
 if(el.id==='pageSearch')$$('.pageChoice').forEach(b=>b.hidden=!b.textContent.toLowerCase().includes(el.value.toLowerCase()));
 if(el.id==='qty'&&el.checkValidity()){
  const times=draft.schedule.times,n=el.valueAsNumber;
  while(times.length<n){
   let m=clockTime.test(times.at(-1))?minutesOfDay(times.at(-1))+120:540;
   while(times.includes(timeOfDay(m)))m++;
   times.push(timeOfDay(m));
  }
  times.length=n;timeFields();
 }
 if(el.id==='lead'&&el.checkValidity()){draft.schedule.lead=el.valueAsNumber;timeFields()}
 if(el.dataset.time!==undefined){closeClock();updateTime(el)}
});
document.addEventListener('change',async event=>{
 const el=event.target;
 if(el.closest('#productRulesForm')&&el.tagName==='SELECT')drawProductPreview();
 if(el.dataset.time!==undefined&&/^\d:\d{2}$/.test(el.value)){el.value='0'+el.value;updateTime(el)}
 if(el.matches('#timePicker select')){
  const [hour,minute]=$$('#timePicker select');
  if(!hour.value||!minute.value)return;
  const input=el.closest('.slot').querySelector('input');
  input.value=hour.value+':'+minute.value;
  updateTime(input);
 }
 if(el.dataset.inputAccount){inputAccounts[el.dataset.inputAccount]=el.value;draw()}
 if(el.id==='filter'){filter=el.value;filterRows()}
 if(el.id==='preset'){preset=el.value;const p=state.presets.find(p=>p.id===preset);if(p)draft.schedule={times:[...p.times],lead:p.lead,jitter:p.jitter};scheduleView()}
 if(el.id==='jitter')draft.schedule.jitter=Number(el.value);
 if(el.id==='photo'&&el.files[0]){
  const file=el.files[0];if(!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size>8*1024*1024)return notify('ใช้ JPG PNG WebP ไม่เกิน 8 MB');
  try{const image=await createImageBitmap(file);const canvas=document.createElement('canvas');canvas.width=canvas.height=128;canvas.getContext('2d').drawImage(image,0,0,128,128);image.close();photo=canvas.toDataURL('image/jpeg',.85);$('#profilePic .avatar').innerHTML='<img src="'+photo+'" alt="">'}catch{notify('อ่านรูปไม่ได้')}
 }
});
window.addEventListener('hashchange',()=>{tab=routeTab();draw()});
async function boot(){
 try{
  const res=await fetch('/api/catalog');catalog=await res.json();await refresh();
  watchUpdate();updateTimer=setInterval(watchUpdate,30*60*1000);
  poll=setInterval(async()=>{try{
   // เปิดครั้งแรกก่อนคลังซิงก์เสร็จ: รอบถัดไปจึงมีเทมเพลตให้หน้าแรกและ Flow
   if(!catalog.templates.length)await loadTemplates(()=>modal.open&&$('.templates'));
   await refresh(!modal.open&&!document.activeElement?.matches('input,select,textarea'));
   if(activityRow&&modal.open&&!startPending){
    const row=state.rows.find(r=>r.id===activityRow);
    if(row)activity(row);
   }
  }catch{notify('การเชื่อมต่อขาด กำลังรอเชื่อมใหม่',true)}},4000);
 }catch(error){$('main').innerHTML=empty('ยังเปิดบริการไม่สำเร็จ','เปิดโปรแกรมผ่านไฟล์ เปิด Thaimart Affiliate Auto.cmd',button('reload','ลองใหม่'));notify(error.message)}
}
boot();

