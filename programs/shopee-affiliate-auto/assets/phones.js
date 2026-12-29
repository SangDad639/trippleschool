// หน้าเชื่อมต่อมือถือ. Uses app.js's helpers ($, esc, icon, button, popup, request, refresh…), which
// exist by the time any of these functions runs. Everything on a card comes from the server's own
// scan; the screen sends back only ids the server issued.
Object.assign(icons,{
 ArrowLeft:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 19-7-7 7-7M19 12H5"/></svg>',
 Smartphone:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="14" height="20" x="5" y="2" rx="2" ry="2"/><path d="M12 18h.01"/></svg>',
 Monitor:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="20" height="14" x="2" y="3" rx="2"/><path d="M8 21h8M12 17v4"/></svg>',
 Pencil:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/><path d="m15 5 4 4"/></svg>',
 CircleX:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="m15 9-6 6M9 9l6 6"/></svg>',
 CircleDashed:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.1 2.18a10 10 0 0 1 3.8 0M13.9 21.82a10 10 0 0 1-3.8 0M17.61 3.72a10 10 0 0 1 2.69 2.7M2.18 13.9a10 10 0 0 1 0-3.8M20.28 17.61a10 10 0 0 1-2.7 2.69M21.82 10.1a10 10 0 0 1 0 3.8M3.72 6.39a10 10 0 0 1 2.7-2.69M6.39 20.28a10 10 0 0 1-2.69-2.7"/></svg>',
 BookOpen:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 7v14M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"/></svg>'
});
const PHONE_SCAN_MS=5000,PHONE_SCREEN_MS=1200;
const phoneStates={ready:['เชื่อมต่อแล้ว','green'],locked:['จอล็อก','orange'],no_input:['สั่งแตะไม่ได้','red'],unauthorized:['รออนุญาตบนมือถือ','orange'],offline:['ไม่ตอบสนอง','red'],no_debug:['ยังไม่เปิด USB debugging','orange'],no_permission:['ไม่มีสิทธิ์ USB','red'],special:['โหมดพิเศษ','red'],same_serial:['รหัสเครื่องซ้ำ','red'],silent:['ไม่ตอบ','red'],unplugged:['ไม่ได้เสียบสาย','dim'],unknown:['ยังไม่ได้ตรวจ','dim']};
const phoneCheckIcon={pass:['CircleCheck','green'],warn:['TriangleAlert','orange'],fail:['CircleX','red'],unknown:['CircleDashed','dim']};
const phoneLabel=d=>d.inUse?['กำลังมีงานใช้เครื่อง','green']:d.asleep?['จอดับอยู่','orange']:phoneStates[d.state]||phoneStates.unknown;
const phoneBlocked=d=>d.state==='ready'&&!d.inUse?(d.checks||[]).filter(c=>c.status==='fail').length:0;
const phoneViewable=d=>['ready','locked','no_input'].includes(d.state);
const phoneNameable=d=>!d.saved&&!d.usbOnly&&['ready','locked','no_input','silent'].includes(d.state);
let phoneTimer=0,phoneFollowing=false,phoneBrand='',phoneGuideOpen=new Set(),phoneScreenTimer=0,phoneScreenUrl='';

