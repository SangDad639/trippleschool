'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const esc=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const icon=n=>icons[n]||'';
const button=(a,label,cls='',disabled=false)=>'<button type="button" data-action="'+a+'" class="'+cls+'" '+(disabled?'disabled':'')+'>'+label+'</button>';
const opt=(v,l,chosen)=>'<option value="'+esc(v)+'" '+(v===chosen?'selected':'')+'>'+esc(l)+'</option>';
const baseTabs=[['home','Link2','หน้าแรก',0],['phones','Smartphone','เชื่อมต่อมือถือ',1],['input','Plug','เชื่อมต่อบัญชี',2],['flow','Workflow','Flow อัตโนมัติ',5],['dashboard','LayoutDashboard','Dashboard',7]];
const allTabs=()=>[...baseTabs.map(([key,i,label,order])=>({key,icon:i,label,order})),...featureTabs].sort((a,b)=>a.order-b.order);
const routeTab=()=>allTabs().some(t=>t.key===location.hash.slice(1))?location.hash.slice(1):'home';
let state,catalog,token,tab=routeTab(),current,draft,preset='',filter='',query='',poll,timer,photo='',connection='';
let productPreview={items:[]},productPreviewFilter='pass';
let startPending=false,activityRow='',launchRequestId='';
const services={sp:'Shopee Affiliate',ai:'Meta AI',fb:'Facebook',yt:'YouTube',ph:'มือถือ Shopee'};
const required=['sp','ai'],destinations=['fb','yt','ph'];
const destName={fb:'Facebook Reels',yt:'YouTube Shorts',ph:'Shopee Video'};
const connectCap={sp:'connectSp',ai:'connectAi',fb:'connectFb',yt:'connectYt'},publishCap={fb:'publishFb',yt:'publishYt',ph:'publishPh'};
const cap=key=>state.capabilities?.[key]||{on:true,reason:'',note:''};
const firstOff=keys=>keys.map(cap).find(c=>!c.on)?.reason||'';
const publishBlock=r=>firstOff(['creative','render',...usedDests(r).map(k=>publishCap[k])]);
const inputAccounts={};
const modal=$('dialog');
const at=s=>new Date(s).toLocaleTimeString('th-TH',{hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZone:'Asia/Bangkok'});
const jobs=r=>state.tasks.filter(t=>t.row===r.id);
const terminal=t=>['done','partial','missed','review','cancelled','drafted'].includes(t.stage);
const acct=id=>state.accounts.find(a=>a.id===id);
const page=r=>acct(r.dest.fb.account)?.pages?.find(p=>p.id===r.dest.fb.page);
const svg=(cls,body)=>'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="'+cls+'" aria-hidden="true">'+body+'</svg>';
const destIcon=key=>svg('dest-icon',{fb:'<path d="M18 2h-3a5 5 0 0 0-5 5v3H7v4h3v8h4v-8h3l1-4h-4V7a1 1 0 0 1 1-1h3z"/>',yt:'<rect x="2" y="5" width="20" height="14" rx="4"/><path d="m10 9 5 3-5 3z"/>',ph:'<rect x="6" y="2" width="12" height="20" rx="2.5"/><path d="M11 18h2"/>'}[key]);
const usedDests=r=>destinations.filter(key=>r.dest[key].on);
const destReady=(r,key)=>{const d=r.dest[key],a=acct(d.account);return !!a?.connected&&(key!=='fb'||!!page(r))};
const phoneLive=id=>state.phones?.devices?.find(d=>d.id===id);
const destTarget=(r,key)=>key==='fb'?page(r)?.name:acct(r.dest[key].account)?.name;
const name=r=>r.name||page(r)?.name||'ชุดใหม่';
const pic=r=>{const p=r.photo||page(r)?.picture||'';const safe=/^data:image\/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$/.test(p)||/^https:\/\/(?:[a-z0-9-]+\.)*(?:fbcdn\.net|facebook\.com)\//i.test(p);return '<span class="avatar">'+(safe?'<img referrerpolicy="no-referrer" src="'+esc(p)+'" alt="">':icon('CircleUserRound'))+'</span>'};
const design=id=>catalog.templates.find(t=>t.id===id);
const thumb=id=>design(id)?'<img class="thumb" src="'+esc(design(id).preview)+'" alt="'+esc(design(id).name)+'">':'';
const dot=color=>'<i class="dot '+color+'"></i>';
const linkPlacement=(r,key='fb')=>r?.dest?.[key]?.link==='caption'?'caption':'comment';
const lengthName=v=>v==='auto'?'AI เลือก':v+' วินาที';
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
function title(text,sub,action=''){return '<div class="pair heading"><div><h1>'+text+'</h1><p>'+sub+'</p></div>'+action+'</div>'}
function empty(text,desc,action){return '<div class="block empty"><span class="symbol">'+icon('Workflow')+'</span><h2>'+text+'</h2><p>'+desc+'</p>'+action+'</div>'}
function popup(text,body,foot='',large=false){
  activityRow='';
  modal.className=large?'large':'';
  $('#modal').innerHTML='<div class="pair modalHead"><h2 id="modalTitle">'+text+'</h2>'+button('close',icon('X'),'bare')+'</div><div class="content">'+body+'</div>'+(foot?'<footer>'+foot+'</footer>':'');
  if(!modal.open)modal.showModal();
}
const footer=(a,label='บันทึก')=>button('close','ยกเลิก')+button(a,label,'hot');
function status(r){
 const held=jobs(r).flatMap(t=>taskEnded(t)?[]:Object.entries(t.legs||{})).find(([,l])=>l.state==='hold');
 if(held)return [destName[held[0]]+' · '+held[1].note,'red'];
 if(r.hold)return [{login:'เข้าสู่ระบบอีกครั้ง',captcha:'ยืนยันตัวตน Shopee',credit:'เติมเครดิต',phone:'ตรวจมือถือ',target:'เลือกเพจหรือช่องใหม่'}[r.hold]||'รอคุณแก้ไข','red'];
 const away=jobs(r).find(t=>!taskEnded(t)&&t.legs?.ph?.phoneWait&&t.intent!=='hold');
 if(away)return ['Shopee Video · รอมือถือ · ช่องทางอื่นทำต่อได้','orange'];
 const kept=jobs(r).find(t=>!taskEnded(t)&&t.intentNote);
 if(kept)return ['พักไว้ให้ตรวจ · งานจากรุ่นก่อน','dim'];
 const task=jobs(r).find(t=>t.running&&t.stage!=='cancelled')||jobs(r).find(t=>t.error&&t.stage!=='cancelled');
 if(task?.running)return [{search:'กำลังค้นหาสินค้า',creative:'กำลังเขียนบทและแคปชัน',render:'กำลังสร้างคลิป',publish:'กำลังโพสต์'}[task.stage],'blue'];
 if(task?.error)return ['กำลังแก้ไขอัตโนมัติ','purple'];
 const pending=jobs(r).find(t=>!taskEnded(t)&&(t.test||r.active));
 if(pending?.parked)return ['พักไว้ · '+pending.parked,'dim'];
 if(pending?.test)return ['รอทำงานต่อ · '+stage(pending),'blue'];
 if(r.active&&!cap('schedule').on)return ['เปิดตามตารางไว้จากรุ่นก่อน · รุ่นนี้ยังไม่เริ่มตามตาราง','dim'];
 return r.active?[r.schedule.auto?'รอรอบถัดไป · เกลี่ยเวลาอัตโนมัติ':'รอรอบถัดไป','green']:['พัก / ยังไม่เริ่ม','dim'];
}
function draw(){
  const scroll=$('.scroll')?.scrollLeft||0;
  const focusedFlowScroll=document.activeElement?.matches('.flow-scroll');
  const tabs=allTabs();
  $('nav').innerHTML=tabs.map(t=>button('tab:'+t.key,icon(t.icon)+t.label,tab===t.key?'active':'')).join('');
  $('nav').style.gridTemplateColumns='repeat('+tabs.length+',minmax(0,1fr))';
  $('nav .active')?.setAttribute('aria-current','page');
  $('main').innerHTML=(({home:homeView,phones:phonesView,input:inputView,flow:flowView,dashboard:dashboard})[tab]||featureTabs.find(t=>t.key===tab)?.view||homeView)();
  const banner={simulation:['simulation','โหมดจำลอง · บัญชี มือถือ และผลงานทั้งหมดเป็นของจำลอง ไม่แตะอุปกรณ์หรือบริการจริง'],development:['development','โหมดพัฒนา · ใช้บัญชีและมือถือจริง · สร้างคลิปและโพสต์จริงเฉพาะเมื่อคุณกด · ส่วนที่ขึ้น “ยังไม่เคยทดสอบกับของจริง” ยังไม่เคยลองกับบริการจริง']}[state.mode];
  if(banner)$('main').insertAdjacentHTML('afterbegin','<p class="mode-banner '+banner[0]+'" role="note">'+icon('TriangleAlert')+esc(banner[1])+'</p>');
  if(state.runtimeMode==='settings')$('main').insertAdjacentHTML('afterbegin','<div class="block" role="status"><small>เปิดเฉพาะหน้าตั้งค่า · คิวงานยังไม่เริ่มทำงาน</small></div>');
  if($('.scroll'))$('.scroll').scrollLeft=scroll;
  if(focusedFlowScroll)$('.flow-scroll')?.focus({preventScroll:true});
  if(tab==='flow')filterRows();
  phonesWatch();
  featureTabs.forEach(t=>t.watch?.());
}
function homeView(){
 const ready=required.every(key=>state.accounts.some(a=>a.service===key&&a.connected))&&destinations.some(key=>state.accounts.some(a=>a.service===key&&a.connected));
 const looks=catalog.templates.slice(1,4).map(t=>'<figure><img src="'+esc(t.preview)+'" alt="'+esc(t.name)+'" width="240" height="240"><figcaption>'+esc(t.name)+'</figcaption></figure>').join('');
 const steps=[['phones','01','เชื่อมต่อมือถือ','เสียบ USB · ตั้งชื่อเครื่อง'],['input','02','เชื่อมบัญชี','Shopee · Meta AI · ปลายทาง'],['flow','03','ตั้งค่า Flow','สินค้า · เวลา · แนวคลิป'],['dashboard','04','ติดตามผล','ดูผลแยกทุกปลายทาง']];
 const abilities=[['phoneScan','ตรวจมือถือที่เสียบ USB'],['search','ค้นหาสินค้า Shopee ตามกฎ'],['makeLink','สร้างลิงก์ Affiliate'],['render','สร้างคลิป'],['publishPh','โพสต์ Shopee Video'],['publishFb','โพสต์ Facebook Reels'],['publishYt','โพสต์ YouTube Shorts']];
 const readyNow='<section class="block home-now" aria-label="สิ่งที่รุ่นนี้ทำได้ตอนนี้"><h2>รุ่นนี้ทำอะไรได้แล้ว</h2><div class="home-ready">'+abilities.map(([k,t])=>'<span class="'+(cap(k).on?'green':'dim')+'">'+icon(cap(k).on?'CircleCheck':'CircleDashed')+'<span>'+t+(cap(k).on?'':' · <small>ยังไม่เปิดใช้</small>')+'</span></span>').join('')+'</div></section>';
 const cards=state.rows.map(r=>{const [text,color]=status(r);return button('tab:flow',pic(r)+'<span class="grow"><b>'+esc(name(r))+'</b><small class="blockline">'+r.schedule.times.length+' คลิป / วัน · '+(usedDests(r).map(k=>services[k]).join(', ')||'ยังไม่เลือกปลายทาง')+'</small></span><span class="'+color+'">'+dot(color)+text+'</span>'+icon('ChevronRight'),'home-page')}).join('');
 return '<section class="hero affiliate-intro home-intro" aria-label="แนะนำ Shopee Affiliate Auto"><div class="home-intro-main"><div class="hero-in"><span class="badge">Shopee Affiliate Auto</span><h1>ทำคลิป Shopee ด้วย AI<br><span class="home-accent">โพสต์ได้ถึง 3 ช่องทาง</span></h1><span class="home-tagline">ตั้งกฎครั้งเดียว วางคิวคลิปได้ทุกวัน</span><p>กำหนดกฎสินค้า Shopee ให้ AI เลือกสินค้า เขียนบท และสร้างคลิป แล้วโพสต์ลง Facebook, YouTube และ Shopee ผ่านมือถือตามเวลาที่ตั้งไว้</p><div class="home-benefits"><span>'+icon('Check')+' คลิปเดียวลงได้ 3 ช่องทาง</span><span>'+icon('Check')+' บันทึกตารางเป็น Preset</span></div><div class="line wrap">'+button('tab:'+(ready?'flow':'input'),icon('Plus')+(ready?' เริ่มตั้งค่าชุด':' เริ่มเชื่อมบัญชี'),'hot')+button('tab:dashboard',icon('LayoutDashboard')+' ดู Dashboard')+'</div></div><div class="home-motion-preview" aria-label="ตัวอย่างแนวคลิป">'+looks+'</div></div><div class="hero-steps">'+steps.map(([view,n,title,hint])=>button('tab:'+view,'<span class="num">'+n+'</span><b>'+title+'</b><small>'+hint+'</small>','')).join('')+'</div></section>'+readyNow+'<section class="home-workspace"><div class="pair channels-head"><div><h2>ชุดของฉัน</h2><small>'+state.rows.length+' ชุด · กำลังทำงาน '+state.rows.filter(r=>r.active&&!r.hold&&cap('schedule').on).length+' ชุด</small></div>'+button('tab:flow',icon('Workflow')+' จัดการ Flow')+'</div>'+(cards?'<div class="home-pages">'+cards+'</div>':'<div class="home-empty"><span class="symbol">'+icon('Workflow')+'</span><div><h3>เริ่มสร้าง Flow ชุดแรก</h3><small>เชื่อมบัญชี แล้วเพิ่ม Row เพื่อเลือกปลายทาง สินค้า และเวลาโพสต์</small></div>'+button('tab:'+(ready?'flow':'input'),ready?'เพิ่มชุดแรก':'เชื่อมบัญชีก่อนเริ่ม','hot')+'</div>')+'</section>';
}
function inputAccount(key){
 const rows=state.accounts.filter(a=>a.service===key);
 const selected=rows.find(a=>a.id===inputAccounts[key])||rows.find(a=>a.connected)||rows.at(-1);
 if(selected)inputAccounts[key]=selected.id;
 return selected;
}
function connectionStatus(a){
 if(a?.progress)return a.progress.startsWith('pages:')?'กำลังโหลดเพจ':a.progress==='checking'?'กำลังตรวจ':'กำลังเชื่อมต่อ';
 if(a?.standIn)return 'บัญชีจำลองเดิม';
 if(!a?.connected)return a?.checks?.signedIn?.ok===false?'หลุดจากระบบ':'ยังไม่เชื่อม';
 if(!a.fresh)return 'ยังไม่ได้ตรวจใหม่';
 const held=Object.entries(a.checks||{}).some(([k,c])=>k!=='signedIn'&&c.ok===false);
 return held?'ล็อกอินแล้ว · ยังใช้งานไม่ได้':'ล็อกอินแล้ว';
}
function accountOptionLabel(a){
 const who=a.accountName||a.email||a.name;
 return (a.connected&&a.fresh&&!a.progress?'✓ ':'')+who+(a.name&&a.name!==who?' ('+a.name+')':'')+' · '+connectionStatus(a);
}
function connectionText(a){
 if(a?.progress?.startsWith('pages:'))return 'กำลังโหลดเพจ พบแล้ว '+a.progress.slice(6)+' เพจ…';
 const progress={opening:'กำลังเปิด Chrome…',login:'รอเข้าสู่ระบบในหน้าต่าง Chrome โปรแกรมจะทำต่ออัตโนมัติ',checking:'กำลังตรวจบัญชี…'};
 if(a?.progress)return progress[a.progress]||'กำลังเชื่อมบัญชี…';
 const lastOk=a?.checkedAt?' · ตรวจสำเร็จล่าสุด '+new Date(a.checkedAt).toLocaleString('th-TH',{dateStyle:'short',timeStyle:'short',timeZone:'Asia/Bangkok'}):'';
 if(a?.error)return (a.error.includes('Target page')?'กรุณาเข้าสู่ระบบอีกครั้ง':a.error)+lastOk;
 return a?.pagesError||'';
}
function facebookPageSummary(account){
 if(!account)return '';
 const count=account.pages?.length||0;
 let note='เลือกเพจในแต่ละ Row ที่หน้า Flow';
 if(account.pagesUnresolved)note='กำลังตรวจรหัสเพจเพิ่มเติม '+account.pagesUnresolved+' รายการ';
 else if(account.pagesScanComplete===false)note='รายการอาจยังโหลดไม่ครบ กรุณาอัปเดตเพจอีกครั้ง';
 const gone=(account.pagesGone||[]).filter(p=>state.rows.some(r=>r.dest.fb.account===account.id&&r.dest.fb.page===p.id));
 const goneNote=gone.length?'<small class="orange" role="alert">'+icon('TriangleAlert')+' ไม่พบเพจ '+esc(gone.map(p=>p.name||p.id).join(', '))+' แล้ว · Row ที่ใช้เพจนี้จะไม่โพสต์ เลือกเพจใหม่ที่หน้า Flow</small>':'';
 return '<div class="connection-pages-summary"><div class="pair"><span>'+icon('Workflow')+' <b>'+count+' เพจ</b></span>'+button('reloadPages:'+account.id,icon('RefreshCw')+' อัปเดตเพจ','bare',!!account.progress||!account.connected)+'</div><small>'+note+'</small>'+goneNote+'</div>';
}
function connectionCard(key){
 const rows=state.accounts.filter(a=>a.service===key),selected=inputAccount(key);
 if(key==='ph')return phoneSummaryCard();
 const tone=selected?.connected&&selected.fresh&&!selected.progress?'green':'orange';
 const connectOff=cap(connectCap[key]);
 const uses={sp:capNote('search')+capNote('makeLink'),ai:capNote('render','สร้างคลิป'),fb:capNote('publishFb','โพสต์'),yt:capNote('publishYt','โพสต์')}[key];
 const hint={sp:'ค้นหาสินค้าและสร้างลิงก์สั้น Affiliate',ai:'สร้างคลิปสินค้าแนวตั้ง 9:16',fb:'ลง Reels ของเพจ พร้อมแปะลิงก์',yt:'ลง Shorts ของช่อง พร้อมแปะลิงก์',ph:'ลง Shopee Video พร้อมปักสินค้า'}[key];
 const stale=selected?.connected&&!selected.fresh&&!selected.progress?'ผลตรวจมาจากการเปิดโปรแกรมครั้งก่อน'+(selected.checkedAt?' ('+new Date(selected.checkedAt).toLocaleString('th-TH',{dateStyle:'short',timeStyle:'short',timeZone:'Asia/Bangkok'})+')':'')+' กดเข้าสู่ระบบอีกครั้งเพื่อตรวจใหม่':'';
 const detail=connectionText(selected)||stale;
 // Each part on its own: signed in, and what that sign-in can do. A pass from an earlier launch is not shown as a pass.
 const parts={sp:[['signedIn','เข้าสู่ระบบ'],['links','สร้างลิงก์ได้']],ai:[['signedIn','เข้าสู่ระบบ'],['make','สร้างคลิปได้']],fb:[['signedIn','เข้าสู่ระบบ'],['post','โพสต์ลงเพจได้']],yt:[['signedIn','เข้าสู่ระบบ'],['post','โพสต์ลงช่องได้']]}[key];
 const part=([k,label])=>{const c=selected.checks?.[k],known=c&&(c.ok===false||selected.fresh);const [i,t]=!known?['CircleDashed','dim']:c.ok?['CircleCheck','green']:['CircleX','red'];return '<li class="'+t+'">'+icon(i)+'<span><b>'+label+'</b><small>'+esc(!known?(c?'ผลจากการเปิดโปรแกรมครั้งก่อน · ยังไม่ได้ตรวจใหม่':'ยังไม่ได้ตรวจ'):c.ok?'ผ่าน · ตรวจเมื่อ '+(c.at?at(c.at)+' น.':''):c.reason)+'</small></span></li>'};
 const checks=selected&&!selected.standIn?'<ul class="phone-check-list" aria-label="ผลตรวจบัญชี">'+parts.map(part).join('')+'</ul>':'';
 const channel=key==='yt'&&selected?.channel?'<small class="connection-hint">ช่องที่โพสต์ · '+esc(selected.channel.name)+(selected.channels?.length>1?' · บัญชีนี้มี '+selected.channels.length+' ช่อง สลับช่องได้ใน YouTube':'')+'</small>':'';
 return '<section class="social-account-card connection-card '+(selected?.connected?'selected':'')+'" aria-label="บัญชี '+services[key]+'">'+
 '<div class="pair connection-card-head"><h3>'+services[key]+'</h3><span class="connection-state '+tone+'" role="status">'+dot(tone)+connectionStatus(selected)+'</span></div>'+
 '<small class="connection-hint">'+hint+'</small>'+
 '<label for="input-'+key+'">'+(key==='ph'?'มือถือ Android ที่เสียบสาย USB':key==='yt'?'ช่อง YouTube':'อีเมล / บัญชี '+services[key])+'</label><select id="input-'+key+'" data-input-account="'+key+'"><option value="" disabled '+(!selected?'selected':'')+'>'+(key==='ph'?'เลือกมือถือ':key==='yt'?'เลือกช่อง':'เลือกบัญชี '+services[key])+'</option>'+
 rows.map(a=>opt(a.id,accountOptionLabel(a),selected?.id)).join('')+'</select>'+
 (key==='fb'?facebookPageSummary(selected):key==='ph'?phoneSummary(selected):'')+channel+checks+
 (detail?'<small class="connection-detail orange" role="status">'+esc(detail)+'</small>':'')+uses+(connectOff.on?(connectOff.note?'<small class="connection-cap">'+esc(connectOff.note)+'</small>':''):capNote(connectCap[key]))+
 '<div class="line connection-actions">'+
 (selected?button('connect:'+selected.id,selected.progress?'กำลังเชื่อมต่อ…':selected.connected?'เข้าสู่ระบบอีกครั้ง':'เข้าสู่ระบบ',selected.connected&&selected.fresh?'':'hot',!!selected.progress||!connectOff.on):'')+
 button('addAccount:'+key,icon('Plus')+' เพิ่มบัญชี','',!connectOff.on)+'</div>'+
 '<div class="pair connection-card-foot"><small>'+(selected?.source?'จาก '+esc(selected.source)+' · เฉพาะโหมดพัฒนา':selected?'Chrome ของบัญชีนี้ในโปรแกรมนี้':'ยังไม่มีบัญชี')+'</small>'+
 (selected?button('deleteAccount:'+selected.id,icon('Trash2')+' ลบบัญชี','bare red'):'')+'</div></section>';
}
function inputView(){
 const linked=key=>state.accounts.some(a=>a.service===key&&a.connected&&(key==='ph'?a.serial:a.fresh));
 const need=required.filter(linked).length,dest=destinations.filter(linked).length;
 const group=(title,hint,keys)=>'<div class="connection-group"><h3>'+title+'</h3><small>'+hint+'</small></div><div class="affiliate-connections">'+keys.map(connectionCard).join('')+'</div>';
 return '<div class="pair account-heading"><div><h2>เชื่อมต่อบัญชี</h2><small>กดเข้าสู่ระบบ แล้วล็อกอินเองในหน้าต่าง Chrome ของบัญชีนั้น (โปรแกรมไม่เห็นรหัสผ่าน) จากนั้นเลือกบัญชีและปลายทางในแต่ละ Row ที่หน้า Flow</small></div>'+
 (state.removedAccounts?.length?button('removedAccounts',icon('Trash2')+' บัญชีที่ลบ','bare'):'')+'</div>'+
 group('ต้องเชื่อม','ใช้หาสินค้าและสร้างคลิป',required)+group('ปลายทาง','เชื่อมอย่างน้อย 1 ช่องทาง',destinations)+
 '<div class="pair end connection-footer"><div class="line">'+button('tab:home','กลับหน้าแรก')+'<small>'+icon('CircleCheck')+' ตรวจแล้วในรอบนี้ · ต้องเชื่อม '+need+' จาก 2 · ปลายทาง '+dest+' จาก 3</small></div>'+button('tab:flow','ถัดไป → ตั้งค่า Flow','hot')+'</div>';
}
function flowView(){
 const top=title('ตั้งค่า Flow','1 Row ต่อ 1 ชุดสินค้า · เวลาไทย (UTC+7)',button('add',icon('Plus')+' เพิ่ม Row','hot'));
 if(!state.rows.length)return top+empty('ยังไม่มีชุดใน Flow','เพิ่ม Row เพื่อเลือกปลายทาง สินค้า และตารางเวลาโพสต์',button('add',icon('Plus')+' เพิ่ม Row แรก','hot'));
 const columns=[
  ['order','#','#'],['profile','ชุด',icon('CircleUserRound')],['sp','Shopee','SP'],
  ['dest','ปลายทาง',icon('Upload')],['schedule','คลิป/วัน',icon('Clock')],['rules','สินค้า',icon('ListFilter')],
  ['format','คลิป',icon('Video')],['templates','แนวคลิป',icon('Images')],['styles','สไตล์','Aa'],
  ['results','ผลลัพธ์',icon('Eye')],['activity','กำลังทำอะไรอยู่',icon('Activity')],['play','Play',icon('Play')],['delete','ลบ',icon('Trash2')]
 ];
 const headers=columns.map(([key,label,short])=>
  '<th scope="col" data-field="'+key+'" aria-label="'+label+'" title="'+label+'"><span class="flow-label">'+label+'</span><span class="flow-short" aria-hidden="true">'+short+'</span></th>'
 ).join('');
 const labels={profile:'แก้รูปโปรไฟล์และชื่อ',sp:'เลือกบัญชี Shopee Affiliate',dest:'เลือกปลายทาง',schedule:'จำนวนคลิปต่อวัน',rules:'กฎสินค้า',format:'รูปแบบคลิป',templates:'เลือกแนวคลิป',styles:'เลือกสไตล์แคปชัน',results:'ดูผลลัพธ์',activity:'กำลังทำอะไรอยู่',play:'เริ่มหรือพัก Flow',delete:'ลบ Row'};
 return top+'<div class="pair tools flow-tools"><label class="search">'+icon('Search')+'<input id="search" aria-label="ค้นหาชุด" placeholder="ค้นหาชุดหรือเพจ" value="'+esc(query)+'"></label><select id="filter" aria-label="กรองสถานะ">'+[['','ทุกสถานะ'],['active','กำลังทำงาน'],['paused','พักงาน'],['hold','รอคุณแก้ไข']].map(([v,n])=>opt(v,n,filter)).join('')+'</select><small id="count"></small></div><div class="scroll flow-scroll" role="region" aria-label="ตารางตั้งค่า Flow" tabindex="0"><table class="flow"><thead><tr>'+headers+'</tr></thead><tbody>'+state.rows.map((r,i)=>{
 const cell=(action,text,cls='',detail='')=>{
  const label=esc(labels[action]+(detail?': '+detail:'')+' · '+name(r));
  return '<td data-field="'+action+'"><button type="button" data-action="'+action+':'+esc(r.id)+'" class="cell '+cls+'" aria-label="'+label+'" title="'+label+'">'+text+'</button></td>';
 };
 const choice=(key,value,placeholder='เลือก')=>cell(key,'<span>'+esc(value||placeholder)+'</span>'+icon('ChevronDown'),value?'chosen':'',value||'ยังไม่เลือก');
 const [s,color]=status(r),resultCount=jobs(r).filter(t=>t.image).length,used=usedDests(r);
 const style=r.custom?'เขียนเอง':r.styles.length>1?r.styles.length+' สไตล์':r.styles[0];
 const preview=thumb(r.designs[0]);
 const template=preview?preview+(r.designs.length>1?'<span class="extra-count">+'+(r.designs.length-1)+'</span>':''):'<span>เลือก</span>'+icon('ChevronDown');
 return '<tr><td data-field="order"><span>'+String(i+1).padStart(2,'0')+'</span></td>'+cell('profile',pic(r)+'<span>'+esc(name(r))+'</span>','profile')+
 choice('sp',acct(r.sp)?.name)+
 cell('dest',destinations.map(key=>'<i class="dest '+(!r.dest[key].on?'':destReady(r,key)?'on':'warn')+'">'+destIcon(key)+'</i>').join(''),'dests',used.map(key=>destName[key]+' '+(destTarget(r,key)||'ยังไม่เลือก')).join(', ')||'ยังไม่เลือก')+
 cell('schedule','<b>'+r.schedule.times.length+'</b>','',String(r.schedule.times.length))+
 cell('rules',icon('ListFilter')+'<span>'+((r.productRules||r.rule)?'ตั้งกฎ':'+ กฎ')+'</span>',(r.productRules||r.rule)?'chosen':'',(r.productRules?.terms||r.rule||'').slice(0,300))+
 cell('format',icon('Video')+'<span>'+lengthName(r.length)+'</span>','','คลิปแนวตั้ง 9:16 · '+lengthName(r.length))+
 cell('templates',template,'',r.designs.map(id=>design(id)?.name||id).join(', ')||'ยังไม่เลือก')+
 cell('styles','<span>'+esc(style||'เลือก')+'</span>'+icon('ChevronDown'),style?'chosen':'',r.custom.slice(0,300)||r.styles.join(', ')||'ยังไม่เลือก')+
 cell('results','<span>'+resultCount+'</span>','',String(resultCount))+cell('activity',dot(color)+'<span>'+esc(s)+'</span>',color,s)+cell('play',icon(r.active?'Pause':'Play'),'run')+
 cell('delete',icon('Trash2'),'trash')+'</tr>';
 }).join('')+'</tbody></table></div><div class="pair bottom flow-bottom">'+button('add',icon('Plus')+' เพิ่ม Row','bare orange')+'<small>กดจำนวนคลิปเพื่อเลือกหรือบันทึก Preset · กดสถานะเพื่อติดตามการทำงาน</small></div>';
}
function filterRows(){
 let count=0;
 $$('.flow tbody tr').forEach((tr,i)=>{const r=state.rows[i],group=status(r)[1]==='red'?'hold':r.active?'active':'paused';
 tr.hidden=![name(r),acct(r.sp)?.name,...usedDests(r).map(key=>destTarget(r,key))].join(' ').toLowerCase().includes(query.toLowerCase())||(filter&&filter!==group);
 if(!tr.hidden)count++});
 if($('#count'))$('#count').textContent=count+' จาก '+state.rows.length+' ชุด';
}
function dashboard(){
 const today=new Date().toLocaleDateString('sv-SE',{timeZone:'Asia/Bangkok'});
 const tasks=state.tasks.filter(t=>t.at.startsWith(today)&&!t.test);
 const done=tasks.filter(t=>t.stage==='done'),waiting=tasks.filter(t=>!taskEnded(t)),holds=state.rows.filter(r=>status(r)[1]==='red');
 const top=title('ภาพรวมวันนี้',today+' · เวลาไทย','<span class="line">'+button('tab:queue','คิวโพสต์')+button('tab:flow','จัดการ Flow','hot')+'</span>');
 if(!state.rows.length&&!tasks.length)return top+empty('ยังไม่มีข้อมูลการโพสต์','เพิ่มชุดและเริ่ม Flow หรือเพิ่มคลิปที่หน้าคิวโพสต์',button('tab:flow','ไปที่ Flow','hot'));
 const kept=state.tasks.filter(t=>t.stage==='publish'&&t.intent==='hold').length,drafts=tasks.filter(t=>Object.values(t.legs||{}).some(l=>l.state==='draft')).length;
 const stats=[['ชุดที่ทำงาน',state.rows.filter(r=>r.active&&cap('schedule').on).length+' / '+state.rows.length],['คลิปวันนี้',tasks.length],...destinations.map(key=>[destName[key],tasks.filter(t=>t.legs?.[key]?.state==='done').length+' / '+tasks.filter(t=>t.legs?.[key]).length]),['แบบร่างวันนี้',drafts],['เก็บไว้รอโพสต์',kept],['รอคุณแก้ไข',holds.length]];
 const queue=waiting.slice().sort((a,b)=>a.at.localeCompare(b.at)).slice(0,4);
 const recent=state.tasks.filter(t=>t.image).slice(-6).reverse();
 return top+'<div class="block metrics">'+stats.map(([text,n])=>'<div><small>'+text+'</small><strong>'+n+'</strong></div>').join('')+'</div>'+
 holds.map(r=>'<div class="pair alert"><span>'+icon('TriangleAlert')+' '+esc(name(r))+' · '+status(r)[0]+'</span>'+button('activity:'+r.id,'เปิดแก้ไข')+'</div>').join('')+
 '<div class="split"><section class="block"><h2>คลิปที่โพสต์ครบ ย้อนหลัง 7 วัน</h2><div class="chart">'+Array.from({length:7},(_,i)=>{
 const day=new Date();day.setDate(day.getDate()-6+i);const key=day.toLocaleDateString('sv-SE',{timeZone:'Asia/Bangkok'}),n=state.tasks.filter(t=>t.stage==='done'&&!t.test&&t.at.startsWith(key)).length;
 const max=Math.max(1,...state.tasks.filter(t=>t.stage==='done').map(t=>state.tasks.filter(x=>x.at.slice(0,10)===t.at.slice(0,10)&&x.stage==='done').length));
 return '<div><b>'+n+'</b><i style="height:'+Math.max(2,n/max*75)+'%"></i><small>'+(i===6?'วันนี้':key.slice(5))+'</small></div>';
 }).join('')+'</div></section><section class="block"><h2>คิวถัดไป</h2>'+queue.map(t=>button('task:'+t.id,'<time>'+at(t.at)+'</time><span class="grow">'+esc(t.product?.name||t.name||'รอค้นหาสินค้า')+'<small class="blockline">'+esc(state.rows.find(r=>r.id===t.row)?name(state.rows.find(r=>r.id===t.row)):t.name)+'</small></span><small>'+stage(t)+'</small>','queue')).join('')+(!queue.length?'<p>ยังไม่มีคิว</p>':'')+'</section></div>'+
 '<section class="block report"><h2>ความคืบหน้ารายชุด</h2><div class="scroll"><table><thead><tr><th>ชุด</th><th>คลิปวันนี้</th><th>Facebook</th><th>YouTube</th><th>Shopee</th><th>ความคืบหน้า</th><th>สถานะ</th></tr></thead><tbody>'+
 state.rows.map(r=>{const all=tasks.filter(t=>t.row===r.id),n=all.filter(t=>t.stage==='done').length;return '<tr><td>'+button('results:'+r.id,pic(r)+esc(name(r)),'bare')+'</td><td>'+all.length+'</td>'+destinations.map(key=>'<td>'+(r.dest[key].on?all.filter(t=>t.legs?.[key]?.state==='done').length+' / '+all.length:'—')+'</td>').join('')+'<td><progress max="'+(all.length||1)+'" value="'+n+'"></progress></td><td>'+button('activity:'+r.id,dot(status(r)[1])+status(r)[0],'bare')+'</td></tr>'}).join('')+'</tbody></table></div></section>'+
 (recent.length?'<h2>ผลงานล่าสุด</h2><div class="gallery">'+recent.map(t=>button('task:'+t.id,'<img src="'+t.image+'" alt="'+esc(t.product?.name)+'"><b>'+esc(t.product?.name)+'</b><small>'+stage(t)+'</small>','tile')).join('')+'</div>':'');
}
const stage=t=>t.stage==='publish'&&t.intent==='hold'?'เก็บไว้รอโพสต์':t.stage==='publish'&&t.intent==='draft'?'รอบันทึกแบบร่าง':({search:'ค้นหาสินค้า',creative:'เขียนบทและแคปชัน',render:'สร้างคลิป',publish:'รอโพสต์',done:'โพสต์ครบแล้ว',partial:'โพสต์ได้บางช่องทาง',missed:'ข้าม · เลยเวลาเกิน 2 ชม.',review:'ทดสอบพร้อมตรวจ',cancelled:'หยุดงานแล้ว',drafted:'บันทึกแบบร่างแล้ว · ยังไม่โพสต์'})[t.stage];
const legText=leg=>leg.phoneWait&&!['done','draft','failed','missed'].includes(leg.state)?'รอมือถือ':({wait:'รอเวลาโพสต์',publish:'กำลังส่ง',comment:'โพสต์แล้ว · กำลังแปะลิงก์',done:'สำเร็จ',retry:'กำลังลองใหม่',hold:'รอคุณแก้ไข',failed:'ไม่สำเร็จ',missed:'ข้าม · เลยเวลา',draft:'แบบร่าง · ยังไม่โพสต์'})[leg.state];
async function saveRow(value){await act('row',{id:current.id,value});modal.close();notify('บันทึกแล้ว')}
function field(label,id,value,type='text',extra=''){return '<label>'+label+'<input id="'+id+'" type="'+type+'" value="'+esc(value)+'" '+extra+'></label>'}
function scheduleView(){
 const s=draft.schedule;
 popup('จำนวนคลิปและเวลา','<div class="stack"><label>เลือก Preset<select id="preset">'+opt('','กำหนดเอง',preset)+state.presets.map(p=>opt(p.id,p.name+' · '+p.times.length+' คลิป',preset)).join('')+'</select></label><div class="line wrap">'+button('newPreset',icon('Bookmark')+' บันทึกเป็น Preset ใหม่')+(preset?button('updatePreset','อัปเดต Preset')+button('deletePreset',icon('Trash2')+' ลบ Preset','bare red'):'')+'</div><div id="presetEdit"></div><div class="fields">'+field('คลิปต่อวัน','qty',s.times.length,'number','min="1" max="30" required')+field('ผลิตล่วงหน้า (นาที)','lead',s.lead,'number','min="0" max="1440" required')+'<label>สุ่มเวลา<select id="jitter">'+[0,5,10,15].map(n=>opt(n,n?'± '+n+' นาที':'ปิด',s.jitter)).join('')+'</select></label></div>'+button('spread',icon('Clock')+' เกลี่ยเวลาให้ห่างเท่ากันทั้งวัน')+'<div><div class="slot dim"><span>ลำดับ</span><span>เวลาโพสต์ (24 ชม.)</span><span>เริ่มผลิต</span></div><div id="times"></div></div><small>เวลาไทย · ยืนยันจะเปลี่ยนเฉพาะ Row นี้ · อัปเดต Preset จะใช้กับการเลือกครั้งถัดไป</small></div>',footer('saveSchedule','ยืนยัน'));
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
const productRuleDefaults=r=>({terms:'',avoid:'',min:null,max:null,rate:r.commission||0,payout:0,order:'payout',pick:'first',repeat:r.repeat??7,...(r.productRules||{})});
function productRulesFromFields(){
 const optional=id=>$(id).value===''?null:Number($(id).value);
 return {terms:$('#product-terms').value.trim(),avoid:$('#product-avoid').value.trim(),min:optional('#product-min'),max:optional('#product-max'),
  rate:Number($('#commission').value)||0,payout:Number($('#product-payout').value)||0,order:$('#product-order').value,pick:$('#product-pick').value,repeat:Number($('#repeat').value),extra:$('#product-extra').checked};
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
  return url.protocol==='https:'&&url.hostname==='down-th.img.susercontent.com'&&!url.username&&!url.password&&(!url.port||url.port==='443')?url.href:'';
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
function productPreviewReason(item,rules){
 const valid=v=>typeof v==='number'&&Number.isFinite(v);
 if(typeof item.immutableReason==='string'&&item.immutableReason&&!item.immutableReason.startsWith('ไม่ตรงคำค้น'))return item.immutableReason;
 const priceLow=item.priceMin??item.price_min??item.price,priceHigh=item.priceMax??item.price_max??item.price;
 const rate=item.rate,payout=item.payoutMin??item.payout_min??item.payout;
 const words=rules.avoid.toLocaleLowerCase().split(/[,，]/).map(x=>x.trim()).filter(Boolean);
 if(words.some(word=>String(item.name||'').toLocaleLowerCase().includes(word)))return 'มีคำที่ไม่ต้องการ';
 if(!valid(priceLow)||!valid(priceHigh))return 'ยังยืนยันราคาสินค้าไม่ได้';
 if((rules.min!==null&&priceLow<rules.min)||(rules.max!==null&&priceHigh>rules.max))return 'ราคาอยู่นอกช่วง';
 if(!valid(rate))return 'ไม่มีข้อมูลค่าคอม';
 if(rules.extra&&!item.extra)return 'ไม่ใช่สินค้าค่าคอมพิเศษ';
 if(rate<rules.rate)return 'ค่าคอมต่ำกว่า '+rules.rate+'%';
 if(!valid(payout))return 'ยังยืนยันค่าคอมเป็นบาทไม่ได้';
 if(payout<rules.payout)return 'รับเพียง '+productMoney(payout);
 const topics=rules.terms.replaceAll('，',',').split(',').map(s=>s.trim()).filter(Boolean);
 if(topics.length){
  const audit=item.relevance;
  if(!audit||!Array.isArray(audit.terms))return 'ยังไม่ได้ตรวจว่าสินค้าตรงกับคำค้น';
  const normalized=values=>JSON.stringify([...new Set(values)].sort());
  if(normalized(audit.terms)!==normalized(topics))return 'รอตรวจความเกี่ยวข้องตามคำค้นใหม่';
  if(audit.matched!==true)return 'ไม่ตรงคำค้น · '+(audit.reason||'ยังยืนยันความเกี่ยวข้องไม่ได้');
 }
 if(valid(item.daysSinceLastUse))return item.daysSinceLastUse<rules.repeat?'ใช้ในชุดนี้เมื่อ '+Math.floor(item.daysSinceLastUse)+' วันก่อน':'';
 return rules.repeat>0&&/ซ้ำ|เคยใช้|recent|repeat|duplicate/i.test(String(item.reason||''))?item.reason:'';
}
function drawProductPreview(){
 if(!$('#productRulesForm'))return;
 const rules=productRulesFromFields(),valid=productRulesValid();
 $('[data-action="saveRules"]').disabled=!valid;
 const invalidInput=$$('#productRulesForm input,#productRulesForm select').find(el=>!el.validity.valid);
 $('#productRuleError').textContent=valid?'':invalidInput?.validationMessage||'ตรวจข้อมูลในช่องที่กรอก';
 $('#productRuleError').hidden=valid;
 const items=Array.isArray(productPreview.items)?productPreview.items:[],results=items.map(item=>({...item,localReason:productPreviewReason(item,rules)}));
 const accepted=results.filter(item=>!item.localReason),rejected=results.filter(item=>item.localReason);
 const rankKey={payout:'payout',rate:'rate',sold:'sold',low:'price',high:'price'}[rules.order];
 accepted.sort((a,b)=>{
  const av=a[rankKey],bv=b[rankKey],direction=rules.order==='low'?1:-1;
  return Number(av==null)-Number(bv==null)||((av||0)-(bv||0))*direction||
   (b.payout||0)-(a.payout||0)||(a.url<b.url?-1:a.url>b.url?1:0);
 });
 for(const [key,list] of [['pass',accepted],['reject',rejected]]){
  const b=$('[data-action="productPreview:'+key+'"]');
  b.textContent=(key==='pass'?'ผ่านกฎ ':'ไม่ผ่าน ')+list.length;
  b.setAttribute('aria-pressed',String(productPreviewFilter===key));
 }
 const shown=productPreviewFilter==='pass'?accepted:rejected;
 const summary=productPreview.updatedAt?'ผลค้นหาล่าสุด · '+at(productPreview.updatedAt):'ผลค้นหาล่าสุด';
 $('#productPreviewSource').textContent=items.length?summary:'ข้อมูลจากบัญชี Shopee ของ Row นี้';
 $('#productPreviewMessage').textContent=items.length?'ผลจากการค้นหาครั้งก่อน · รอบถัดไปจะใช้กฎที่บันทึกใหม่':productPreview.message||'ผลคัดสินค้าจะปรากฏเมื่อระบบค้นหาครั้งแรก';
 $('#productPreviewItems').innerHTML=shown.length?'<div class="product-preview-row product-preview-head"><span>สินค้า</span><span>ราคา</span><span>คอม</span><span>รับต่อชิ้น</span></div>'+shown.map((item,i)=>{
  const mark=productPreviewFilter==='pass'?(rules.pick==='first'&&i===0?'เลือกก่อน':rules.pick==='all'||rules.pick==='top'&&i<3?'อยู่ในชุดสุ่ม':''):'';
  return '<div class="product-preview-row"><div class="product-preview-name">'+productPreviewImage(item)+'<span>'+esc(item.name||'สินค้า')+(mark?'<small class="orange">'+mark+'</small>':'')+'</span></div><span>'+productMoney(item.price)+'</span><span>'+(typeof item.rate==='number'?esc(item.rate)+'%':'—')+'</span><span class="green">'+productMoney(item.payout)+'</span>'+(item.localReason?'<small class="product-preview-reason">'+esc(item.localReason)+'</small>':'')+'</div>';
 }).join(''):'<p class="product-preview-empty">'+(items.length?(productPreviewFilter==='pass'?'ยังไม่มีสินค้าผ่านกฎที่ตั้งไว้':'ไม่มีสินค้าที่ถูกตัดออก'):'ยังไม่มีผลค้นหา')+'</p>';
}
async function rulesView(){
 const row=current,editDraft=draft,s=productRuleDefaults(row);
 draft.productRules=s;productPreview={items:[],message:'กำลังอ่านผลค้นหาล่าสุด…'};productPreviewFilter='pass';
 popup('ค้นหาสินค้า','<div class="stack" id="productRulesForm"><small class="product-source">'+icon('Search')+' Shopee Affiliate</small><div class="product-rule-fields product-rule-terms">'+
  field('คำค้น · หลายคำเลือกจากคำใดคำหนึ่ง คั่นด้วยจุลภาค','product-terms',s.terms,'text','maxlength="2000" placeholder="เว้นว่างเพื่อค้นหาทุกสินค้า"')+
  field('คำที่ไม่ต้องการ','product-avoid',s.avoid,'text','maxlength="2000" placeholder="เช่น อะไหล่, เครื่องสำอาง"')+'</div>'+
  '<div class="product-rule-fields product-rule-numbers">'+field('ราคาต่ำสุด (฿)','product-min',s.min,'number','min="0" step=".01" placeholder="ไม่จำกัด"')+field('ราคาสูงสุด (฿)','product-max',s.max,'number','min="0" step=".01" placeholder="ไม่จำกัด"')+field('คอมขั้นต่ำ (%)','commission',s.rate||'','number','min="0" max="100" step=".01" placeholder="ไม่จำกัด"')+field('คอมขั้นต่ำ (฿)','product-payout',s.payout||'','number','min="0" step=".01" placeholder="ไม่จำกัด"')+'</div>'+
  '<div class="product-rule-fields product-rule-options"><label>เรียงสินค้าที่ผ่านกฎ<select id="product-order">'+[['payout','ค่าคอมสูงสุด (฿)'],['rate','ค่าคอมสูงสุด (%)'],['sold','ขายดี'],['low','ราคาต่ำไปสูง'],['high','ราคาสูงไปต่ำ']].map(([id,label])=>opt(id,label,s.order)).join('')+'</select></label><label>เลือกต่อโพสต์<select id="product-pick">'+[['first','อันดับแรก'],['top','สุ่ม 3 อันดับแรก'],['all','สุ่มจากที่ผ่าน']].map(([id,label])=>opt(id,label,s.pick)).join('')+'</select></label>'+field('ไม่ซ้ำในชุด (วัน)','repeat',s.repeat,'number','min="0" max="3650" step="1" required')+'</div>'+
  '<label class="rule-check"><input type="checkbox" id="product-extra" '+(s.extra?'checked':'')+'> เฉพาะสินค้าค่าคอมพิเศษของ Shopee</label>'+
  '<small id="productRuleError" role="alert" class="red" hidden></small><section class="product-results"><div class="pair product-results-head"><div><h3>ผลคัดสินค้า</h3><small id="productPreviewSource"></small></div><div class="product-result-tabs">'+button('productPreview:pass','ผ่านกฎ')+button('productPreview:reject','ไม่ผ่าน')+'</div></div><small id="productPreviewMessage" role="status"></small><div id="productPreviewItems" aria-live="polite"></div></section></div>',footer('saveRules','บันทึกกฎ'));
 modal.classList.add('product-rules-dialog');
 drawProductPreview();
 try{
  const response=await fetch('/api/product-preview?row='+encodeURIComponent(row.id));
  const data=await response.json();
  if(!response.ok)throw Error(data.error||'อ่านผลค้นหาล่าสุดไม่ได้');
  if(draft!==editDraft||!modal.open||!$('#productRulesForm'))return;
  productPreview=data;drawProductPreview();
 }catch(error){
  if(draft!==editDraft||!modal.open||!$('#productRulesForm'))return;
  productPreview={items:[],message:'อ่านผลค้นหาล่าสุดไม่ได้ · '+error.message};drawProductPreview();
 }
}
function safeRenderedImage(task){
 return /^[a-f0-9]{32}$/.test(task?.id)&&task.image==='/media/'+task.id+'/image.png'?task.image:'';
}
function templatePreviewImage(template){
 try{
  const url=new URL(template.preview,location.href);
  return !url.username&&!url.password&&(url.protocol==='https:'||(url.origin===location.origin&&url.pathname.startsWith('/assets/')))?url.href:'';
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
const formatSource=row=>jobs(row).slice().reverse().find(t=>t.image&&t.stage!=='cancelled');
let formatDest='fb';

function formatView(){
 const used=usedDests(draft);
 formatDest=used.includes(formatDest)?formatDest:used[0]||'fb';
 const places=key=>key==='ph'?'<div class="format-fixed">'+icon('CircleCheck')+'<span><b>ปักสินค้าในคลิป</b><small>ใช้ลิงก์ Affiliate ของชุดนี้</small></span></div>':
  '<div class="format-placements">'+['comment','caption'].map(value=>'<button type="button" class="format-placement" data-action="linkPlacement:'+key+':'+value+'" aria-pressed="false">'+placementIcon(value)+'<span><b>'+(key==='yt'&&value==='caption'?'คำอธิบาย':placementName(value))+'</b></span><span class="format-radio" aria-hidden="true"></span></button>').join('')+'</div>'+(key==='yt'?'<small>ลิงก์ใน Shorts กดไม่ได้ ผู้ชมต้องคัดลอกไปเปิดเอง</small>':'');
 popup('รูปแบบคลิป','<div class="format-layout"><div class="stack"><div class="format-summary"><span>'+icon('Video')+' คลิปแนวตั้ง</span><b>9:16</b></div><section><h3>ความยาว</h3><div class="segments">'+['auto',10,20,30].map(v=>button('length:'+v,v==='auto'?'AI เลือก':v+' วินาที')).join('')+'</div></section><section><h3>วางลิงก์ Affiliate ที่ไหน</h3>'+
 (used.length?used.map(key=>'<div class="format-dest"><b>'+destIcon(key)+' '+destName[key]+'</b>'+places(key)+'</div>').join(''):'<p>เลือกปลายทางของ Row นี้ก่อน</p>')+'</section></div><section class="format-side"><div class="segments">'+(used.length?used:['fb']).map(key=>button('formatDest:'+key,services[key].replace('มือถือ ',''))).join('')+'</div><div id="formatPhone"></div></section></div>',footer('saveFormat','บันทึกรูปแบบ'));
 modal.classList.add('format-dialog');drawFormat();
}
function drawFormat(){
 $$('[data-action^="linkPlacement:"]').forEach(b=>{const [,key,value]=b.dataset.action.split(':');b.setAttribute('aria-pressed',String(linkPlacement(draft,key)===value))});
 $$('[data-action^="length:"]').forEach(b=>b.setAttribute('aria-pressed',String(String(draft.length)===b.dataset.action.split(':')[1])));
 $$('[data-action^="formatDest:"]').forEach(b=>b.setAttribute('aria-pressed',String(formatDest===b.dataset.action.split(':')[1])));
 const task=formatSource(current),link=task?.affiliate||'s.shopee.co.th/ตัวอย่าง',caption=task?.creative?.captions?.[formatDest]||'ตัวอย่างแคปชันแนะนำสินค้า';
 const inCaption=linkPlacement(draft,formatDest)==='caption';
 $('#formatPhone').innerHTML='<div class="phone-frame">'+(task?'<img src="'+esc(task.image)+'" alt="ภาพจากคลิปล่าสุด">':'<div class="phone-empty">'+icon('Video')+'<small>คลิปแรกจะแสดงที่นี่</small></div>')+'<div class="phone-text"><b>'+esc(destTarget(draft,formatDest)||name(current))+'</b><p>'+esc(caption)+(formatDest!=='ph'&&inCaption?'<br><span class="format-example-link">'+esc(link)+'</span>':'')+'</p>'+(formatDest==='ph'?'<div class="phone-product">'+icon('Link2')+'<span>'+esc(task?.product?.name||'สินค้าที่ปักไว้')+'</span></div>':'')+'</div></div>'+(formatDest!=='ph'&&!inCaption?'<div class="phone-comment"><b>'+esc(destTarget(draft,formatDest)||name(current))+'</b><span class="format-example-link">'+esc(link)+'</span></div>':'')+'<small>'+(task?'คลิปล่าสุดของชุดนี้':'ตัวอย่างการแสดงผล')+'</small>';
}
function chooseAccounts(key){
 popup('เลือกบัญชี '+services[key],'<div class="stack">'+state.accounts.filter(a=>a.service===key&&a.connected).map(a=>button('selectAccount:'+a.id,esc(a.name)+(current[key]===a.id?icon('Check'):''),'choice')).join('')+button('tab:input','＋ เชื่อมบัญชีเพิ่มเติม')+'</div>');
 connection=key;
}
function edit(action,r){
 current=r;draft=structuredClone(r);preset='';photo=r.photo;
 const busy=r.active||jobs(r).some(t=>t.running);
 if(busy&&!['results','activity','play','delete'].includes(action))return popup('พัก Flow ก่อนแก้ไข','<p>ให้ขั้นตอนปัจจุบันจบก่อนเปลี่ยนบัญชีหรือการตั้งค่า</p>',button('pause','พัก Flow','hot'));
 if(action==='profile')return popup('รูปโปรไฟล์และชื่อ','<div class="stack"><div class="line" id="profilePic">'+pic(r)+button('upload',icon('Upload')+' อัปรูป')+'<input id="photo" type="file" accept="image/jpeg,image/png,image/webp" hidden></div>'+field('ชื่อที่แสดง','name',name(r),'text','maxlength="80"')+button('syncProfile','ดึงชื่อและรูปจากเพจ','',!page(r))+'<small>ชื่อและรูปนี้ใช้แสดงในโปรแกรมเท่านั้น</small></div>',footer('saveProfile'));
 if(action==='sp')return chooseAccounts(action);
 if(action==='dest')return destView();
 if(action==='schedule')return scheduleView();
 if(action==='rules')return rulesView();
 if(action==='format')return formatView();
 if(['templates','styles'].includes(action))return picker(action);
 if(action==='results')return results(r);
 if(action==='activity')return activity(r);
 if(action==='play'){
  const pending=jobs(r).find(t=>t.test&&!terminal(t))||jobs(r).find(t=>!terminal(t)),busy=jobs(r).some(t=>t.running);
  const notice=state.runtimeMode==='settings'?'<p class="modal-notice is-error" role="alert">ขณะนี้เปิดเฉพาะหน้าตั้งค่า ยังเริ่มงานไม่ได้</p>':pending?'<p class="modal-notice">มีคิวเดิมที่ขั้น '+esc(stage(pending))+' การเริ่มใหม่จะหยุดคิวค้างและค้นสินค้าใหม่ เก็บประวัติและโพสต์ที่ส่งแล้วไว้'+(busy?' โดยรอขั้นตอนปัจจุบันจบก่อน':'')+'</p>':'';
  launchRequestId=crypto.randomUUID();
  const why=text=>text?'<small class="connection-cap" role="note">'+icon('TriangleAlert')+' '+esc(text)+'</small>':'';
  const runOff=cap('schedule').reason,publishOff=publishBlock(r),lookOff=firstOff(['search','makeLink']);
  const lookLabel=cap('creative').on?' เริ่มใหม่ทันที 1 ครั้ง · ดูคลิปและแคปชัน ไม่โพสต์':' ดูสินค้าและลิงก์ 1 ครั้ง · ไม่สร้างคลิป ไม่โพสต์';
  const parked=pending?.parked?'<p class="modal-notice">งานเดิมพักไว้ ไม่ได้ส่งอะไรออกไป · '+esc(pending.parked)+'</p>':'';
  return popup('เริ่มงาน · '+esc(name(r)),'<div class="stack">'+notice+parked+phoneChoiceLine(r)+(runOff?'':spreadChoice(r))+button('run',icon('Play')+' เริ่ม Flow ใหม่ · ตามตาราง','choice',!!runOff)+why(runOff)+button('test',icon('Eye')+lookLabel,'choice',!!lookOff)+why(lookOff)+button('testPublish',icon('Play')+' เริ่มใหม่ทันที 1 ครั้ง · โพสต์และแปะลิงก์จริง','choice',!!publishOff)+why(publishOff)+(pending?button('resume',icon('Play')+' ทำงานเดิมต่อ · '+esc(stage(pending)),'choice',busy):'')+((r.active||busy)?button('pause','พัก Flow','choice'):'')+'<label>บัญชี Meta AI<select id="ai">'+opt('','เลือกบัญชี',r.ai)+state.accounts.filter(a=>a.service==='ai'&&a.connected).map(a=>opt(a.id,a.name,r.ai)).join('')+'</select></label></div>');
 }
 if(action==='delete')return act('challenge',{id:r.id}).then(({code})=>popup('ลบ Row · '+esc(name(r)),'<div class="stack"><p>ยกเลิกคิวที่เหลือ เก็บประวัติที่โพสต์แล้ว</p>'+field('กรอกรหัส '+code+' เพื่อยืนยัน','code','','text','maxlength="4" inputmode="numeric" autocomplete="off" data-code="'+code+'"')+'</div>',button('close','ยกเลิก')+button('deleteConfirm','ยืนยันลบ Row','danger',true)));
}

function destView(){
 popup('ปลายทาง · '+esc(name(current)),'<div class="stack"><small>คลิปเดียวกันลงทุกช่องทางที่เปิด แต่ละช่องทางมีแคปชันของตัวเอง</small><div id="destRows" class="stack"></div><div class="line wrap">'+button('tab:input','＋ เชื่อมบัญชีเพิ่มเติม')+button('tab:phones',icon('Smartphone')+' เชื่อมต่อมือถือ')+'</div></div>',footer('saveDest'));
 drawDest();
}
function drawDest(){
 $('#destRows').innerHTML=destinations.map(key=>{
  const d=draft.dest[key],list=state.accounts.filter(a=>a.service===key&&a.connected&&(key!=='ph'||a.serial));
  const label=a=>key==='ph'?a.name+' · '+(phoneStates[phoneLive(a.id)?.state]||phoneStates.unknown)[0]:a.name;
  const select='<select data-dest-account="'+key+'" aria-label="'+services[key]+'">'+opt('',{fb:'เลือกบัญชี Facebook',yt:'เลือกช่อง YouTube',ph:'เลือกมือถือ'}[key],d.account)+list.map(a=>opt(a.id,label(a),d.account)).join('')+'</select>';
  const pages=key==='fb'?'<select data-dest-page aria-label="เพจ Facebook" '+(d.account?'':'disabled')+'>'+opt('','เลือกเพจ',d.page)+(acct(d.account)?.pages||[]).map(p=>opt(p.id,p.name,d.page)).join('')+'</select>':'';
  return '<section class="dest-row '+(d.on?'on':'')+'"><button type="button" class="dest-toggle" role="switch" aria-checked="'+d.on+'" data-action="destToggle:'+key+'">'+destIcon(key)+'<b>'+destName[key]+'</b><span class="switch" aria-hidden="true"></span></button>'+(d.on?'<div class="dest-fields">'+select+pages+'</div>'+(!list.length?'<small class="orange">'+(key==='ph'?'ยังไม่มีมือถือที่ตั้งชื่อ ตั้งชื่อได้ที่หน้าเชื่อมต่อมือถือ':'ยังไม่มีบัญชีที่เชื่อมแล้ว')+'</small>':'')+capNote(publishCap[key]):'')+'</section>';
 }).join('');
}
function picker(key){
 const tpl=key==='templates',list=tpl?catalog.templates:catalog.styles,available=new Set(list.map(x=>tpl?x.id:x.name));
 const selected=[...new Set(tpl?draft.designs:draft.styles)].filter(id=>available.has(id));
 if(tpl)draft.designs=selected;else draft.styles=selected;
 const bulk='<div class="picker-bulk">'+button('selectAll:'+key,'เลือกทั้งหมด')+button('clearSelection:'+key,'ล้างการเลือก','bare')+'</div>';
 popup(tpl?'เลือกแนวคลิป':'เลือกสไตล์แคปชัน','<div class="stack"><div class="picker-note"><small>'+(tpl?'AI จะเลือกแนวที่เข้ากับสินค้า 1 แบบจากที่เลือกไว้ รวมถึงฉากและผู้นำเสนอ':'ระบบจะสุ่มใช้ 1 แบบจากที่เลือกไว้สำหรับแต่ละคลิป')+'</small><small data-picker-count="'+key+'" role="status" aria-live="polite"></small></div><div class="'+(tpl?'templates':'styles')+'">'+list.map((x,i)=>{const id=tpl?x.id:x.name,on=selected.includes(id);
 return '<button type="button" class="tile '+(on?'on':'')+'" data-action="toggle:'+key+':'+i+'" aria-pressed="'+on+'"><span class="tick">'+icon('Check')+'</span>'+(tpl?'<img src="'+esc(x.preview)+'" alt="'+esc(x.name)+'">':'')+'<b>'+esc(x.name)+'</b>'+(!tpl?'<small>'+esc(x.text)+'</small>':'')+'</button>'}).join('')+'</div>'+(!tpl?'<label>เขียนเองแทนการสุ่ม<textarea id="custom" rows="2" maxlength="1200">'+esc(draft.custom)+'</textarea></label>':'')+'</div>',bulk+'<div class="picker-confirm">'+footer('savePicker:'+key,'ยืนยัน')+'</div>',true);
 updatePicker(key);
}
function updatePicker(key){
 const tpl=key==='templates',list=tpl?catalog.templates:catalog.styles,selected=new Set(tpl?draft.designs:draft.styles);
 const count=list.filter(x=>selected.has(tpl?x.id:x.name)).length;
 $('[data-picker-count="'+key+'"]').textContent='เลือกแล้ว '+count+' จาก '+list.length+' แบบ';
 $('[data-action="selectAll:'+key+'"]').disabled=count===list.length;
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
 popup('ผลลัพธ์ · '+esc(name(r)),'<div class="stack">'+(list.map(t=>button('task:'+t.id,(t.image?'<img src="'+t.image+'" width="58" height="58" alt="">':'')+'<span class="grow"><b>'+esc(t.product?.name||'รอค้นหาสินค้า')+'</b><small>'+at(t.at)+' น. · '+stage(t)+(t.auto?' · เกลี่ยเวลาอัตโนมัติ':'')+'</small></span>'+legDots(t)+icon('ChevronRight'),'choice')).join('')||'<p>ยังไม่มีผลงาน</p>')+'</div>');
}
const legTone=leg=>({done:'green',hold:'red',failed:'red',retry:'purple',publish:'blue',comment:'blue'})[leg.state]||'dim';
const legDots=t=>'<span class="leg-dots">'+Object.entries(t.legs||{}).map(([key,leg])=>'<i class="'+legTone(leg)+'" title="'+destName[key]+' · '+legText(leg)+'">'+destIcon(key)+'</i>').join('')+'</span>';
function taskView(t){
 const r=state.rows.find(r=>r.id===t.row),legs=Object.entries(t.legs||{}),sends=['draft','publish'].includes(t.intent);
 const media=t.kind==='manual'&&/^[a-f0-9]{32}$/.test(t.id)?'<video src="/api/clip?id='+esc(t.id)+'" controls preload="metadata" playsinline aria-label="คลิป"></video>':t.image?'<img src="'+esc(t.image)+'" alt="'+esc(t.product?.name)+'"><span class="phone-play">'+icon('Play')+'</span>':'<div class="phone-empty">'+icon('Video')+'<small>'+stage(t)+'</small></div>';
 popup(stage(t),'<div class="task-layout"><div class="phone-frame">'+media+'</div><div class="stack"><div><b>'+esc(t.product?.name||'รอค้นหาสินค้า')+'</b><small class="blockline">'+esc(r?name(r):t.kind==='manual'?'คิวโพสต์':t.name)+' · '+at(t.at)+' น. · '+intentLabel(t)+'</small></div>'+
 (t.intentNote?'<p class="phone-fix">'+icon('TriangleAlert')+'<span>'+esc(t.intentNote)+'</span></p>':'')+
 (t.affiliate?'<div class="format-example-link">'+(/^https:\/\/s\.shopee\.co\.th\/[\w-]+$/.test(t.affiliate)?'<a href="'+esc(t.affiliate)+'" target="_blank" rel="noopener noreferrer">'+esc(t.affiliate)+'</a>':esc(t.affiliate))+'</div>':'')+
 '<section><h3>แต่ละปลายทาง</h3>'+legs.map(([key,leg])=>'<div class="leg"><div class="pair"><span class="line">'+destIcon(key)+'<b>'+destName[key]+'</b></span><span class="'+legTone(leg)+'">'+dot(legTone(leg))+legText(leg)+'</span></div>'+(leg.phoneWait||leg.note?'<small>'+esc(leg.phoneWait||leg.note)+'</small>':'')+legProof(leg)+(typeof t.creative?.captions?.[key]==='string'&&t.creative.captions[key]?'<p>'+esc(t.creative.captions[key])+'</p>':'')+'<div class="line">'+(leg.url?'<a href="#" onclick="return false">เปิดโพสต์ ↗</a>':'')+(['failed','hold'].includes(leg.state)&&sends?button('retryLeg:'+t.id+':'+key,icon('RefreshCw')+' ลองใหม่เฉพาะช่องทางนี้')+noPostButton(t,key,leg):'')+'</div></div>').join('')+'</section>'+(!sends&&!taskEnded(t)&&t.intent!=='preview'?'<small>เก็บไว้ ยังไม่ส่งไปไหน · เลือกวิธีส่งที่หน้าคิวโพสต์</small>'+button('tab:queue',icon('Send')+' ไปหน้าคิวโพสต์'):'')+'</div></div>'+(t.error?'<small>'+esc(t.error)+'</small>':''),'',true);
 modal.classList.add('task-dialog');
 if(!taskEnded(t)){
  const foot=document.createElement('footer');
  foot.innerHTML=button(t.kind==='manual'?'qCancel:'+t.id:'cancelTask:'+t.id,'หยุดงานนี้','danger');
  $('#modal').append(foot);
 }
}
function safeFB(s){const u=new URL(s,'https://www.facebook.com');return ['www.facebook.com','facebook.com','m.facebook.com'].includes(u.hostname)?u.href:'#'}
function activity(r){
 popup('กำลังทำอะไรอยู่',activityContent(r),status(r)[1]==='red'?button('reconnectHold','เปิดบริการ')+button('resume','ตรวจสอบและทำต่อ','hot'):button('results:'+r.id,'ดูผลลัพธ์'));
 activityRow=r.id;
}
function activityContent(r){
 const pending=jobs(r).find(t=>t.running&&t.stage!=='cancelled')||jobs(r).find(t=>!taskEnded(t));
 const waits=pending?Object.entries(pending.legs||{}).filter(([,l])=>l.phoneWait||l.holdKind==='noPhone').map(([k,l])=>'<small class="blockline orange">'+esc(destName[k]+' · '+(l.phoneWait||l.note))+'</small>').join(''):'';
 return '<div class="pair"><b>'+esc(name(r))+'</b><span class="'+status(r)[1]+'">'+status(r)[0]+'</span></div>'+(pending?'<p class="activity-task">ขั้นปัจจุบัน · '+esc(stage(pending))+' · '+intentLabel(pending)+(pending.retryAt>Date.now()/1000?' · ตรวจอีกครั้ง '+at(pending.retryAt*1000):'')+'</p>'+waits:'')+'<ol>'+r.events.map(e=>'<li><time>'+at(e.at)+'</time><span>'+esc(e.text)+'</span></li>').join('')+'</ol>'+(r.hold?'<p>แก้ไขในหน้าบริการ แล้วกดตรวจสอบและทำต่อ</p>':'');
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
  const spread=$('input[name="spread"]:checked')?.value;
  if(action==='run'&&spread)command.spread=spread==='auto';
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
 if(await phoneClick(action,key,el))return;
 for(const t of featureTabs)if(t.click&&await t.click(action,key,index,el))return;
 if(action==='productImage')return productImageView(el.dataset.src,el.dataset.name);
 if(action==='closeProductImage'){const preview=$('#productImageDialog');preview.close();preview.remove();return}
 if(action==='close')return modal.close();
 if(action==='tab'){tab=key;location.hash=key;modal.close();return draw()}
 if(action==='reload')return location.reload();
 if(action==='syncCatalog'){await act('syncCatalog');catalog=await (await fetch('/api/catalog')).json();notify('อัปเดตคลัง Template แล้ว');return}
 if(action==='settings')return popup('ตั้งค่าโปรแกรม','<div class="stack">'+field('คลัง Template กลาง (HTTPS URL)','template_url',state.settings.template_url,'url')+button('syncCatalog','โหลดคลัง Template จาก Server','',!cap('syncCatalog').on)+capNote('syncCatalog')+field('Codex thread สำรอง','thread',state.settings.thread)+'<small>เลือกแชทล่าสุดของ workspace อัตโนมัติทุกครั้งที่ส่งเรื่อง · ใช้ thread สำรองเมื่ออ่านแชทล่าสุดไม่ได้</small><p>โปรแกรมใช้เวลาไทย และต้องเปิดบริการกับเครื่องไว้เพื่อรันตามตาราง</p></div>',footer('saveSettings'));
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
  if(action==='reloadPages')return notify(a.service==='yt'?'กำลังโหลดรายชื่อช่องจาก YouTube':'กำลังโหลดรายชื่อเพจจาก Facebook');
  return notify('กรุณาเข้าสู่ระบบในหน้าต่างที่เปิด โปรแกรมจะทำต่ออัตโนมัติ');
 }
 if(action==='accountRecheck'){await act('accountRecheck',{id:key});return notify('กำลังตรวจบัญชีอีกครั้ง')}
 if(action==='add')return await act('add');
 if(action==='selectAccount')return await saveRow({[connection]:key});
 if(action==='syncProfile'){$('#name').value=page(current).name;photo='';notify('ใช้ชื่อและรูปเริ่มต้นจากเพจแล้ว');return}
 if(action==='upload')return $('#photo').click();
 if(action==='saveProfile')return await saveRow({name:$('#name').value.trim(),photo});
 if(action==='saveRules'){if(!productRulesValid(true))return;return await saveRow({productRules:productRulesFromFields()})}
 if(action==='productPreview'){productPreviewFilter=key;return drawProductPreview()}
 if(action==='linkPlacement'){draft.dest[key].link=index;return drawFormat()}
 if(action==='length'){draft.length=key==='auto'?'auto':Number(key);return drawFormat()}
 if(action==='formatDest'){formatDest=key;return drawFormat()}
 if(action==='saveFormat')return await saveRow({dest:draft.dest,length:draft.length});
 if(action==='destToggle'){draft.dest[key].on=!draft.dest[key].on;return drawDest()}
 if(action==='saveDest'){
  const missing=usedDests(draft).find(k=>!destReady(draft,k));
  if(missing)throw Error('เลือกบัญชีของ '+destName[missing]+' ให้ครบ หรือปิดช่องทางนี้');
  return await saveRow({dest:draft.dest});
 }
 if(action==='retryLeg'){await act('retryLeg',{taskId:key,dest:index});taskView(state.tasks.find(t=>t.id===key));notify('จะลองใหม่เฉพาะ '+destName[index]);return}
 if(action==='spread'){
  const n=draft.schedule.times.length,first=clockTime.test(draft.schedule.times[0])?minutesOfDay(draft.schedule.times[0]):540;
  draft.schedule.times=Array.from({length:n},(_,i)=>timeOfDay(first+Math.round(i*1440/n)));return timeFields();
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
  const tpl=key==='templates',list=tpl?catalog.templates:catalog.styles;
  const values=action==='selectAll'?[...new Set(list.map(x=>tpl?x.id:x.name))]:[];
  if(tpl)draft.designs=values;else draft.styles=values;
  return updatePicker(key);
 }
 if(action==='toggle'){
  const list=key==='templates'?catalog.templates:catalog.styles,id=key==='templates'?list[Number(index)].id:list[Number(index)].name,values=key==='templates'?draft.designs:draft.styles;
  const i=values.indexOf(id);if(i<0)values.push(id);else values.splice(i,1);return updatePicker(key);
 }
 if(action==='savePicker'){
  if(key==='templates'&&!draft.designs.length)throw Error('เลือกอย่างน้อย 1 แนวคลิป');
  if(key==='styles'&&!draft.styles.length&&!$('#custom').value.trim())throw Error('เลือกสไตล์หรือเขียนเอง');
  return await saveRow(key==='templates'?{designs:draft.designs}:{styles:draft.styles,custom:$('#custom').value.trim()});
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
  popup('เลือกบัญชีที่ต้องแก้ไข','<div class="stack">'+[['sp',current.sp],['ai',current.ai],...usedDests(current).map(k=>[k,current.dest[k].account])].filter(([,id])=>acct(id)).map(([k,id])=>button('connect:'+id,services[k]+' · '+esc(acct(id).name),'choice')).join('')+'</div>');return;
 }
 if(action==='deleteConfirm'){await act('delete',{id:current.id,code:$('#code').value});modal.close();return}
 return await edit(action,state.rows.find(r=>r.id===key));
 }catch(error){notify(error.message,true)}
});
document.addEventListener('error',event=>{
 const image=event.target;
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
 if(el.dataset.destAccount){draft.dest[el.dataset.destAccount].account=el.value;if(el.dataset.destAccount==='fb')draft.dest.fb.page='';drawDest()}
 if(el.dataset.destPage!==undefined)draft.dest.fb.page=el.value;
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
  poll=setInterval(async()=>{try{
   await refresh(!modal.open&&!document.activeElement?.matches('input,select,textarea'));
   if(activityRow&&modal.open&&!startPending){
    const row=state.rows.find(r=>r.id===activityRow);
    if(row)activity(row);
   }
  }catch{notify('การเชื่อมต่อขาด กำลังรอเชื่อมใหม่',true)}},4000);
 }catch(error){$('main').innerHTML=empty('ยังเปิดบริการไม่สำเร็จ','เปิดโปรแกรมผ่านไฟล์ เปิด Shopee Affiliate Auto.cmd',button('reload','ลองใหม่'));notify(error.message)}
}
boot();

// ----- queue intent, phone waits and the Auto Agent's spread (helpers for status/taskView/edit 'play') -----
function taskEnded(t){return terminal(t)||t.stage==='drafted'}
function intentLabel(t){return {preview:'ดูอย่างเดียว',hold:'เก็บไว้รอโพสต์',draft:'บันทึกแบบร่าง',publish:'โพสต์'}[t.intent]||'ยังไม่ระบุ'}
function legProof(leg){
 const parts=[leg.draftReceipt&&'บันทึกแบบร่างแล้ว',...(leg.evidence||[]).map(f=>'หลักฐาน '+f)].filter(Boolean);
 return parts.length?'<small class="queue-proof">'+esc(parts.join(' · '))+'</small>':'';
}
function phoneChoiceLine(r){
 if(!r.dest.ph.on)return '';
 const id=r.dest.ph.account;
 if(!id)return '<small class="connection-cap" role="note">'+icon('TriangleAlert')+' ยังไม่ได้เลือกมือถือ · ทำคลิปและส่งช่องทางอื่นได้ คลิปของ Shopee Video เก็บไว้ ไม่ส่งเข้ามือถือเครื่องใด</small>';
 const live=phoneLive(id),[label,tone]=phoneStates[live?.state]||phoneStates.unknown;
 return '<small class="queue-phone '+tone+'">'+dot(tone)+'มือถือที่เลือกไว้ · '+esc(acct(id)?.name||'')+' · ตอนนี้ '+label+(live?.state==='ready'?'':' · ถ้ายังไม่พร้อม จะรอเฉพาะ Shopee Video')+'</small>';
}
function spreadChoice(r){
 const auto=!!r.schedule.auto,n=r.schedule.times.length;
 const choice=(v,label,hint)=>'<label class="spread-choice"><input type="radio" name="spread" value="'+v+'" '+((v==='auto')===auto?'checked':'')+'><span><b>'+label+'</b><small class="blockline">'+hint+'</small></span></label>';
 return '<fieldset class="spread-set"><legend>เวลาโพสต์ตามตาราง</legend>'+choice('manual','เวลาที่ตั้งเอง',esc(r.schedule.times.join(' · ')))+choice('auto','เกลี่ยเวลาอัตโนมัติรวมทุกชุด',n+' คลิป / 24 ชม. นับจากชุดแรกที่เริ่ม ไม่ชนเวลาที่ตั้งเองของชุดอื่น')+'</fieldset>';
}
function noPostButton(t,key,leg){
 // The publisher may have sent before it lost track: only a person who looked at the page or channel says it did not.
 if(!['fb','yt'].includes(key)||!leg.submitted||leg.receipt||!['failed','hold'].includes(leg.state))return '';
 return button('qNoPost:'+t.id+':'+key,icon('TriangleAlert')+' ตรวจแล้วไม่มีโพสต์จริง · ส่งใหม่','bare',!cap(publishCap[key]).on);
}
