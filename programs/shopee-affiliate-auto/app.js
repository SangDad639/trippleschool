'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const esc=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const icon=n=>icons[n]||'';
const button=(a,label,cls='',disabled=false)=>'<button type="button" data-action="'+a+'" class="'+cls+'" '+(disabled?'disabled':'')+'>'+label+'</button>';
const opt=(v,l,chosen)=>'<option value="'+esc(v)+'" '+(v===chosen?'selected':'')+'>'+esc(l)+'</option>';
const baseTabs=[['home','House','หน้าแรก',0],['input','Plug','บัญชี',1],['phones','Smartphone','มือถือ',2],['flow','Workflow','Flow',5],['dashboard','LayoutDashboard','Dashboard',7]];
const allTabs=()=>[...baseTabs.map(([key,i,label,order])=>({key,icon:i,label,order})),...featureTabs.filter(t=>!t.hidden)].sort((a,b)=>a.order-b.order);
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
const taskWhen=t=>new Date(t.at).toLocaleDateString('th-TH',{day:'numeric',month:'short',year:'numeric',timeZone:'Asia/Bangkok'})+' · '+at(t.at)+' น.';
const LONG_STEP_MINUTES=35,stepMinutes=t=>t.running&&t.runningSince?Math.floor((Date.now()-new Date(t.runningSince))/60000):0;
const jobs=r=>state.tasks.filter(t=>t.row===r.id);
const terminal=t=>['done','partial','missed','review','cancelled','drafted','check'].includes(t.stage);
const acct=id=>state.accounts.find(a=>a.id===id);
const page=r=>acct(r.dest.fb.account)?.pages?.find(p=>p.id===r.dest.fb.page);
const svg=(cls,body)=>'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="'+cls+'" aria-hidden="true">'+body+'</svg>';
const destIcon=key=>svg('dest-icon',{fb:'<path d="M18 2h-3a5 5 0 0 0-5 5v3H7v4h3v8h4v-8h3l1-4h-4V7a1 1 0 0 1 1-1h3z"/>',yt:'<rect x="2" y="5" width="20" height="14" rx="4"/><path d="m10 9 5 3-5 3z"/>',ph:'<rect x="6" y="2" width="12" height="20" rx="2.5"/><path d="M11 18h2"/>'}[key]);
const usedDests=r=>destinations.filter(key=>r.dest[key].on);
// Several YouTube channels: one has to be chosen (rows.py needs_channel).
const channelMissing=d=>(acct(d.account)?.channels?.length||0)>1&&!d.channel;
const destReady=(r,key)=>{const d=r.dest[key],a=acct(d.account);return !!a?.connected&&(key!=='fb'||!!page(r))&&(key!=='yt'||!channelMissing(d))};
const phoneLive=id=>state.phones?.devices?.find(d=>d.id===id);
const destTarget=(r,key)=>{
 const d=r.dest[key],a=acct(d.account);
 if(key==='fb')return page(r)?.name;
 if(key==='yt'&&a)return channelMissing(d)?'ยังไม่เลือกช่อง':(a.channels||[]).find(c=>c.id===d.channel)?.name||a.name;
 return a?.name;
};
const name=r=>r.name||page(r)?.name||'ชุดใหม่';
const pic=r=>{const p=r.photo||page(r)?.picture||'';const safe=/^data:image\/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$/.test(p)||/^https:\/\/(?:[a-z0-9-]+\.)*(?:fbcdn\.net|facebook\.com)\//i.test(p);return '<span class="avatar">'+(safe?'<img referrerpolicy="no-referrer" src="'+esc(p)+'" alt="">':icon('CircleUserRound'))+'</span>'};
const design=id=>catalog.templates.find(t=>t.id===id)||catalog.legacyTemplates?.find(t=>t.id===id);
// The central catalog also carries text-only styles for older jobs. Only video
// templates are selectable for new work. Personal styles remain a separate group.
const centralVideo=t=>t.source==='template-center'&&!!t.video?.seconds&&/^tpl_[a-f0-9]{12}$/.test(t.centralId);
const selectableStyles=()=>catalog.templates.filter(t=>centralVideo(t)||t.mine);
const catalogWaiting=()=>!!catalog?.center?.usingFallback;
function thumb(id){
 const t=design(id);
 if(!t)return '';
 const src=templatePreviewImage(t);
 return src?'<img class="thumb" src="'+esc(src)+'" alt="'+esc(t.name)+'">':icon('LayoutTemplate')+'<span>'+esc(t.name)+'</span>';
}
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
const stockReady=r=>r.reserveTarget&&(acct(r.sp)?.spStatus?.listDenied||
 (acct(r.sp)?.connected&&state.holds?.[r.sp]!=='login'))?r.reserveStatus?.ready||0:0;
const stockLabel=r=>'ใช้สินค้าในคลังได้ '+stockReady(r)+' / '+r.reserveTarget+' รายการ';
const stockBlocked=r=>spBlocked(acct(r.sp))&&!stockReady(r);
function spWaitLabel(a){
 const sp=a?.spStatus;
 if(sp?.remaining>0)return 'พักค้นหาและเติมคลังถึง '+dayTime(sp.until);
 if(a?.progress==='challenge')return 'รอคุณแก้ CAPTCHA ใน Chrome';
 if(a?.progress==='loginRequired')return 'รอคุณเข้าสู่ระบบ Shopee ใน Chrome';
 if(a?.progress==='verification')return 'กำลังตรวจบัญชีเดิมใน Chrome';
 if(sp?.listDenied)return 'อ่านรายการสินค้าใหม่ไม่ได้';
 if(sp?.hold==='login')return 'รอเข้าสู่ระบบ Shopee';
 return 'รอตรวจบัญชี Shopee';
}
function status(r){
 const sp=acct(r.sp),stock=stockReady(r);
 const spHeld=(r.hold==='captcha'&&state.holds?.[r.sp]==='captcha')||
  (r.hold==='login'&&sp?.spStatus?.listDenied);
 const held=jobs(r).flatMap(t=>taskEnded(t)?[]:Object.entries(t.legs||{})).find(([,l])=>l.state==='hold');
 if(held)return [destName[held[0]]+' · '+held[1].note,'red'];
 if(r.hold==='login'&&state.holds?.[r.sp]==='login'&&['verification','challenge','loginRequired'].includes(sp?.progress))return [spWaitLabel(sp),'orange'];
 if(state.holds?.codex&&r.hold===state.holds.codex&&!holdFixes(r).slice(1).length)return [r.hold==='credit'?'โควตา Codex หมด':'เข้าสู่ระบบ Codex','red'];
 if(r.hold&&!spHeld)return [{login:'เข้าสู่ระบบอีกครั้ง',captcha:'ยืนยันตัวตน '+(services[[['ai',r.ai],...usedDests(r).map(k=>[k,r.dest[k].account])].find(([,id])=>state.holds?.[id]==='captcha')?.[0]]||'ในบัญชีที่ใช้'),credit:'เติมเครดิต',phone:'ตรวจมือถือ',target:'เลือกเพจหรือช่องใหม่',template:'เลือกแนวคลิปใหม่'}[r.hold]||'รอคุณแก้ไข','red'];
 if(r.waitingForRun)return ['รอเริ่มงาน · กด Play เพื่อทำต่อ','dim'];
 const away=jobs(r).find(t=>!taskEnded(t)&&t.legs?.ph?.phoneWait&&t.intent!=='hold');
 if(away)return ['Shopee Video · รอมือถือ · ช่องทางอื่นทำต่อได้','orange'];
 const kept=jobs(r).find(t=>!taskEnded(t)&&t.intentNote);
 if(kept)return ['พักไว้ให้ตรวจ · งานจากรุ่นก่อน','dim'];
 const task=jobs(r).find(t=>t.running&&t.stage!=='cancelled')||jobs(r).find(t=>t.error&&!taskEnded(t)&&!(t.stage==='search'&&spBlocked(sp)));
 if(task?.running&&stepMinutes(task)>=LONG_STEP_MINUTES)return ['ขั้นนี้ใช้เวลานานผิดปกติ '+stepMinutes(task)+' นาที','orange'];
 if(task?.running)return [{search:'กำลังค้นหาสินค้า',creative:'กำลังเขียนบทและแคปชัน',render:'กำลังสร้างคลิป',publish:'กำลังโพสต์'}[task.stage],'blue'];
 if(task?.error&&!task.stopped)return ['กำลังแก้ไขอัตโนมัติ','purple'];
 if(jobs(r).some(t=>t.stage!=='cancelled'&&Object.values(t.legs||{}).some(l=>l.state==='check')))return ['รอคุณตรวจว่าโพสต์ขึ้นไหม','orange'];
 if(jobs(r).some(t=>t.stopped&&t.stage==='review'))return ['มีงานหยุดไว้ · รอคุณตัดสินใจ','orange'];
 const pending=jobs(r).find(t=>!taskEnded(t)&&(t.test||r.active));
 if(pending?.parked)return ['พักไว้ · '+pending.parked,'dim'];
 if(pending?.waitingStyles)return ['รอดึงแนวคลิปจาก Server','blue'];
 if(!pending||pending.stage==='search'){
  if(stock)return [(r.active||pending?'':'พักโพสต์ · ')+stockLabel(r),r.active||pending?'green':'dim'];
  if(r.active&&!pending?.test&&r.reserveStatus?.fallback)return ['ใช้สินค้าเก่าได้ '+r.reserveStatus.fallback+' รายการ · '+spWaitLabel(sp),'orange'];
  if(spHeld||sp?.spStatus?.remaining>0)return [spWaitLabel(sp),sp?.spStatus?.remaining>0?'orange':'red'];
 }
 if(pending?.test)return ['รอทำงานต่อ · '+stage(pending),'blue'];
 if(r.active&&!cap('schedule').on)return ['เปิดตามตารางไว้จากรุ่นก่อน · รุ่นนี้ยังไม่เริ่มตามตาราง','dim'];
 return r.active?[r.schedule.auto?'รอรอบถัดไป · เกลี่ยเวลาอัตโนมัติ':'รอรอบถัดไป','green']:['พัก / ยังไม่เริ่ม','dim'];
}
let drawn={tab:'',html:'',menu:''};
const pageHtml=()=>({home:homeView,phones:phonesView,input:inputView,flow:flowView,dashboard}[tab]||featureTabs.find(t=>t.key===tab)?.view||homeView)();
/** Show the page. quiet (the timer): a page that would look the same is left alone, so nothing a person opened, typed
    or is playing is touched. */
function draw(quiet=false){
  const menu=menuHtml(),html=bannersHtml()+pageHtml(),restore=focusKept();
  if(menu!==drawn.menu||tab!==drawn.tab){
    $('.rail').innerHTML=menu;
    $('.rail .active')?.setAttribute('aria-current',sectionOf(tab)===tab?'page':'true');
    $('.school-tools [data-action="settings"]').classList.toggle('active',sectionOf(tab)==='settings');
  }
  if(!quiet||html!==drawn.html||tab!==drawn.tab)pageShow(html);
  drawn={tab,html,menu};
  updateShopeeTimers();
  restore();
  if(tab==='flow')filterRows();
  phonesWatch();
  featureTabs.forEach(t=>t.watch?.());
}
function pageShow(html){
  const same=drawn.tab===tab,videos=same?$$('main video'):[],open=same?$$('main details').map(d=>d.open):[],scroll=same&&$('.scroll')?.scrollLeft||0;
  $('main').innerHTML=html;
  // The same player goes back in, so a clip goes on playing where it was.
  for(const old of videos)$$('main video').find(v=>v!==old&&v.getAttribute('src')===old.getAttribute('src'))?.replaceWith(old);
  const details=$$('main details');
  if(details.length===open.length)details.forEach((d,i)=>d.open=open[i]);
  if($('.scroll'))$('.scroll').scrollLeft=scroll;
}
/** What has the keyboard now, so it can have it again after its element was drawn anew. */
function focusKept(){
  const el=document.activeElement,place=el?.closest?.('nav,main');
  if(!place)return ()=>{};
  const key=el.id?'#'+CSS.escape(el.id):el.dataset.action?'[data-action="'+CSS.escape(el.dataset.action)+'"]':el.matches('.flow-scroll')?'.flow-scroll':'';
  const typed=el.matches('input[type=search]')?[el.value,el.selectionStart,el.selectionEnd]:null;
  return ()=>{
    const next=!el.isConnected&&key&&$(place.localName+' '+key);
    if(!next)return;
    next.focus({preventScroll:true});
    if(typed){next.value=typed[0];next.setSelectionRange(typed[1],typed[2])}
  };
}
function homeView(){
 const ready=required.every(key=>state.accounts.some(a=>a.service===key&&a.connected))&&destinations.some(key=>state.accounts.some(a=>a.service===key&&a.connected));
 const looks=selectableStyles().filter(t=>templatePreviewImage(t)).slice(0,3).map(t=>'<figure><img src="'+esc(templatePreviewImage(t))+'" alt="'+esc(t.name)+'" width="240" height="240"><figcaption>'+esc(t.name)+'</figcaption></figure>').join('')||
  [['ShoppingBag','สินค้า'],['Clapperboard','คลิป AI'],['Upload','ตั้งโพสต์']].map(([i,n])=>'<figure class="home-step-art">'+icon(i)+'<figcaption>'+n+'</figcaption></figure>').join('');
 const steps=[['setup','01','เตรียมเครื่อง','ตรวจโปรแกรมที่ต้องใช้'],['input','02','เชื่อมบัญชี','Shopee · Meta AI · ปลายทาง'],['flow','03','ตั้งชุดแรก','สินค้า · เวลา · แนวคลิป'],['dashboard','04','ติดตามผล','ดูผลแยกทุกปลายทาง']];
 const abilities=[['phoneScan','ตรวจมือถือที่เสียบ USB'],['search','ค้นหาสินค้า Shopee ตามกฎ'],['makeLink','สร้างลิงก์ Affiliate'],['render','สร้างคลิป'],['publishPh','โพสต์ Shopee Video'],['publishFb','โพสต์ Facebook Reels'],['publishYt','โพสต์ YouTube Shorts']];
 // Only while something is still closed or unproven; a finished release needs no list of what it can do.
 const readyNow=state.channel==='final'&&abilities.every(([k])=>cap(k).on)?'':'<section class="block home-now" aria-label="สิ่งที่รุ่นนี้ทำได้ตอนนี้"><h2>รุ่นนี้ทำอะไรได้แล้ว</h2><div class="home-ready">'+abilities.map(([k,t])=>'<span class="'+(cap(k).on?'green':'dim')+'">'+icon(cap(k).on?'CircleCheck':'CircleDashed')+'<span>'+t+(cap(k).on?'':' · <small>ยังไม่เปิดใช้</small>')+'</span></span>').join('')+'</div></section>';
 const cards=state.rows.map(r=>{const [text,color]=status(r);return button('tab:flow',pic(r)+'<span class="grow"><b>'+esc(name(r))+'</b><small class="blockline">'+r.schedule.times.length+' คลิป / วัน · '+daysText(r.schedule)+' · '+(usedDests(r).map(k=>services[k]).join(', ')||'ยังไม่เลือกปลายทาง')+'</small></span><span class="'+color+'">'+dot(color)+esc(text)+'</span>'+icon('ChevronRight'),'home-page')}).join('');
 const need=attentionHtml(3),first=ready?['tab:flow',state.rows.length?' ไปที่ Flow อัตโนมัติ':' ตั้งชุดแรก']:['tab:setup',' เริ่มต้นใช้งาน'];
 return '<section class="hero affiliate-intro home-intro" aria-label="แนะนำ Shopee Affiliate Auto"><div class="home-intro-main"><div class="hero-in"><h1>ทำคลิป Shopee ด้วย AI<br><span class="home-accent">โพสต์ได้ถึง 3 ช่องทาง</span></h1><p>ตั้งกฎสินค้าครั้งเดียว โปรแกรมหาสินค้า สร้างลิงก์ เขียนบท ทำคลิป และโพสต์ลง Facebook, YouTube และ Shopee ตามเวลาที่ตั้งไว้</p><div class="line wrap">'+button(first[0],icon(ready?'Workflow':'Rocket')+first[1],'hot')+button('tab:dashboard',icon('LayoutDashboard')+' ดู Dashboard')+'</div></div><div class="home-motion-preview" aria-label="ตัวอย่างแนวคลิป">'+looks+'</div></div><div class="hero-steps">'+steps.map(([view,n,title,hint])=>button('tab:'+view,'<span class="num">'+n+'</span><b>'+title+'</b><small>'+hint+'</small>','')).join('')+'</div></section>'+
 (need?'<section class="attention-list" aria-label="รอคุณจัดการ"><h2>รอคุณจัดการ</h2>'+need+'</section>':'')+
 '<section class="home-workspace"><div class="pair channels-head"><div><h2>ชุดของฉัน</h2><small>'+state.rows.length+' ชุด · กำลังทำงาน '+state.rows.filter(r=>r.active&&!r.hold&&cap('schedule').on).length+' ชุด</small></div>'+button('tab:flow',icon('Workflow')+' จัดการชุด')+'</div>'+(cards?'<div class="home-pages">'+cards+'</div>':'<div class="home-empty"><span class="symbol">'+icon('Workflow')+'</span><div><h3>ยังไม่มีชุด</h3><small>1 ชุดคือสินค้าหนึ่งแนว กับปลายทางและเวลาโพสต์ของมัน</small></div>'+button(ready?'tab:flow':'tab:setup',ready?'เพิ่มชุดแรก':'เริ่มต้นใช้งาน','hot')+'</div>')+'</section>'+readyNow;
}
function inputAccount(key){
 const rows=state.accounts.filter(a=>a.service===key);
 const selected=rows.find(a=>a.id===inputAccounts[key])||rows.find(a=>a.connected)||rows.at(-1);
 if(selected)inputAccounts[key]=selected.id;
 return selected;
}
const spBlocked=a=>a?.spStatus?.remaining>0||!!a?.spStatus?.hold;
// Keep the HTML identical between the normal state polls. Only the clock text changes.
function updateShopeeTimers(){
 for(const el of $$('[data-sp-wait]')){
  const left=acct(el.dataset.spWait)?.spStatus?.remaining||0;
  const clock=[Math.floor(left/3600),Math.floor(left/60)%60,left%60].map(n=>String(n).padStart(2,'0')).join(':');
  el.textContent=left>0?'เหลือ '+clock:'ครบเวลาพักแล้ว';
 }
}
function shopeeNotice(a){
 const sp=a?.spStatus;
 if(!sp)return '';
 const shared=sp.shared?'<span class="blockline">ใช้เวลาพักร่วมกับรายการอื่นของบัญชี Shopee เดียวกัน</span>':'';
 if(sp.remaining>0)return '<small class="connection-detail orange blockline"><b>โปรแกรมพักค้นหาและสร้างลิงก์ใหม่</b>'+
  '<span class="blockline">'+esc(sp.reason)+'</span>ลองได้อีกครั้ง '+esc(dayTime(sp.until))+' (เวลาไทย)'+
  ' · <span role="timer" data-sp-wait="'+esc(a.id)+'"></span>'+shared+'</small>'+
  (sp.canVerifyNow?button('verifyNow:'+a.id,'รีเซ็ตเวลาพักส่วนเพิ่มและเปิดยืนยัน 1 ครั้ง','hot',!!a.progress):'');
 if(sp.hold)return '<small class="connection-detail orange blockline">'+esc(spWaitLabel(a))+shared+'</small>';
 return shared?'<small class="connection-detail">'+shared+'</small>':'';
}
function shopeeCheck(sp,key,label){
 const check=sp[key];
 const [iconName,tone]=({ok:['CircleCheck','green'],error:['CircleX','red'],wait:['Clock','orange']})[check?.state]||['CircleDashed','dim'];
 const stamp=check?.at?' · '+dayTime(check.at):'';
 const detail=check?.state==='wait'&&check.text===sp.reason?(sp.remaining>0?'พักชั่วคราว':sp.listDenied?'พักคำขอใหม่':'รอตรวจบัญชี'):check?.text;
 return '<li class="'+tone+'">'+icon(iconName)+'<span><b>'+label+'</b><small>'+esc((detail||'ยังไม่ได้ตรวจจากงานจริง')+stamp)+'</small></span></li>';
}
function connectionStatus(a){
 if(a?.spStatus?.remaining>0)return 'พักค้นหาชั่วคราว';
 if(['challenge','verification','loginRequired'].includes(a?.progress))return spWaitLabel(a);
 if(a?.progress)return a.progress.startsWith('pages:')?'กำลังโหลดเพจ':a.progress==='checking'?'กำลังตรวจ':'กำลังเชื่อมต่อ';
 if(a?.standIn)return 'บัญชีจำลองเดิม';
 if(a?.spStatus?.hold)return spWaitLabel(a);
 if(!a?.connected)return a?.checks?.signedIn?.ok===false?'หลุดจากระบบ':'ยังไม่เชื่อม';
 if(!a.fresh)return 'ยังไม่ได้ตรวจใหม่';
 if(a.spStatus)return 'ล็อกอินแล้ว';
 const held=Object.entries(a.checks||{}).some(([k,c])=>k!=='signedIn'&&c.ok===false);
 return held?'ล็อกอินแล้ว · ยังใช้งานไม่ได้':'ล็อกอินแล้ว';
}
function accountOptionLabel(a){
 const who=a.accountName||a.email||a.name;
 return (a.connected&&a.fresh&&!a.progress&&!spBlocked(a)?'✓ ':'')+who+(a.name&&a.name!==who?' ('+a.name+')':'')+' · '+connectionStatus(a);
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
 let note='เลือกเพจของแต่ละชุดที่หน้า Flow อัตโนมัติ';
 if(account.pagesUnresolved)note='กำลังตรวจรหัสเพจเพิ่มเติม '+account.pagesUnresolved+' รายการ';
 else if(account.pagesScanComplete===false)note='รายการอาจยังโหลดไม่ครบ กรุณาอัปเดตเพจอีกครั้ง';
 const gone=(account.pagesGone||[]).filter(p=>state.rows.some(r=>r.dest.fb.account===account.id&&r.dest.fb.page===p.id));
 const goneNote=gone.length?'<small class="orange" role="alert">'+icon('TriangleAlert')+' ไม่พบเพจ '+esc(gone.map(p=>p.name||p.id).join(', '))+' แล้ว · ชุดที่ใช้เพจนี้จะไม่โพสต์ เลือกเพจใหม่ที่หน้า Flow</small>':'';
 return '<div class="connection-pages-summary"><div class="pair"><span>'+icon('Workflow')+' <b>'+count+' เพจ</b></span>'+button('reloadPages:'+account.id,icon('RefreshCw')+' อัปเดตเพจ','bare',!!account.progress||!account.connected)+'</div><small>'+note+'</small>'+goneNote+'</div>';
}
function connectionCard(key){
 const rows=state.accounts.filter(a=>a.service===key),selected=inputAccount(key);
 if(key==='ph')return phoneSummaryCard();
 const sp=selected?.spStatus,paused=sp?.remaining>0;
 const tone=selected?.connected&&selected.fresh&&!selected.progress&&!spBlocked(selected)?'green':'orange';
 const connectOff=cap(connectCap[key]);
 const uses={sp:capNote('search')+capNote('makeLink'),ai:capNote('render','สร้างคลิป'),fb:capNote('publishFb','โพสต์'),yt:capNote('publishYt','โพสต์')}[key];
 const hint={sp:'ค้นหาสินค้าและสร้างลิงก์สั้น Affiliate',ai:'สร้างคลิปสินค้าแนวตั้ง 9:16',fb:'ลง Reels ของเพจ พร้อมแปะลิงก์',yt:'ลง Shorts ของช่อง พร้อมแปะลิงก์',ph:'ลง Shopee Video พร้อมปักสินค้า'}[key];
 const stale=selected?.connected&&!selected.fresh&&!selected.progress?'ผลตรวจมาจากการเปิดโปรแกรมครั้งก่อน'+(selected.checkedAt?' ('+new Date(selected.checkedAt).toLocaleString('th-TH',{dateStyle:'short',timeStyle:'short',timeZone:'Asia/Bangkok'})+')':'')+' กดเข้าสู่ระบบอีกครั้งเพื่อตรวจใหม่':'';
 const detail=spBlocked(selected)&&!selected.progress?'':connectionText(selected)||stale;
 // Each part on its own: signed in, and what that sign-in can do. A pass from an earlier launch is not shown as a pass.
 const parts={sp:[['signedIn','เข้าสู่ระบบ'],['links','สร้างลิงก์ได้']],ai:[['signedIn','เข้าสู่ระบบ'],['make','สร้างคลิปได้']],fb:[['signedIn','เข้าสู่ระบบ'],['post','โพสต์ลงเพจได้']],yt:[['signedIn','เข้าสู่ระบบ'],['post','โพสต์ลงช่องได้']]}[key];
 const part=([k,label])=>{const c=selected.checks?.[k],known=c&&(c.ok===false||selected.fresh);const [i,t]=!known?['CircleDashed','dim']:c.ok?['CircleCheck','green']:['CircleX','red'];return '<li class="'+t+'">'+icon(i)+'<span><b>'+label+'</b><small>'+esc(!known?(c?'ผลจากการเปิดโปรแกรมครั้งก่อน · ยังไม่ได้ตรวจใหม่':'ยังไม่ได้ตรวจ'):c.ok?'ผ่าน · ตรวจเมื่อ '+(c.at?at(c.at)+' น.':''):c.reason)+'</small></span></li>'};
 const checks=selected&&!selected.standIn?'<ul class="phone-check-list" aria-label="ผลตรวจบัญชี">'+
  (sp?part(parts[0])+shopeeCheck(sp,'search','ค้นหาสินค้า')+shopeeCheck(sp,'link','สร้างลิงก์ Affiliate'):parts.map(part).join(''))+'</ul>':'';
 const channel=key==='yt'&&selected?.channel?'<small class="connection-hint">ช่องที่โพสต์ · '+esc(selected.channel.name)+(selected.channels?.length>1?' · บัญชีนี้มี '+selected.channels.length+' ช่อง เลือกช่องได้ที่ปลายทางในหน้า Flow':'')+'</small>'+button('reloadPages:'+selected.id,icon('RefreshCw')+' อัปเดตรายชื่อช่อง','bare',!!selected.progress||!connectOff.on):'';
 return '<section class="social-account-card connection-card '+(selected?.connected?'selected':'')+'" aria-label="บัญชี '+services[key]+'">'+
 '<div class="pair connection-card-head"><h3>'+services[key]+'</h3><span class="connection-state '+tone+'" role="status">'+dot(tone)+connectionStatus(selected)+'</span></div>'+
 '<small class="connection-hint">'+hint+'</small>'+
 '<label for="input-'+key+'">'+(key==='ph'?'มือถือ Android ที่เสียบสาย USB':key==='yt'?'ช่อง YouTube':'อีเมล / บัญชี '+services[key])+'</label><select id="input-'+key+'" data-input-account="'+key+'"><option value="" disabled '+(!selected?'selected':'')+'>'+(key==='ph'?'เลือกมือถือ':key==='yt'?'เลือกช่อง':'เลือกบัญชี '+services[key])+'</option>'+
 rows.map(a=>opt(a.id,accountOptionLabel(a),selected?.id)).join('')+'</select>'+
 (key==='fb'?facebookPageSummary(selected):key==='ph'?phoneSummary(selected):'')+channel+checks+shopeeNotice(selected)+
 (detail?'<small class="connection-detail orange" role="status">'+esc(detail)+'</small>':'')+uses+(connectOff.on?(connectOff.note?'<small class="connection-cap">'+esc(connectOff.note)+'</small>':''):capNote(connectCap[key]))+
 '<div class="line connection-actions">'+
 (selected?button('connect:'+selected.id,selected.progress?'กำลังเชื่อมต่อ…':sp&&(selected.connected||sp.hold==='captcha'||sp.listDenied)?'เปิด Shopee เพื่อตรวจบัญชี':selected.connected?'เข้าสู่ระบบอีกครั้ง':'เข้าสู่ระบบ',selected.connected&&selected.fresh&&!sp?.hold?'':'hot',!!selected.progress||!connectOff.on||paused):'')+
 button('addAccount:'+key,icon('Plus')+' เพิ่มบัญชี','',!connectOff.on)+'</div>'+
 '<div class="pair connection-card-foot"><small>'+(selected?.source?'จาก '+esc(selected.source)+' · ใช้โปรไฟล์ที่ล็อกอินไว้แล้ว':selected?'Chrome ของบัญชีนี้ในโปรแกรมนี้':'ยังไม่มีบัญชี')+'</small>'+
 '<span class="line">'+(selected?.connected?button('accountRecheck:'+selected.id,icon('RefreshCw')+' ตรวจอีกครั้ง','bare',!!selected.progress||!connectOff.on||spBlocked(selected)):'')+
 (selected?button('deleteAccount:'+selected.id,icon('Trash2')+' ลบบัญชี','bare red'):'')+'</span></div></section>';
}
function inputView(){
 const linked=key=>state.accounts.some(a=>a.service===key&&a.connected&&(key==='ph'?a.serial:a.fresh));
 const need=required.filter(linked).length,dest=destinations.filter(linked).length;
 const group=(title,hint,keys)=>'<div class="connection-group"><h3>'+title+'</h3><small>'+hint+'</small></div><div class="affiliate-connections">'+keys.map(connectionCard).join('')+'</div>';
 return '<div class="pair heading account-heading"><div><h1>เชื่อมต่อบัญชี</h1><small>กดเข้าสู่ระบบ แล้วล็อกอินเองในหน้าต่าง Chrome ของบัญชีนั้น (โปรแกรมไม่เห็นรหัสผ่าน) จากนั้นเลือกบัญชีและปลายทางในแต่ละชุดที่หน้า Flow อัตโนมัติ</small></div>'+
 (state.removedAccounts?.length?button('removedAccounts',icon('Trash2')+' บัญชีที่ลบ','bare'):'')+'</div>'+
 group('ต้องเชื่อม','ใช้หาสินค้าและสร้างคลิป',required)+group('ปลายทาง','เชื่อมอย่างน้อย 1 ช่องทาง',destinations)+
 '<div class="pair end connection-footer"><div class="line">'+button('tab:home','กลับหน้าแรก')+'<small>'+icon('CircleCheck')+' ตรวจแล้วในรอบนี้ · ต้องเชื่อม '+need+' จาก 2 · ปลายทาง '+dest+' จาก 3</small></div>'+button('tab:flow','ถัดไป → ตั้งค่า Flow','hot')+'</div>';
}
function flowView(){
 const top=title('Flow อัตโนมัติ','Auto Agent หาสินค้า ทำคลิป และโพสต์ให้ตามตารางของแต่ละชุด · เวลาไทย','<span class="line wrap">'+button('flowTools',icon('ShoppingBag')+' สินค้าและคลิป')+button('add',icon('Plus')+' เพิ่มชุด','hot')+'</span>');
 if(!state.rows.length)return top+empty('ยังไม่มีชุดใน Flow','1 ชุดคือสินค้าหนึ่งแนว กับปลายทางและเวลาโพสต์ของมัน',button('add',icon('Plus')+' เพิ่มชุดแรก','hot'));
 const columns=[
  ['order','#','#'],['profile','ชุด',icon('CircleUserRound')],['sp','Shopee','SP'],
  ['dest','ปลายทาง',icon('Upload')],['schedule','คลิป/วัน',icon('Clock')],['rules','สินค้า',icon('ListFilter')],
  ['format','คลิป',icon('Video')],['templates','แนวคลิป',icon('Images')],['styles','สไตล์','Aa'],
  ['results','ผลลัพธ์',icon('Eye')],['activity','กำลังทำอะไรอยู่',icon('Activity')],['play','Play',icon('Play')],['delete','ลบ',icon('Trash2')]
 ];
 const headers=columns.map(([key,label,short])=>
  '<th scope="col" data-field="'+key+'" aria-label="'+label+'" title="'+label+'"><span class="flow-label">'+label+'</span><span class="flow-short" aria-hidden="true">'+short+'</span></th>'
 ).join('');
 const labels={profile:'แก้รูปโปรไฟล์และชื่อ',sp:'เลือกบัญชี Shopee Affiliate',dest:'เลือกปลายทาง',schedule:'จำนวนคลิปต่อวัน',rules:'กฎสินค้า',format:'รูปแบบคลิป',templates:'เลือกแนวคลิป',styles:'เลือกสไตล์แคปชัน',results:'ดูผลลัพธ์',activity:'กำลังทำอะไรอยู่',play:'เริ่มหรือพัก Flow',delete:'ลบชุด'};
 return top+'<div class="pair tools flow-tools"><label class="search">'+icon('Search')+'<input id="search" aria-label="ค้นหาชุด" placeholder="ค้นหาชุดหรือเพจ" value="'+esc(query)+'"></label><select id="filter" aria-label="กรองสถานะ">'+[['','ทุกสถานะ'],['active','กำลังทำงาน'],['paused','พักงาน'],['hold','รอคุณแก้ไข']].map(([v,n])=>opt(v,n,filter)).join('')+'</select><small id="count"></small></div><div class="scroll flow-scroll" role="region" aria-label="ตารางตั้งค่า Flow" tabindex="0"><table class="flow"><thead><tr>'+headers+'</tr></thead><tbody>'+state.rows.map((r,i)=>{
 const cell=(action,text,cls='',detail='')=>{
  const label=esc(labels[action]+(detail?': '+detail:'')+' · '+name(r));
  return '<td data-field="'+action+'"><button type="button" data-action="'+action+':'+esc(r.id)+'" class="cell '+cls+'" aria-label="'+label+'" title="'+label+'">'+text+'</button></td>';
 };
 const choice=(key,value,placeholder='เลือก')=>cell(key,'<span>'+esc(value||placeholder)+'</span>'+icon('ChevronDown'),value?'chosen':'',value||'ยังไม่เลือก');
 const [s,color]=status(r),resultCount=jobs(r).filter(t=>t.video||isPosted(t)).length,used=usedDests(r);
 const style=r.custom?'เขียนเอง':r.styles.length>1?r.styles.length+' สไตล์':r.styles[0];
 const preview=thumb(r.designs.find(id=>design(id)));
 const template=preview?preview+(r.designs.length>1?'<span class="extra-count">+'+(r.designs.length-1)+'</span>':''):'<span>เลือก</span>'+icon('ChevronDown');
 return '<tr><td data-field="order"><span>'+String(i+1).padStart(2,'0')+'</span></td>'+cell('profile',pic(r)+'<span>'+esc(name(r))+'</span>','profile')+
 choice('sp',acct(r.sp)?.name)+
 cell('dest',destinations.map(key=>'<i class="dest '+(!r.dest[key].on?'':destReady(r,key)?'on':'warn')+'">'+destIcon(key)+'</i>').join(''),'dests',used.map(key=>destName[key]+' '+(destTarget(r,key)||'ยังไม่เลือก')).join(', ')||'ยังไม่เลือก')+
 cell('schedule','<b>'+r.schedule.times.length+'</b>','',r.schedule.times.length+' คลิป · '+daysText(r.schedule))+
 cell('rules',icon('ListFilter')+'<span>'+((r.productRules||r.rule)?'ตั้งกฎ':'+ กฎ')+'</span>',(r.productRules||r.rule)?'chosen':'',(r.productRules?.terms||r.rule||'').slice(0,300))+
 cell('format',icon('Video')+'<span>'+clipLength(r)+'</span>','','คลิปแนวตั้ง 9:16 · '+clipLength(r))+
 cell('templates',template,'',(r.designs.map(id=>design(id)?.name||(id.startsWith('my_')?'แนวที่ถูกลบแล้ว':catalogWaiting()?'กำลังโหลดแนวคลิป':'แนวที่ถูกถอนแล้ว')).join(', ')||'ยังไม่เลือก')+(r.autoTemplates?' · ใช้แนวใหม่เอง':''))+
 cell('styles','<span>'+esc(style||'เลือก')+'</span>'+icon('ChevronDown'),style?'chosen':'',r.custom.slice(0,300)||r.styles.join(', ')||'ยังไม่เลือก')+
 cell('results','<span>'+resultCount+'</span>','',String(resultCount))+cell('activity',dot(color)+'<span>'+esc(s)+'</span>',color,s)+cell('play',icon(r.active?'Pause':'Play'),'run')+
 cell('delete',icon('Trash2'),'trash')+'</tr>';
 }).join('')+'</tbody></table></div><div class="pair bottom flow-bottom">'+button('add',icon('Plus')+' เพิ่มชุด','bare orange')+'<small>กดจำนวนคลิปเพื่อเลือกหรือบันทึก Preset · กดสถานะเพื่อติดตามการทำงาน</small></div>';
}
function filterRows(){
 let count=0;
 $$('.flow tbody tr').forEach((tr,i)=>{const r=state.rows[i],group=status(r)[1]==='red'?'hold':r.active?'active':'paused';
 tr.hidden=![name(r),acct(r.sp)?.name,...usedDests(r).map(key=>destTarget(r,key))].join(' ').toLowerCase().includes(query.toLowerCase())||(filter&&filter!==group);
 if(!tr.hidden)count++});
 if($('#count'))$('#count').textContent=count+' จาก '+state.rows.length+' ชุด';
}
async function saveRow(value){await act('row',{id:current.id,value});modal.close();notify('บันทึกแล้ว')}
function field(label,id,value,type='text',extra=''){return '<label>'+label+'<input id="'+id+'" type="'+type+'" value="'+esc(value)+'" '+extra+'></label>'}
const productRuleDefaults=r=>({...ppLater,terms:'',avoid:'',min:null,max:null,rate:r.commission||0,payout:0,order:'payout',pick:'first',repeat:r.repeat??7,...(r.productRules||{})});
function productRulesFromFields(){
 const optional=id=>$(id).value===''?null:Number($(id).value);
 return {terms:$('#product-terms').value.trim(),avoid:$('#product-avoid').value.trim(),min:optional('#product-min'),max:optional('#product-max'),
  rate:Number($('#commission').value)||0,payout:Number($('#product-payout').value)||0,order:$('#product-order').value,pick:$('#product-pick').value,repeat:Number($('#repeat').value),extra:$('#product-extra').checked,
  ...ppReadMore('#product-'),repeatDest:optional('#product-repeat-dest')};
}
function productRulesValid(report=false){
 const wrong=ppFormProblem('#productRulesForm','#product-'),line=$('#productRuleError');
 line.textContent=wrong?.text||'';line.hidden=!wrong;
 if(report&&wrong)wrong.el.focus();
 return !wrong;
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
function drawProductPreview(){
 if(!$('#productRulesForm'))return;
 const rules=productRulesFromFields(),valid=productRulesValid();
 $('[data-action="saveRules"]').disabled=!valid;
 const note=$('#product-orderNote');note.textContent=ppOrderNote(rules.order);note.hidden=!note.textContent;
 // The same judgement and order as the queue's own search, over the last saved result (products.js).
 const items=Array.isArray(productPreview.items)?productPreview.items:[],results=items.map(item=>{const [rule,why]=ppVerdict(item,rules,productPreview.blocked);return {...item,localRule:rule,localReason:why}});
 const accepted=ppRank(results.filter(item=>!item.localReason),rules.order),rejected=results.filter(item=>item.localReason);
 for(const [key,list] of [['pass',accepted],['reject',rejected]]){
  const b=$('[data-action="productPreview:'+key+'"]');
  b.textContent=(key==='pass'?'ผ่านกฎ ':'ไม่ผ่าน ')+list.length;
  b.setAttribute('aria-pressed',String(productPreviewFilter===key));
 }
 const shown=productPreviewFilter==='pass'?accepted:rejected;
 const summary=productPreview.updatedAt?'ผลค้นหาล่าสุด · '+at(productPreview.updatedAt):'ผลค้นหาล่าสุด';
 $('#productPreviewSource').textContent=items.length?summary:'ข้อมูลจากบัญชี Shopee ของชุดนี้';
 $('#productPreviewMessage').textContent=items.length?'ผลจากการค้นหาครั้งก่อน · รอบถัดไปจะใช้กฎที่บันทึกใหม่':productPreview.message||'ผลคัดสินค้าจะปรากฏเมื่อระบบค้นหาครั้งแรก';
 $('#productPreviewRemoved').innerHTML=ppRemovedHtml(ppRemoved(rejected,item=>item.localRule),items.length);
 $('#productPreviewItems').innerHTML=shown.length?'<div class="product-preview-row product-preview-head"><span>สินค้า</span><span>ราคา</span><span>คอม</span><span>รับต่อชิ้น</span></div>'+shown.map((item,i)=>{
  const mark=productPreviewFilter==='pass'?(rules.pick==='first'&&i===0?'เลือกก่อน':rules.pick==='all'||rules.pick==='top'&&i<3?'อยู่ในชุดสุ่ม':''):'';
  return '<div class="product-preview-row"><div class="product-preview-name">'+productPreviewImage(item)+'<span>'+esc(item.name||'สินค้า')+(mark?'<small class="orange">'+mark+'</small>':'')+(!item.localReason&&typeof item.score==='number'&&rules.order==='balanced'?'<small>คะแนนรวม '+item.score.toFixed(1)+' / 100</small>':'')+'</span></div><span>'+productMoney(item.price)+'</span><span>'+(typeof item.rate==='number'?esc(item.rate)+'%':'—')+'</span><span class="green">'+productMoney(item.payout)+'</span>'+(item.localReason?'<small class="product-preview-reason">'+esc(item.localReason)+'</small>':'')+'</div>';
 }).join(''):'<p class="product-preview-empty">'+(items.length?(productPreviewFilter==='pass'?'ยังไม่มีสินค้าผ่านกฎที่ตั้งไว้':'ไม่มีสินค้าที่ถูกตัดออก'):'ยังไม่มีผลค้นหา')+'</p>';
}
async function rulesView(){
 const row=current,editDraft=draft,s=productRuleDefaults(row);
 draft.productRules=s;productPreview={items:[],message:'กำลังอ่านผลค้นหาล่าสุด…'};productPreviewFilter='pass';
 popup('ค้นหาสินค้า','<div class="stack" id="productRulesForm"><small class="product-source">'+icon('Search')+' Shopee Affiliate</small><div class="product-rule-fields product-rule-terms">'+
  field('คำค้น · หลายคำเลือกจากคำใดคำหนึ่ง คั่นด้วยจุลภาค','product-terms',s.terms,'text','maxlength="2000" placeholder="เว้นว่างเพื่อค้นหาทุกสินค้า"')+
  field('คำที่ไม่ต้องการ','product-avoid',s.avoid,'text','maxlength="2000" placeholder="เช่น อะไหล่, เครื่องสำอาง"')+'</div>'+
  '<div class="product-rule-fields product-rule-numbers">'+field('ราคาต่ำสุด (฿)','product-min',s.min,'number','min="0" step=".01" placeholder="ไม่จำกัด"')+field('ราคาสูงสุด (฿)','product-max',s.max,'number','min="0" step=".01" placeholder="ไม่จำกัด"')+field('คอมขั้นต่ำ (%)','commission',s.rate||'','number','min="0" max="100" step=".01" placeholder="ไม่จำกัด"')+field('คอมขั้นต่ำ (฿)','product-payout',s.payout||'','number','min="0" step=".01" placeholder="ไม่จำกัด"')+'</div>'+
  ppMoreFields('product-',s,field('ไม่ซ้ำในชุด (วัน)','repeat',s.repeat,'number','min="0" max="3650" step="1" required')+field('ไม่ซ้ำในปลายทาง (วัน)','product-repeat-dest',s.repeatDest,'number','min="0" max="3650" step="1" placeholder="เท่ากับในชุด"'),
   '<small class="pp-note">ปลายทางคือเพจ ช่อง หรือมือถือเครื่องเดียวกัน นับรวมทุกชุด · เว้นว่างใช้จำนวนวันเดียวกับในชุด · 0 คือใช้ซ้ำได้</small>')+
  '<div class="product-rule-fields product-rule-two"><label>เรียงสินค้าที่ผ่านกฎ<select id="product-order">'+ppOrders.map(([id,label])=>opt(id,label,s.order)).join('')+'</select></label><label>เลือกต่อโพสต์<select id="product-pick">'+[['first','อันดับแรก'],['top','สุ่ม 3 อันดับแรก'],['all','สุ่มจากที่ผ่าน']].map(([id,label])=>opt(id,label,s.pick)).join('')+'</select></label></div><small id="product-orderNote" class="pp-note" hidden></small>'+
  '<div class="pp-checks"><label class="rule-check"><input type="checkbox" id="product-extra" '+(s.extra?'checked':'')+'> เฉพาะสินค้าค่าคอมพิเศษของ Shopee</label>'+ppStockField('product-',s)+'</div>'+
  '<small id="productRuleError" role="alert" class="red" hidden></small><section class="product-results"><div class="pair product-results-head"><div><h3>ผลคัดสินค้า</h3><small id="productPreviewSource"></small></div><div class="product-result-tabs">'+button('productPreview:pass','ผ่านกฎ')+button('productPreview:reject','ไม่ผ่าน')+'</div></div><small id="productPreviewMessage" role="status"></small><div id="productPreviewRemoved"></div><div id="productPreviewItems" aria-live="polite"></div></section></div>',footer('saveRules','บันทึกกฎ'));
 modal.classList.add('product-rules-dialog');
 drawProductPreview();
 try{
  const [data,lists]=await Promise.all([fetchJSON('/api/product-preview?row='+encodeURIComponent(row.id)),fetchJSON('/api/product-lists')]);
  if(draft!==editDraft||!modal.open||!$('#productRulesForm'))return;
  productPreview={...data,blocked:ppBlockedBy(lists)};ppLearn(data.items);
  $('#product-cats').innerHTML=ppCategoryChips(ppReadMore('#product-').categories);drawProductPreview();
 }catch(error){
  if(draft!==editDraft||!modal.open||!$('#productRulesForm'))return;
  productPreview={items:[],message:'อ่านผลค้นหาล่าสุดไม่ได้ · '+error.message};drawProductPreview();
 }
}
function safeRenderedImage(task){
 return /^[a-f0-9]{32}$/.test(task?.id)&&task.image==='/media/'+task.id+'/image.png'?task.image:'';
}
function templatePreviewImage(template){
 if(!template?.preview||template.source==='bundled')return '';
 if(template.mine)return tcPhoto(template.preview);
 try{
  const url=new URL(template.preview,location.href);
  const cached=url.origin===location.origin&&url.pathname==='/api/template-preview'&&/^tpl_[a-f0-9]{12}$/.test(url.searchParams.get('id')||'');
  return !url.username&&!url.password&&(url.protocol==='https:'||cached||(url.origin===location.origin&&url.pathname.startsWith('/assets/')))?url.href:'';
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

function templateSeconds(t){
 return t.video?[t.video.seconds]:t.lengths?.length?t.lengths:[10,20,30];
}
function clipLength(row){
 const chosen=row.designs.map(design).filter(Boolean);
 if(!chosen.length)return 'ตามเทมเพลต';
 if(chosen.length!==row.designs.length||row.autoTemplates)return 'ตามเทมเพลต';
 const seconds=[...new Set(chosen.flatMap(templateSeconds))].sort((a,b)=>a-b);
 if(seconds.length===1)return lengthName(seconds[0]);
 if(row.length!=='auto'&&chosen.every(t=>!t.video))return lengthName(row.length)+' (เดิม)';
 return 'ตามเทมเพลต';
}
function formatView(){
 const chosen=draft.designs.map(design).filter(Boolean);
 const allowed=[...new Set(chosen.flatMap(templateSeconds))].sort((a,b)=>a-b);
 const timing=!chosen.length?'เลือกแนวคลิปใน Flow เพื่อดูความยาว':
  draft.autoTemplates||chosen.length!==draft.designs.length?'ใช้ความยาวของเทมเพลตที่ถูกเลือกในแต่ละงาน':
  allowed.length===1?'ล็อกไว้ที่ '+allowed[0]+' วินาที':'AI เลือกตามแนวที่ใช้ · '+allowed.join(' / ')+' วินาที';
 const oldLength=draft.length!=='auto'&&chosen.some(t=>!t.video)?'<small class="orange">เดิมตั้งไว้ '+esc(draft.length)+' วินาที เมื่อบันทึกจะใช้ความยาวตามเทมเพลต</small>':'';
 const used=usedDests(draft);
 formatDest=used.includes(formatDest)?formatDest:used[0]||'fb';
 const places=key=>key==='ph'?'<div class="format-fixed">'+icon('CircleCheck')+'<span><b>ปักสินค้าในคลิป</b><small>ใช้ลิงก์ Affiliate ของชุดนี้</small></span></div>':
  '<div class="format-placements">'+['comment','caption'].map(value=>'<button type="button" class="format-placement" data-action="linkPlacement:'+key+':'+value+'" aria-pressed="false">'+placementIcon(value)+'<span><b>'+(key==='yt'&&value==='caption'?'คำอธิบาย':placementName(value))+'</b></span><span class="format-radio" aria-hidden="true"></span></button>').join('')+'</div>'+(key==='yt'?'<small>ลิงก์ใน Shorts กดไม่ได้ ผู้ชมต้องคัดลอกไปเปิดเอง</small>':'');
 popup('รูปแบบคลิป','<div class="format-layout"><div class="stack"><div class="format-summary"><span>'+icon('Video')+' คลิปแนวตั้ง</span><b>9:16</b></div><section class="clip-timing"><h3>ความยาวตามเทมเพลต</h3><p>'+esc(timing)+'</p>'+oldLength+'</section><section><h3>วางลิงก์ Affiliate ที่ไหน</h3>'+
 (used.length?used.map(key=>'<div class="format-dest"><b>'+destIcon(key)+' '+destName[key]+'</b>'+places(key)+'</div>').join(''):'<p>เลือกปลายทางของชุดนี้ก่อน</p>')+'</section></div>'+(used.length?'<section class="format-side"><div class="segments">'+used.map(key=>button('formatDest:'+key,services[key].replace('มือถือ ',''))).join('')+'</div><div id="formatPhone"></div></section>':'')+'</div>',footer('saveFormat','บันทึกรูปแบบ'));
 modal.classList.add('format-dialog');drawFormat();
 const clip10=document.createElement('section');
 clip10.hidden=true;
 clip10.innerHTML='<h3>วิดีโอ 10 วิ · Meta AI พูดไทย</h3><p><small>สร้างคลิปแยกจากคิวโพสต์ ดูตัวอย่างและดาวน์โหลด MP4 ได้</small></p>'+
  button('video10:'+current.id,'เปิดวิดีโอ 10 วิ');
 modal.querySelector('.format-layout > .stack').append(clip10);
 if(window.MetaClip10)clip10Api('options',{rowId:current.id}).then(found=>{
  if(found.templates?.length||found.jobs?.length)clip10.hidden=false;
 }).catch(()=>{});
}
function clip10Api(op,payload={}){
 const upload=op==='image'||op==='photo';
 return fetchJSON(upload?'/api/clip10/upload':'/api/action',{method:'POST',
  headers:{'Content-Type':'application/json','X-App-Token':token},
  body:JSON.stringify(upload?{op,...payload}:{action:'clip10',op,...payload})},60000);
}
function drawFormat(){
 if(!$('#formatPhone'))return;
 $$('[data-action^="linkPlacement:"]').forEach(b=>{const [,key,value]=b.dataset.action.split(':');b.setAttribute('aria-pressed',String(linkPlacement(draft,key)===value))});
 $$('[data-action^="formatDest:"]').forEach(b=>b.setAttribute('aria-pressed',String(formatDest===b.dataset.action.split(':')[1])));
 const task=formatSource(current),link=task?.affiliate||'s.shopee.co.th/ตัวอย่าง',caption=task?.creative?.captions?.[formatDest]||'ตัวอย่างแคปชันแนะนำสินค้า';
 const inCaption=linkPlacement(draft,formatDest)==='caption';
 $('#formatPhone').innerHTML='<div class="phone-frame">'+(task?'<img src="'+esc(task.image)+'" alt="ภาพจากคลิปล่าสุด">':'<div class="phone-empty">'+icon('Video')+'<small>คลิปแรกจะแสดงที่นี่</small></div>')+'<div class="phone-text"><b>'+esc(destTarget(draft,formatDest)||name(current))+'</b><p>'+esc(caption)+(formatDest!=='ph'&&inCaption?'<br><span class="format-example-link">'+esc(link)+'</span>':'')+'</p>'+(formatDest==='ph'?'<div class="phone-product">'+icon('Link2')+'<span>'+esc(task?.product?.name||'สินค้าที่ปักไว้')+'</span></div>':'')+'</div></div>'+(formatDest!=='ph'&&!inCaption?'<div class="phone-comment"><b>'+esc(destTarget(draft,formatDest)||name(current))+'</b><span class="format-example-link">'+esc(link)+'</span></div>':'')+'<small>'+(task?'คลิปล่าสุดของชุดนี้':'ตัวอย่างการแสดงผล')+'</small>';
}
function chooseAccounts(key){
 popup('เลือกบัญชี '+services[key],'<div class="stack">'+state.accounts.filter(a=>a.service===key&&a.connected).map(a=>button('selectAccount:'+a.id,esc(a.name)+(current[key]===a.id?icon('Check'):''),'choice')).join('')+button('tab:input','＋ เชื่อมบัญชีเพิ่มเติม')+'</div>');
 connection=key;
}
function reuseProductForm(r,off){
 const saved=jobs(r).filter(t=>t.config?.sp===r.sp&&t.product?.linkCheck==='same'&&t.affiliate&&!t.slim).reverse();
 if(!saved.length)return '';
 const options=saved.map(t=>opt(t.id,dayTime(t.at)+' · '+t.product.name,'')).join('');
 return '<details><summary>ใช้สินค้าที่มีลิงก์ยืนยันแล้ว</summary><div class="stack"><label>สินค้าจากชุดนี้<select id="verifiedProduct">'+opt('','เลือกสินค้า','')+options+'</select></label>'+
  '<small>ใช้สินค้าที่เลือกซ้ำได้โดยไม่ค้นหาหรือสร้างลิงก์ใหม่ ใช้เทมเพลตและปลายทางของชุดนี้</small>'+
  button('reuseProduct',icon('Play')+' สร้างคลิปใหม่และโพสต์จริง 1 ครั้ง','choice',!!off)+'</div></details>';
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
 if(action==='templates')return openStyles();
 if(action==='styles')return picker(action);
 if(action==='results')return results(r);
 if(action==='activity')return activity(r);
 if(action==='play'){
  const pending=jobs(r).find(t=>t.test&&!terminal(t))||jobs(r).find(t=>!terminal(t)),busy=jobs(r).some(t=>t.running);
  const notice=state.runtimeMode==='settings'?'<p class="modal-notice is-error" role="alert">ขณะนี้เปิดเฉพาะหน้าตั้งค่า ยังเริ่มงานไม่ได้</p>':pending?'<p class="modal-notice">มีคิวเดิมที่ขั้น '+esc(stage(pending))+' การเริ่มใหม่จะหยุดคิวค้างและค้นสินค้าใหม่ เก็บประวัติและโพสต์ที่ส่งแล้วไว้'+(busy?' โดยรอขั้นตอนปัจจุบันจบก่อน':'')+'</p>':'';
  launchRequestId=crypto.randomUUID();
  const why=text=>text?'<small class="connection-cap" role="note">'+icon('TriangleAlert')+' '+esc(text)+'</small>':'';
  const runOff=cap('schedule').reason,publishOff=publishBlock(r),lookOff=firstOff(['search','makeLink']),clipOff=lookOff||firstOff(['creative','render']);
  const supply=r.reserveTarget?'<p class="modal-notice">'+esc(stockLabel(r))+
   ' · เมื่อเปิดตามตาราง โปรแกรมจะค้นหาและสร้างลิงก์จริงเพื่อเติมคลังระหว่างรอทุกวัน รวมถึงวันที่ไม่มีโพสต์'+
   (r.reserveFallback!==false?' เมื่อพักค้นหาและคลังพร้อมใช้หมด จะใช้เฉพาะสินค้าเก่าที่ตรวจใน 48 ชม. และผ่านกฎ หากไม่มีให้รอ':'')+
   ' ปิดได้ที่ คลิป/วัน · หนึ่งคลิปใช้สินค้าเดียวทุกช่องทาง ดูตัวอย่างไม่หักคลัง</p>':'';
  const parked=supply+(pending?.parked?'<p class="modal-notice">งานเดิมพักไว้ ไม่ได้ส่งอะไรออกไป · '+esc(pending.parked)+'</p>':
   (!pending&&!busy&&!r.active?reuseProductForm(r,publishOff):''));
  preflightLoad(r.id);
  return popup('เริ่มงาน · '+esc(name(r)),'<div class="stack">'+notice+parked+preflightHtml(r.id)+phoneChoiceLine(r)+(runOff?'':spreadChoice(r))+button('run',icon('Play')+' เริ่ม Flow ใหม่ · ตามตาราง','choice',!!runOff)+why(runOff)+button('test',icon('Search')+' ดูสินค้าและลิงก์ 1 ครั้ง · ไม่สร้างคลิป ไม่โพสต์','choice',!!lookOff)+why(lookOff)+button('testClip',icon('Eye')+' ทดลองทำคลิป 1 ครั้ง · ได้คลิปและแคปชัน ไม่โพสต์','choice',!!clipOff)+why(clipOff)+button('testPublish',icon('Play')+' เริ่มใหม่ทันที 1 ครั้ง · โพสต์และแปะลิงก์จริง','choice',!!publishOff)+why(publishOff)+(pending?button('resume',icon('Play')+' ทำงานเดิมต่อ · '+esc(stage(pending)),'choice',busy):'')+((r.active||busy)?button('pause','พัก Flow','choice'):'')+'<label>บัญชี Meta AI<select id="ai">'+opt('','เลือกบัญชี',r.ai)+state.accounts.filter(a=>a.service==='ai'&&a.connected).map(a=>opt(a.id,a.name,r.ai)).join('')+'</select></label></div>');
 }
 if(action==='delete')return act('challenge',{id:r.id}).then(({code})=>popup('ลบชุด · '+esc(name(r)),'<div class="stack"><p>ยกเลิกคิวที่เหลือ เก็บประวัติที่โพสต์แล้ว</p>'+field('กรอกรหัส '+code+' เพื่อยืนยัน','code','','text','maxlength="4" inputmode="numeric" autocomplete="off" data-code="'+code+'"')+'</div>',button('close','ยกเลิก')+button('deleteConfirm','ยืนยันลบชุด','danger',true)));
}

function destView(){
 popup('ปลายทาง · '+esc(name(current)),'<div class="stack"><small>คลิปเดียวกันลงทุกช่องทางที่เปิด แต่ละช่องทางมีแคปชันของตัวเอง</small><div id="destRows" class="stack"></div><div class="line wrap">'+button('tab:input','＋ เชื่อมบัญชีเพิ่มเติม')+button('tab:phones',icon('Smartphone')+' เชื่อมต่อมือถือ')+'</div></div>',footer('saveDest'));
 drawDest();
}
function drawDest(){
 $('#destRows').innerHTML=destinations.map(key=>{
  const d=draft.dest[key],list=state.accounts.filter(a=>a.service===key&&a.connected&&(key!=='ph'||a.serial));
  const label=a=>key==='ph'?a.name+' · '+phoneLabel(phoneLive(a.id)||{})[0]:a.name;
  const select='<select data-dest-account="'+key+'" aria-label="'+services[key]+'">'+opt('',{fb:'เลือกบัญชี Facebook',yt:'เลือกช่อง YouTube',ph:'เลือกมือถือ'}[key],d.account)+list.map(a=>opt(a.id,label(a),d.account)).join('')+'</select>';
  const pages=key==='fb'?pagePicker(d,'data-dest-page'):key==='yt'?channelPicker(d,'data-dest-channel'):'';
  return '<section class="dest-row '+(d.on?'on':'')+'"><button type="button" class="dest-toggle" role="switch" aria-checked="'+d.on+'" data-action="destToggle:'+key+'">'+destIcon(key)+'<b>'+destName[key]+'</b><span class="switch" aria-hidden="true"></span></button>'+(d.on?'<div class="dest-fields">'+select+pages+'</div>'+(!list.length?'<small class="orange">'+(key==='ph'?'ยังไม่มีมือถือที่ตั้งชื่อ ตั้งชื่อได้ที่หน้าเชื่อมต่อมือถือ':'ยังไม่มีบัญชีที่เชื่อมแล้ว')+'</small>':'')+capNote(publishCap[key]):'')+'</section>';
 }).join('');
}
const PAGE_SEARCH_FROM=8;
function pageOptions(account,chosen,text=''){
 const find=text.trim().toLowerCase(),pages=(acct(account)?.pages||[]).filter(p=>!find||p.id===chosen||(p.name||'').toLowerCase().includes(find)||p.id.includes(find));
 return opt('',find?(pages.length?'พบ '+pages.length+' เพจ · เลือกเพจ':'ไม่พบเพจชื่อนี้'):'เลือกเพจ',chosen)+pages.map(p=>opt(p.id,p.name,chosen)).join('');
}
function pagePicker(d,attribute){
 const count=acct(d.account)?.pages?.length||0;
 return '<div class="page-picker">'+(count>PAGE_SEARCH_FROM?'<input type="search" data-page-search autocomplete="off" aria-label="ค้นหาเพจ" placeholder="พิมพ์ชื่อเพจเพื่อค้นหา · '+count+' เพจ">':'')+
  '<select '+attribute+' data-page-account="'+esc(d.account)+'" aria-label="เพจ Facebook" '+(d.account?'':'disabled')+'>'+pageOptions(d.account,d.page)+'</select></div>';
}
function searchPages(input){
 const select=input.parentElement.querySelector('select');
 select.innerHTML=pageOptions(select.dataset.pageAccount,select.value,input.value);
 select.size=input.value.trim()?Math.min(7,Math.max(2,select.options.length)):1;
}
function channelPicker(d,attribute){
 const account=acct(d.account),channels=account?.channels||[];
 if(channels.length<2)return '';
 return '<select '+attribute+' aria-label="ช่อง YouTube ที่จะโพสต์">'+opt('','เลือกช่องที่จะโพสต์',d.channel||'')+channels.map(c=>opt(c.id,c.name,d.channel||'')).join('')+'</select>';
}
async function loadCatalog(){
 const key=()=>JSON.stringify([catalog.templates.map(t=>[t.id,t.source,t.revision,t.preview,t.video?.seconds]),catalog.center?.releaseId,catalog.center?.usingFallback]),before=key();
 catalog=await fetchJSON('/api/catalog');
 return key()!==before;
}
/** The catalog may finish syncing after the program opened: open the picker at once, redraw it if the list changed. */
async function openStyles(){
 const editDraft=draft;
 // New videos already participate in opted-in sets. Opening and confirming the
 // picker must not quietly mark them as seen and excluded.
 const seen=new Set(draft.seenTemplates||[]);
 if(draft.autoTemplates)for(const t of catalog.templates){
  if(centralVideo(t)&&!seen.has(t.id)&&!draft.designs.includes(t.id))draft.designs.push(t.id);
 }
 picker('templates');
 try{
  if(await loadCatalog()&&editDraft===draft)refreshStylePicker();
 }catch(error){notify('โหลดคลังเทมเพลตไม่ได้ · '+error.message,true)}
}
function refreshStylePicker(){
 if(!modal.open||!$('[data-picker-count="templates"]'))return;
 draft.autoTemplates=$('#autoTemplates')?.checked??draft.autoTemplates;
 picker('templates');
}
function autoStyles(){
 if(!catalog.center||catalogWaiting())return '';
 return '<label class="picker-auto"><input type="checkbox" id="autoTemplates" '+(draft.autoTemplates?'checked':'')+'><span>มีแบบใหม่เมื่อไหร่ ให้ชุดนี้สุ่มใช้เองเลย</span></label>';
}
/** Chosen styles that cannot be shown now are kept, never dropped without being told. A deleted own one is gone. */
const unseenStyle=id=>id.startsWith('my_')?!!catalog.mine?.error:!design(id)&&catalogWaiting();
/** What the open picker shows. The catalog may be read again meanwhile, and "toggle:<key>:N" counts in this list. */
let pickerList=[];
function styleTiles(tile){
 const all=pickerList.map((x,i)=>[x,i]);
 const group=(label,match)=>{
  const items=all.filter(([x])=>match(x));
  return items.length?'<h3 class="picker-group">'+label+' <small>'+items.length+' แบบ</small></h3><div class="templates">'+items.map(([x,i])=>tile(x,i)).join('')+'</div>':'';
 };
 const problem=catalog.mine?.error?'<p class="picker-waiting" role="alert">'+esc(catalog.mine.error)+'</p>':'';
 const empty=catalogWaiting()&&!catalog.center?.lastError?'กำลังโหลดเทมเพลตวิดีโอ…':catalog.center?.lastError?'โหลดเทมเพลตวิดีโอไม่ได้ กำลังลองใหม่':'ยังไม่มีเทมเพลตวิดีโอ';
 return problem+group('วิดีโอ',centralVideo)+
  (!all.length?'<p class="picker-waiting" role="status">'+esc(empty)+'</p>':'')+
  group('ของฉัน',t=>t.mine)+
  (current.designs.some(id=>design(id)&&!design(id).mine&&!centralVideo(design(id)))?'<small class="orange">ชุดนี้ใช้แนวเดิมอยู่ เมื่อยืนยันจะเปลี่ยนไปใช้เฉพาะเทมเพลตที่เลือกใหม่</small>':'')+
  (draft.length!=='auto'?'<small class="orange">ยืนยันแล้วจะใช้ความยาวตามเทมเพลตแทนค่าเดิม '+esc(draft.length)+' วินาที</small>':'');
}
function styleCover(t){
 const src=templatePreviewImage(t);
 if(src)return '<img src="'+esc(src)+'" alt="">'+(t.mine?'<span class="tc-badge is-mine">ของฉัน</span>':'');
 if(t.video)return '<span class="video-cover" aria-hidden="true"></span>';
 return '<span class="style-scene">'+icon('Clapperboard')+'<span>'+esc(t.scene||t.category||'ไม่มีภาพตัวอย่าง')+'</span></span>';
}
function lengthNote(t){
 const times=templateSeconds(t);
 return '<small>'+(times.length===1?'ล็อก '+times[0]:'AI เลือก '+times.join(' / '))+' วินาที</small>';
}
function videoTemplateCard(x,tile){
 const label='ดูวิดีโอ '+esc(x.video.seconds)+' วิ';
 const preview='<button type="button" class="template-play" data-action="videoExample:'+esc(x.centralId)+'" title="'+label+'" aria-haspopup="dialog" aria-label="'+label+' · '+esc(x.name)+'">'+icon('Play')+'</button>';
 return '<div class="video-template-card">'+tile+'<div class="template-overlay">'+preview+'</div></div>';
}
function picker(key){
 const tpl=key==='templates';
 const list=tpl?selectableStyles():catalog.styles,available=new Set(list.map(x=>tpl?x.id:x.name));
 const selected=[...new Set(tpl?draft.designs:draft.styles)].filter(id=>available.has(id)||(tpl&&unseenStyle(id)));
 if(tpl)draft.designs=selected;else draft.styles=selected;
 pickerList=list;
 const tile=(x,i)=>{
  const on=selected.includes(tpl?x.id:x.name);
  const card='<button type="button" class="tile '+(on?'on':'')+'" data-action="toggle:'+key+':'+i+'" aria-pressed="'+on+'"><span class="tick">'+icon('Check')+'</span>'+(tpl?styleCover(x):'')+'<b>'+esc(x.name)+'</b>'+(tpl?(x.video?'':lengthNote(x)):'<small>'+esc(x.text)+'</small>')+'</button>';
  return tpl&&x.video?videoTemplateCard(x,card):card;
 };
 const bulk='<div class="picker-bulk">'+button('selectAll:'+key,'เลือกทั้งหมด')+button('clearSelection:'+key,'ล้างการเลือก','bare')+'</div>';
 popup(tpl?'เลือกเทมเพลต · วิดีโอ':'เลือกสไตล์แคปชัน','<div class="stack"><div class="picker-note"><small>ระบบจะสุ่มใช้ 1 แบบจากที่เลือกไว้สำหรับแต่ละคลิป</small><small data-picker-count="'+key+'" role="status" aria-live="polite"></small></div>'+(tpl?styleTiles(tile):'<div class="styles">'+list.map(tile).join('')+'</div>')+(tpl?autoStyles():'')+(!tpl?'<label>เขียนเองแทนการสุ่ม<textarea id="custom" rows="2" maxlength="1200">'+esc(draft.custom)+'</textarea></label>':'')+'</div>',bulk+'<div class="picker-confirm">'+footer('savePicker:'+key,'ยืนยัน')+'</div>',true);
 updatePicker(key);
}
function updatePicker(key){
 const tpl=key==='templates',list=pickerList,selected=new Set(tpl?draft.designs:draft.styles);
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
async function startJob(action,verifiedTask=''){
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
  if(action==='testClip')command.clip=true;
  if(verifiedTask)command.verifiedTask=verifiedTask;
  const spread=$('input[name="spread"]:checked')?.value;
  if(action==='run'&&spread)command.spread=spread==='auto';
  if(action==='resume'){
   const pending=jobs(current).find(t=>t.test&&!terminal(t))||jobs(current).find(t=>!terminal(t));
   if(pending?.test){command.action='test';command.publish=pending.publish===true;if(pending.clipTest)command.clip=true}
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
 if(action==='video10')return window.MetaClip10?.open({rowId:key,api:clip10Api,
  url:params=>'/api/clip10/file?'+new URLSearchParams(params)});
 if(action==='tab'){const moved=tab!==key;tab=key;location.hash=key;modal.close();draw();if(moved)scrollTo(0,0);return}
 if(action==='flowTools')return openFlowTools();
 if(action==='reload')return location.reload();
 if(action==='updateAll')return await updateAll(el);
 if(action==='installUpdate')return await installUpdate(el);
 if(action==='settings'){location.hash='settings';return}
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
 if(action==='verifyNow'){
  const sp=acct(key)?.spStatus;
  if(!sp?.canVerifyNow)return notify('กรุณาตรวจเวลาพักอีกครั้ง',true);
  await act('connect',{id:key,verifyNow:true,until:sp.until});
  return notify('เปิด Chrome เพื่อตรวจบัญชีอีกครั้ง หากมี CAPTCHA ให้แก้ในหน้าต่าง Shopee');
 }
 if(action==='connect'||action==='accountRecheck'){
  const sp=acct(key)?.spStatus;
  if(sp?.remaining>0)return notify('บัญชีนี้พักอยู่ ลองอีกครั้ง '+dayTime(sp.until),true);
  if(action==='accountRecheck'&&sp?.hold)return notify(sp.reason,true);
 }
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
 if(action==='formatDest'){formatDest=key;return drawFormat()}
 if(action==='videoExample'&&/^tpl_[a-f0-9]{12}$/.test(key)){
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
  video.addEventListener('error',()=>{
   const message=document.createElement('p');
   message.setAttribute('role','alert');
   message.textContent='เปิดวิดีโอตัวอย่างไม่ได้ ลองใหม่อีกครั้ง';
   video.replaceWith(message);
  },{once:true});
  video.src='/api/template-video?id='+key;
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
 if(action==='saveFormat')return await saveRow({dest:draft.dest,length:'auto'});
 if(action==='destToggle'){draft.dest[key].on=!draft.dest[key].on;return drawDest()}
 if(action==='saveDest'){
  const missing=usedDests(draft).find(k=>!destReady(draft,k));
  if(missing)throw Error('เลือก'+(missing==='fb'?'บัญชีและเพจของ ':missing==='yt'?'บัญชีและช่องของ ':'บัญชีของ ')+destName[missing]+' ให้ครบ หรือปิดช่องทางนี้');
  return await saveRow({dest:draft.dest});
 }
 if(action==='retryLeg'){
  const look=state.tasks.find(t=>t.id===key)?.legs?.[index]?.state==='check';
  await act('retryLeg',{taskId:key,dest:index});if(modal.open)await showTask(key);
  return notify(look?'กำลังตรวจหาโพสต์เดิม ไม่ส่งซ้ำ':'จะลองใหม่เฉพาะ '+destName[index]);
 }
 if(action==='hourlySlots'||action==='everySlots'){
  const step=action==='hourlySlots'?60:Number(key);
  if(![60,45,30,20,15].includes(step))return;
  const first=clockTime.test(draft.schedule.times[0])?minutesOfDay(draft.schedule.times[0])%step:0;
  draft.schedule.times=Array.from({length:1440/step},(_,i)=>timeOfDay(i*step+first));
  draft.schedule.jitter=0;draft.schedule.auto=false;preset='';
  if(step===60&&!draft.reserveAuto&&draft.reserveTarget)draft.reserveTarget=Math.max(autoReserveGoal(24),draft.reserveTarget);
  return scheduleView();
 }
 if(action==='spread'){
  const n=draft.schedule.times.length,first=clockTime.test(draft.schedule.times[0])?minutesOfDay(draft.schedule.times[0]):540;
  draft.schedule.times=Array.from({length:n},(_,i)=>timeOfDay(first+Math.round(i*1440/n)));return timeFields();
 }
 if(action==='clock'||action==='closeClock')return toggleClock(el.closest('.slot'));
 if((action==='saveSchedule'||action==='commitPreset')&&!$$('#qty,#lead,#times input').every(input=>input.reportValidity()))return;
 if(action==='saveSchedule')return await saveRow({schedule:draft.schedule,priority:draft.priority||0,reserveAuto:!!draft.reserveAuto,reserveTarget:draft.reserveTarget||0,primeReserve:!!draft.primeReserve,reserveFallback:draft.reserveFallback!==false});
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
  const tpl=key==='templates',list=pickerList;
  const values=action==='selectAll'?[...new Set(list.map(x=>tpl?x.id:x.name))]:[];
  // chosen styles that are not loaded yet are not on this page, so they are not cleared here
  if(tpl)draft.designs=[...draft.designs.filter(id=>!list.some(x=>x.id===id)),...values];else draft.styles=values;
  return updatePicker(key);
 }
 if(action==='toggle'){
  const id=key==='templates'?pickerList[Number(index)].id:pickerList[Number(index)].name,values=key==='templates'?draft.designs:draft.styles;
  const i=values.indexOf(id);if(i<0)values.push(id);else values.splice(i,1);return updatePicker(key);
 }
 if(action==='savePicker'){
  if(key==='templates'&&!draft.designs.length)throw Error('เลือกอย่างน้อย 1 แนวคลิป');
  if(key==='templates'&&draft.designs.length>100)throw Error('เลือกได้ไม่เกิน 100 แนวต่อชุด ตอนนี้เลือกไว้ '+draft.designs.length);
  if(key==='styles'&&!draft.styles.length&&!$('#custom').value.trim())throw Error('เลือกสไตล์หรือเขียนเอง');
  return await saveRow(key==='templates'?{designs:draft.designs,length:'auto',autoTemplates:$('#autoTemplates')?.checked??draft.autoTemplates,seenTemplates:[...new Set([...(draft.seenTemplates||[]),...pickerList.filter(t=>!t.mine).map(t=>t.id)])].slice(-1000)}:{styles:draft.styles,custom:$('#custom').value.trim()});
 }
 if(action==='task')return await showTask(key);
 if(action==='cancelTask'){
  const task=state.tasks.find(t=>t.id===key);
  await act('cancelTask',{id:task.row,taskId:task.id});
  current=state.rows.find(r=>r.id===task.row);
  results(current);notify('หยุดงานนี้แล้ว เก็บประวัติและหลักฐานเดิมไว้ครบ');return;
 }
 if(action==='pause'){await act('pause',{id:current.id});modal.close();return}
 if(action==='reuseProduct'){
  const source=$('#verifiedProduct')?.value;
  if(!source)throw Error('เลือกสินค้าที่จะใช้สร้างคลิปใหม่ก่อน');
  return await startJob('testPublish',source);
 }
 if(['run','test','testClip','testPublish'].includes(action)){
  return await startJob(action);
 }
 if(action==='resume')return await startJob(action);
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
 if(el.dataset.pageSearch!==undefined)searchPages(el);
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
 if(el.dataset.destAccount){draft.dest[el.dataset.destAccount].account=el.value;if(el.dataset.destAccount==='fb')draft.dest.fb.page='';if(el.dataset.destAccount==='yt')draft.dest.yt.channel='';drawDest()}
 if(el.dataset.destPage!==undefined){draft.dest.fb.page=el.value;el.size=1}
 if(el.dataset.destChannel!==undefined)draft.dest.yt.channel=el.value;
 if(el.dataset.inputAccount){inputAccounts[el.dataset.inputAccount]=el.value;draw()}
 if(el.id==='filter'){filter=el.value;filterRows()}
 if(el.id==='preset'){preset=el.value;const p=state.presets.find(p=>p.id===preset);if(p)usePreset(p);scheduleView()}
 if(el.id==='jitter')draft.schedule.jitter=Number(el.value);
 if(el.id==='photo'&&el.files[0]){
  const file=el.files[0];if(!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size>8*1024*1024)return notify('ใช้ JPG PNG WebP ไม่เกิน 8 MB');
  try{const image=await createImageBitmap(file);const canvas=document.createElement('canvas');canvas.width=canvas.height=128;canvas.getContext('2d').drawImage(image,0,0,128,128);image.close();photo=canvas.toDataURL('image/jpeg',.85);$('#profilePic .avatar').innerHTML='<img src="'+photo+'" alt="">'}catch{notify('อ่านรูปไม่ได้')}
 }
});
window.addEventListener('hashchange',()=>{tab=routeTab();draw()});
async function boot(){
 try{
  const res=await fetch('/api/catalog');catalog=await res.json();await refresh();startUpdateWatch();
  poll=setInterval(async()=>{try{
   await refresh(false);
   const center=state.templateCenter;
   if(center&&catalog.center&&(center.releaseId!==catalog.center.releaseId||center.usingFallback!==catalog.center.usingFallback)){
    if(await loadCatalog())refreshStylePicker();
   }
   if(!modal.open&&(tab==='input'||!document.activeElement?.matches('input,select,textarea')))draw(true);
   else updateShopeeTimers();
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
function phoneChoiceLine(r){
 if(!r.dest.ph.on)return '';
 const id=r.dest.ph.account;
 if(!id)return '<small class="connection-cap" role="note">'+icon('TriangleAlert')+' ยังไม่ได้เลือกมือถือ · ทำคลิปและส่งช่องทางอื่นได้ คลิปของ Shopee Video เก็บไว้ ไม่ส่งเข้ามือถือเครื่องใด</small>';
 const live=phoneLive(id),[label,tone]=phoneLabel(live||{});
 return '<small class="queue-phone '+tone+'">'+dot(tone)+'มือถือที่เลือกไว้ · '+esc(acct(id)?.name||'')+' · ตอนนี้ '+label+(live?.state==='ready'?'':' · ถ้ายังไม่พร้อม จะรอเฉพาะ Shopee Video')+'</small>';
}
function spreadChoice(r){
 const auto=!!r.schedule.auto,n=r.schedule.times.length;
 const choice=(v,label,hint)=>'<label class="spread-choice"><input type="radio" name="spread" value="'+v+'" '+((v==='auto')===auto?'checked':'')+'><span><b>'+label+'</b><small class="blockline">'+hint+'</small></span></label>';
 return '<fieldset class="spread-set"><legend>เวลาโพสต์ตามตาราง</legend>'+choice('manual','เวลาที่ตั้งเอง',esc(r.schedule.times.join(' · ')))+choice('auto','เกลี่ยเวลาอัตโนมัติรวมทุกชุด',n+' คลิป / 24 ชม. นับจากชุดแรกที่เริ่ม ไม่ชนเวลาที่ตั้งเองของชุดอื่น')+'</fieldset>';
}