function phoneSummaryCard(){
 // Stands in the account page where the old "add a phone by name" card was.
 const p=state.phones||{devices:[]},saved=p.devices.filter(d=>d.saved);
 const list=saved.map(d=>{const [label,tone]=phoneLabel(d);return '<span class="'+tone+'">'+dot(tone)+esc(d.name)+' · '+label+'</span>'}).join('');
 return '<section class="social-account-card connection-card" aria-label="มือถือ Shopee Video"><div class="pair connection-card-head"><h3>มือถือ Shopee</h3><span class="connection-state '+(saved.length?'green':'orange')+'">'+dot(saved.length?'green':'orange')+saved.length+' เครื่อง</span></div>'+
 '<small class="connection-hint">ลง Shopee Video พร้อมปักสินค้า</small>'+(list?'<div class="phone-summary-list">'+list+'</div>':'<small class="connection-detail">ยังไม่มีมือถือที่ตั้งชื่อ เสียบสาย USB แล้วเปิดหน้าเชื่อมต่อมือถือ</small>')+
 capNote('publishPh')+'<div class="line connection-actions">'+button('tab:phones',icon('Smartphone')+' ไปหน้าเชื่อมต่อมือถือ',saved.length?'':'hot')+'</div></section>';
}
function capNote(key,label=''){
 const c=state.capabilities?.[key];
 if(!c||c.on)return c?.note?'<small class="connection-cap">'+esc(c.note)+'</small>':'';
 return '<small class="connection-cap" role="note">'+icon('TriangleAlert')+' '+esc((label?label+' · ':'')+c.reason)+'</small>';
}
function phoneScanLine(scan){
 if(!scan)return '';
 const when=scan.at?new Date(scan.at).toLocaleTimeString('th-TH',{hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23',timeZone:'Asia/Bangkok'}):'';
 if(scan.ok===false)return '<div class="phone-scanline is-error" role="alert">'+icon('TriangleAlert')+'<div><b>'+esc(scan.reason)+'</b><small>'+esc(scan.fix||'')+(when?' · ตรวจเมื่อ '+when:'')+'</small></div></div>';
 const text=scan.scanning&&!scan.at?'กำลังค้นหามือถือ…':scan.at?'พบมือถือ '+state.phones.devices.filter(d=>d.present).length+' เครื่อง · ตรวจล่าสุด '+when+' น.':'ยังไม่ได้ตรวจ';
 return '<div class="phone-scanline" role="status">'+(scan.scanning?'<i class="phone-spin" aria-hidden="true"></i>':icon('CircleCheck'))+'<div><b>'+text+'</b><small>ตรวจทุก 5 วินาทีเมื่อเปิดหน้านี้ · เมื่อเปลี่ยนหน้า ยังตรวจเครื่องที่ตั้งชื่อไว้เป็นระยะ · การตรวจไม่เปลี่ยนการตั้งค่า ไม่ติดตั้งแอป และไม่โพสต์</small></div></div>';
}
function phoneCheckLines(checks,known=''){
 return checks.map(c=>{const [i,t]=phoneCheckIcon[c.status]||phoneCheckIcon.unknown;return '<li class="'+t+'">'+icon(i)+'<span><b>'+esc(c.label)+'</b><small>'+esc(c.text)+'</small>'+(c.fix&&c.fix!==known?'<small class="phone-check-fix">วิธีแก้: '+esc(c.fix)+'</small>':'')+'</span></li>'}).join('');
}
function phoneWaiting(d){
 if(!d.waiting)return '';
 const text=d.state==='ready'?'มี '+d.waiting+' งานพักไว้ที่เครื่องนี้ · แก้ข้อที่ยังไม่ผ่าน แล้วกดลองใหม่ที่งานนั้น':'มี '+d.waiting+' งานรอเครื่องนี้ · เสียบสายและปลดล็อกจอแล้วโปรแกรมจะทำต่อเอง ไม่ย้ายไปเครื่องอื่น';
 return '<p class="phone-fix" role="status">'+icon('TriangleAlert')+'<span>'+esc(text)+'</span></p>';
}
function phoneSelfCheck(lines){
 if(!lines?.length)return '';
 return '<section class="block" aria-labelledby="phoneSelfTitle"><h3 id="phoneSelfTitle">ตรวจความพร้อมของคอมเครื่องนี้</h3><small>ความพร้อมของมือถือแต่ละเครื่องอยู่ที่การ์ดของเครื่องนั้น · กดค้นหาเครื่องใหม่เพื่อตรวจอีกครั้ง</small><ul class="phone-check-list" id="phoneSelfCheck">'+phoneCheckLines(lines)+'</ul></section>';
}
function phoneCard(d){
 const [label,tone]=phoneLabel(d),blocked=phoneBlocked(d);
 const reason=blocked?'ยังส่งคลิปไม่ได้ · ต้องแก้ '+blocked+' ข้อด้านล่าง':d.state==='ready'&&!d.inUse?'คอมควบคุมเครื่องนี้ได้แล้ว':d.reason;
 const title=d.name||d.model||'มือถือที่พบ';
 const sub=[d.name&&d.model,d.android&&'Android '+d.android,d.tail&&'…'+d.tail].filter(Boolean).map(esc).join(' · ');
 const checks=d.checks||[],passed=checks.filter(c=>c.status==='pass');
 const pending=phoneCheckLines(checks.filter(c=>c.status!=='pass'),d.fix);
 const actions=[
  phoneNameable(d)?button('phoneName:'+d.id,icon('Pencil')+' ตั้งชื่อและใช้เครื่องนี้','hot'):'',
  d.saved?button('phoneRename:'+d.id,icon('Pencil')+' เปลี่ยนชื่อ'):'',
  (d.present||d.saved)?button('phoneScreen:'+d.id,icon('Monitor')+' ดูหน้าจอ','',!phoneViewable(d)||state.capabilities?.phoneView?.on===false):'',
  d.saved&&d.state==='ready'&&(d.checks||[]).some(c=>c.key==='thai'&&c.status==='fail')?button('phoneKeyboard:'+d.id,'ติดตั้งตัวช่วยพิมพ์ไทย','',!!d.install?.running||!state.phones?.helper):'',
  d.state!=='ready'?button('phoneGuide:'+esc(d.brand||''),icon('BookOpen')+' คู่มือ','bare'):''
 ].join('');
 const foot=d.saved?(d.lastSeenAt?'ผูกกับเครื่องนี้แล้ว · เห็นล่าสุด '+at(d.lastSeenAt)+' น.':'ผูกกับเครื่องนี้แล้ว'):(phoneNameable(d)?'ยังไม่ได้ตั้งชื่อ · ตั้งชื่อเพื่อเลือกเครื่องนี้ใน Flow':'ทำตามคำแนะนำ แล้วโปรแกรมจะตรวจใหม่เอง');
 return '<section class="social-account-card phone-card is-'+esc(d.state)+(d.saved?' selected':'')+'" aria-label="'+esc(title)+'">'+
 '<div class="pair connection-card-head"><div class="phone-title">'+icon('Smartphone')+'<div><h3>'+esc(title)+'</h3>'+(sub?'<small>'+sub+'</small>':'')+(d.twin?'<small>มีรุ่นเดียวกันมากกว่า 1 เครื่อง ดูเลขท้าย …'+esc(d.tail)+' ให้ตรงเครื่อง</small>':'')+'</div></div><span class="connection-state '+tone+'" role="status">'+dot(tone)+label+'</span></div>'+
 '<p class="phone-reason">'+esc(reason)+'</p>'+phoneWaiting(d)+(d.fix?'<p class="phone-fix">'+icon('TriangleAlert')+'<span>'+esc(d.fix)+'</span></p>':'')+
 (pending?'<ul class="phone-check-list" aria-label="ข้อที่ต้องตรวจสอบ">'+pending+'</ul>':'')+
 (passed.length?'<details class="phone-passed"><summary>ผ่านแล้ว '+passed.length+' จาก '+checks.length+' ข้อ</summary><ul class="phone-check-list">'+phoneCheckLines(passed,d.fix)+'</ul></details>':'')+
 (actions?'<div class="line connection-actions">'+actions+'</div>':'')+(d.install?.note?'<small class="connection-cap" role="status">'+esc(d.install.note)+'</small>':'')+
 '<div class="pair connection-card-foot"><small>'+esc(foot)+'</small>'+(d.saved?button('deleteAccount:'+d.id,icon('Trash2')+' ลบออก','bare red'):'')+'</div></section>';
}
function phoneLegacy(list){
 if(!list?.length)return '';
 return '<section class="block phone-legacy"><h3>'+icon('TriangleAlert')+' รายการมือถือเดิมที่ยังไม่ได้ผูกกับเครื่องจริง</h3><small>รายการนี้มาจากรุ่นก่อนและไม่เคยตรวจเครื่องจริง Flow ที่เลือกไว้ยังชี้ที่รายการนี้ เมื่อตั้งชื่อเครื่องที่พบ ให้เลือก “แทนรายการเดิม” เพื่อคงปลายทางเดิมไว้</small><ul>'+list.map(a=>'<li><b>'+esc(a.name)+'</b><small>'+esc(a.error)+'</small>'+button('deleteAccount:'+a.id,icon('Trash2')+' ลบ','bare red')+'</li>').join('')+'</ul></section>';
}
function phoneGuideView(){
 const g=phoneGuide,brand=g.brands.find(b=>b.id===phoneBrand);
 const links=keys=>[...new Set(keys)].map(k=>'<a href="'+esc(g.sources[k][1])+'" target="_blank" rel="noopener noreferrer">'+esc(g.sources[k][0])+'</a>').join('');
 const steps=brand?'<ol class="phone-guide-paths">'+[brand.enable,brand.tap,brand.debug].map(t=>'<li>'+esc(t)+'</li>').join('')+'</ol>'+brand.notes.map(n=>'<p class="phone-guide-note">'+esc(n)+'</p>').join('')+'<div class="phone-guide-refs">'+links(brand.sources)+'</div>':'';
 const trouble=g.troubleshooting.map(([q,a],i)=>'<details data-guide="'+i+'" '+(phoneGuideOpen.has(String(i))?'open':'')+'><summary>'+esc(q)+'</summary><p>'+esc(a)+'</p></details>').join('');
 return '<section class="block phone-guide" id="phoneGuide" aria-labelledby="phoneGuideTitle"><h2 id="phoneGuideTitle">'+icon('BookOpen')+' คู่มือเชื่อมต่อมือถือ</h2><small>มือถือ Android ผ่านสาย USB · ชื่อเมนูอาจต่างตามรุ่นและภาษา</small>'+
 '<div class="phone-guide-grid"><section><h3>1. เตรียมก่อนเชื่อม</h3><ol><li>ใช้สาย USB ที่ส่งข้อมูลได้ เสียบเข้าคอมเครื่องนี้ แล้วปลดล็อกหน้าจอมือถือ</li><li>ถ้ามีแจ้งเตือน USB ให้เลือก <b>ถ่ายโอนไฟล์ / File transfer (MTP)</b></li><li>เปิดโหมดนักพัฒนาและ USB debugging ตามยี่ห้อ ไม่ต้อง Root</li></ol></section>'+
 '<section><h3>2. เปิดการเชื่อมต่อบนมือถือ</h3><label for="phoneBrand">ยี่ห้อ / ระบบของมือถือ</label><select id="phoneBrand">'+opt('','เลือกยี่ห้อของคุณ…',phoneBrand)+g.brands.map(b=>opt(b.id,b.name,phoneBrand)).join('')+'</select><div aria-live="polite">'+steps+'</div></section>'+
 '<section><h3>3. กดอนุญาตบนมือถือ</h3><ol><li>เปิดสวิตช์ <b>USB debugging / การแก้จุดบกพร่อง USB</b></li><li>กด <b>Allow / อนุญาต</b> ที่หน้าต่างบนมือถือ ถ้าเป็นคอมของคุณเลือก <b>Always allow from this computer</b> ได้</li><li>รอให้การ์ดด้านบนขึ้น <b>เชื่อมต่อแล้ว</b> แล้วตั้งชื่อเครื่อง</li></ol><p class="phone-guide-note">อนุญาต USB debugging เฉพาะคอมที่เชื่อถือได้</p></section></div>'+
 '<h3>ติดตรงไหน?</h3><div class="phone-trouble">'+trouble+'</div><details class="phone-guide-sources"><summary>แหล่งอ้างอิงและไดรเวอร์ USB</summary><p>ตรวจข้อมูล '+esc(g.checked)+'</p><div class="phone-guide-refs">'+links(Object.keys(g.sources))+'</div></details></section>';
}
function phonesView(){
 const p=state.phones||{devices:[],scan:{}},sim=p.scan?.simulated;
 if(!phoneBrand){const need=p.devices.find(d=>d.state!=='ready'&&d.brand);if(need)phoneBrand=phoneGuide.byBrand[need.brand]||''}
 const cards=p.devices.map(phoneCard).join('');
 const scanBlocked=state.capabilities?.phoneScan?.on===false;
 return '<div class="pair heading account-heading phone-heading"><div><h1>เชื่อมต่อมือถือ</h1><small>เสียบมือถือ Android ด้วยสาย USB แล้วตั้งชื่อเครื่อง เพื่อเลือกเป็นปลายทาง Shopee Video ใน Flow</small></div>'+button('phoneScan',icon('RefreshCw')+' ค้นหาเครื่องใหม่','hot',!!p.scan?.scanning||scanBlocked)+'</div>'+
 (sim&&state.mode!=='simulation'?'<p class="phone-sim" role="note">'+icon('TriangleAlert')+' โหมดจำลอง · มือถือในหน้านี้เป็นของจำลอง ไม่ได้ตรวจอุปกรณ์จริง</p>':'')+
 phoneScanLine(p.scan)+capNote('phoneDraft','ส่งคลิปเข้ามือถือ')+
 (cards?'<div class="affiliate-connections phone-grid">'+cards+'</div>':'<div class="block phone-empty">'+icon('Smartphone')+'<div><h3>'+esc(p.scan?.reason||'ยังไม่พบมือถือ')+'</h3><small>'+esc(p.scan?.fix||'เสียบสาย USB แล้วทำตามคู่มือด้านล่าง')+'</small></div></div>')+
 phoneLegacy(p.legacy)+phoneSelfCheck(p.selfCheck)+phoneGuideView();
}
async function phoneScan(){
 // Ask for a scan, then follow it until it ends, so the cards change as soon as the answer is there.
 await request({action:'phoneScan'});
 if(phoneFollowing)return;
 phoneFollowing=true;
 try{for(let i=0;i<60&&tab==='phones';i++){await new Promise(done=>setTimeout(done,i?500:150));await refresh(false);if(!state.phones?.scan?.scanning)break}
  if(tab==='phones'&&!modal.open&&!document.activeElement?.matches('input,select,textarea'))draw()
 }catch(error){/* the page's own refresh says when the program does not answer */}finally{phoneFollowing=false}
}
function phonesWatch(){
 // Fast scans only while this page is open. The server looks now and then by itself (phones/watch.py).
 if(tab!=='phones'){if(phoneTimer){clearInterval(phoneTimer);phoneTimer=0}return}
 if(phoneTimer)return;
 const scan=()=>phoneScan().catch(error=>notify(error.message,true));
 scan();phoneTimer=setInterval(scan,PHONE_SCAN_MS);
}
function phoneDevice(id){return (state.phones?.devices||[]).find(d=>d.id===id)}
function phoneNamePopup(d,rename){
 const legacy=state.phones?.legacy||[],could=d.couldBe||[];
 const replace=!rename&&legacy.length+could.length?'<label>แทนรายการเดิม (ถ้ามี)<select id="phoneReplace">'+opt('','ไม่แทน · เพิ่มเป็นเครื่องใหม่','')+legacy.map(a=>opt(a.id,a.name,'')).join('')+could.map(a=>opt(a.id,a.name+' (รุ่นเดียวกัน ตอนนี้ไม่ได้เสียบ)','')).join('')+'</select></label><small>เลือกรายการเดิมเพื่อให้ Flow ที่เคยเลือกไว้ชี้ที่เครื่องนี้'+(could.length?' · เลือกเฉพาะเมื่อเป็นเครื่องเดิมที่รหัสเปลี่ยนหลังซ่อมหรือล้างเครื่อง งานที่ค้างจะให้คุณกดลองใหม่เอง':'')+'</small>':'';
 popup(rename?'เปลี่ยนชื่อเครื่อง':'ตั้งชื่อเครื่องนี้','<div class="stack"><p>'+esc([d.model,d.tail&&'…'+d.tail].filter(Boolean).join(' · '))+'</p>'+field('ชื่อเรียกเครื่องนี้','phoneNameInput',d.name||'','text','maxlength="40" required autocomplete="off"')+replace+'<small>ใช้ชื่อที่ช่วยแยกเครื่องได้ เช่น “เครื่องโปรโมท 1” ชื่อจะอยู่กับเครื่องนี้แม้ถอดสาย</small></div>',button('close','ยกเลิก')+button((rename?'phoneRenameSave:':'phoneNameSave:')+d.id,'บันทึก','hot'));
 setTimeout(()=>$('#phoneNameInput')?.focus(),0);
}
function phoneScreenStop(){
 clearTimeout(phoneScreenTimer);phoneScreenTimer=0;
 if(phoneScreenUrl){URL.revokeObjectURL(phoneScreenUrl);phoneScreenUrl=''}
}
async function phoneScreenTick(id){
 if(!modal.open||!$('#phoneScreen'))return phoneScreenStop();
 const note=$('#phoneScreenNote');
 try{
  const res=await fetch('/api/phone-screen?id='+encodeURIComponent(id)+'&t='+Date.now(),{cache:'no-store'});
  if(!res.ok){const data=await res.json().catch(()=>({}));throw Error(data.error||'ดึงภาพหน้าจอไม่สำเร็จ')}
  const url=URL.createObjectURL(await res.blob()),img=$('#phoneScreen');
  if(!img){URL.revokeObjectURL(url);return phoneScreenStop()}
  img.src=url;img.hidden=false;if(phoneScreenUrl)URL.revokeObjectURL(phoneScreenUrl);phoneScreenUrl=url;
  note.textContent='ดูอย่างเดียว · ไม่แตะ ไม่กด ไม่เปิดแอป · ภาพล่าสุด '+new Date().toLocaleTimeString('th-TH',{hourCycle:'h23'});note.className='';
 }catch(error){if(note){note.textContent=error.message;note.className='red'}}
 if(modal.open&&$('#phoneScreen'))phoneScreenTimer=setTimeout(()=>phoneScreenTick(id),PHONE_SCREEN_MS);
}
function phoneScreenView(d){
 phoneScreenStop();
 popup('หน้าจอ · '+esc(d.name||d.model),'<div class="phone-screen"><div class="phone-frame"><img id="phoneScreen" alt="ภาพหน้าจอมือถือ '+esc(d.name||d.model)+'" hidden></div><p id="phoneScreenNote" role="status">กำลังดึงภาพหน้าจอ…</p></div>');
 modal.addEventListener('close',phoneScreenStop,{once:true});
 phoneScreenTick(d.id);
}
async function phoneClick(action,key,el){
 if(action==='phoneScan'){el.disabled=true;notify('กำลังค้นหามือถือ…');await phoneScan();return true}
 if(action==='phoneName'||action==='phoneRename'){const d=phoneDevice(key);if(!d)throw Error('ไม่พบเครื่องนี้แล้ว กดค้นหาเครื่องใหม่');phoneNamePopup(d,action==='phoneRename');return true}
 if(action==='phoneNameSave'||action==='phoneRenameSave'){
  const input=$('#phoneNameInput');if(!input.reportValidity())return true;
  const rename=action==='phoneRenameSave';
  await act(rename?'phoneAlias':'phoneBind',rename?{id:key,name:input.value.trim()}:{device:key,name:input.value.trim(),account:$('#phoneReplace')?.value||''});
  modal.close();notify(rename?'เปลี่ยนชื่อแล้ว':'บันทึกชื่อเครื่องแล้ว เลือกเครื่องนี้เป็นปลายทางใน Flow ได้');return true;
 }
 if(action==='phoneKeyboard'){const d=phoneDevice(key);popup('ติดตั้งตัวช่วยพิมพ์ไทย','<p>ติดตั้งแอปคีย์บอร์ดช่วยพิมพ์ไทยลงเครื่อง <b>'+esc(d?.name||'')+'</b> เพื่อให้โปรแกรมพิมพ์แคปชันภาษาไทยได้</p><small>ใช้ไฟล์ที่ตรวจ hash แล้วเท่านั้น มือถืออาจถามยืนยันการติดตั้ง ให้ดูหน้าจอมือถือ โปรแกรมไม่เปลี่ยนคีย์บอร์ดหลักของคุณ</small>',button('close','ยกเลิก')+button('phoneKeyboardYes:'+key,'ติดตั้ง','hot'));return true}
 if(action==='phoneKeyboardYes'){await act('phoneKeyboardInstall',{id:key});modal.close();notify('กำลังติดตั้ง ดูหน้าจอมือถือถ้าเครื่องถามยืนยัน');return true}
 if(action==='phoneScreen'){const d=phoneDevice(key);if(d)phoneScreenView(d);return true}
 if(action==='phoneGuide'){phoneBrand=phoneGuide.byBrand[key]||phoneBrand;draw();$('#phoneGuide')?.scrollIntoView({behavior:'smooth',block:'start'});return true}
 return false;
}
document.addEventListener('change',event=>{if(event.target.id==='phoneBrand'){phoneBrand=event.target.value;draw();$('#phoneBrand')?.focus()}});
document.addEventListener('toggle',event=>{const i=event.target.dataset?.guide;if(i===undefined)return;event.target.open?phoneGuideOpen.add(i):phoneGuideOpen.delete(i)},true);
