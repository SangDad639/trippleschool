// The frame around every page: the main tabs, what needs a person, and data a page reads for itself.
// Loaded before the page files; app.js calls menuHtml(), bannersHtml() and attention() when it draws.
const lucide=(name,body)=>'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="lucide lucide-'+name+'" aria-hidden="true">'+body+'</svg>';
Object.assign(icons,{
 Rocket:lucide('rocket','<path d="M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09z"/><path d="m12 15-3-3a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-6 11a22.35 22.35 0 0 1-4 2z"/><path d="M9 12H4s.55-3.03 2-4c1.62-1.08 5 0 5 0M12 15v5s3.03-.55 4-2c1.08-1.62 0-5 0-5"/>'),
 Film:lucide('film','<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M7 3v18M3 7.5h4M3 12h18M3 16.5h4M17 3v18M17 7.5h4M17 16.5h4"/>'),
 Settings:lucide('settings','<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M2 14h4M10 8h4M18 16h4"/>'),
 BookOpen:lucide('book-open','<path d="M12 7v14"/><path d="M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"/>'),
 HardDrive:lucide('hard-drive','<path d="M22 12H2M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11zM6 16h.01M10 16h.01"/>'),
 House:lucide('house','<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .7-1.5l7-6a2 2 0 0 1 2.6 0l7 6A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>')
});
// Secondary pages keep their own URLs. New feature pages appear in Flow's tools by default.
function sectionOf(key){
 if(baseTabs.some(([id])=>id===key))return key;
 return {setup:'home',queue:'dashboard',history:'dashboard',settings:'settings',help:'settings'}[key]||'flow';
}
function menuHtml(){
 const need=attention().length,section=sectionOf(tab);
 return baseTabs.map(([key,i,label])=>{
  const count=key==='dashboard'&&need?'<i class="rail-count" aria-label="รอคุณจัดการ '+need+' เรื่อง">'+need+'</i>':'';
  return button('tab:'+key,icon(i)+'<span>'+label+'</span>'+count,section===key?'active':'');
 }).join('');
}
function openFlowTools(){
 const hints={products:'ค้นหาและคัดสินค้าตามกฎ',clips:'ลองทำคลิปก่อนเริ่มโพสต์',library:'ดูคลิปที่สร้างไว้',templates:'เลือกดูรูปแบบคลิป'};
 const items=allTabs().filter(t=>t.key!=='flow'&&sectionOf(t.key)==='flow');
 popup('สินค้าและคลิป','<div class="flow-tools">'+items.map(t=>button('tab:'+t.key,
  icon(t.icon)+'<span><b>'+esc(t.label)+'</b><small>'+esc(hints[t.key])+'</small></span>'+icon('ChevronRight'))).join('')+'</div>');
}

/** Everything only a person can settle, the most urgent first. */
function attention(){
 const found=[],holds=state.holds||{};
 const add=(tone,text,detail,buttons)=>found.push({tone,text,detail,buttons});
 if(state.fault)add('red','คิวงานสะดุด '+(state.fault.count>1?state.fault.count+' ครั้ง':''),state.fault.text+' · โปรแกรมกำลังลองใหม่เอง ถ้ายังขึ้นอยู่ ให้ปิดแล้วเปิดโปรแกรมใหม่',button('tab:settings','แจ้งปัญหา'));
 if(holds.codex)add('red','Codex เขียนบทไม่ได้',holds.codex==='credit'?'โควตา Codex หมด งานเขียนบทจะรอจนกว่าจะใช้ได้':'Codex ต้องเข้าสู่ระบบใหม่ งานอื่นที่ไม่ใช้ Codex ทำต่อได้',codexButtons());
 for(const a of state.accounts){
  if(a.service==='sp'&&(holds[a.id]==='captcha'||['challenge','verification','loginRequired'].includes(a.progress)||a.spStatus?.listDenied)){
   // Timed waits are already in account health and the reserve panel. They need no action.
   if(a.spStatus?.remaining>0||a.progress==='verification')continue;
   const opened=a.progress==='challenge';
   const detail=a.progress==='loginRequired'?'เข้าสู่ระบบบัญชีเดิมในหน้าต่าง Shopee ที่เปิดไว้':
    opened?'แก้ในหน้าต่าง Shopee ที่เปิดไว้ โปรแกรมจะตรวจผลให้ภายใน 10 นาที':
    'ตรวจบัญชีเพื่อค้นหาและเติมสินค้าใหม่ สินค้าที่พร้อมในคลังยังใช้ได้';
   add('orange',services.sp+' · '+a.name+' · '+spWaitLabel(a),detail,
    a.progress?button('tab:input','ดูบัญชี','bare'):button('connect:'+a.id,'เปิด Shopee เพื่อตรวจบัญชี','hot'));
   continue;
  }
  if(!holds[a.id])continue;
  const why={login:'ต้องเข้าสู่ระบบใหม่',captcha:'ต้องยืนยันตัวตนในหน้าต่าง Chrome',credit:'เครดิตหรือโควตาหมด',phone:'มือถือต้องตรวจ'}[holds[a.id]]||'รอคุณแก้ไข';
  add('red',services[a.service]+' · '+a.name+' · '+why,'งานที่ใช้บัญชีนี้พักไว้ แก้แล้วจะทำต่อเอง บัญชีอื่นไม่กระทบ',a.service==='ph'?button('tab:phones','ตรวจมือถือ','hot'):button('connect:'+a.id,'เข้าสู่ระบบ','hot'));
 }
 for(const r of state.rows){
  if(r.active&&r.reserveStatus?.low)add('orange',name(r)+' · คลังเหลือใช้ไม่ถึง 6 ชั่วโมง',
   coverageText(r)+' · พร้อมใช้ '+r.reserveStatus.ready+' รายการ'+(r.reserveStatus.fallback?' · ใช้สินค้าเก่าระหว่างพักค้นหาได้ '+r.reserveStatus.fallback+' รายการ':''),button('activity:'+r.id,'ดูสถานะคลัง'));
  const target=destinations.find(k=>r.dest[k].on&&holds['target:'+r.dest[k].account+':'+(r.dest[k].page||r.dest[k].channel||'')]);
  if(target)add('red',name(r)+' · '+destName[target]+' ใช้เพจหรือช่องที่เลือกไม่ได้','เลือกเพจหรือช่องใหม่ แล้วกดทำต่อ',button('dest:'+r.id,'เลือกใหม่','hot'));
  if(holds['row:'+r.id])add('red',name(r)+' · แนวคลิปที่เลือกใช้ไม่ได้แล้ว','เลือกแนวคลิปใหม่ แล้วเริ่มอีกครั้ง',button('templates:'+r.id,'เลือกแนวคลิป','hot'));
 }
 const recent=Date.now()-7*864e5;
 for(const t of state.tasks){
  const title=t.product?.name||t.name||'คลิป',legs=Object.entries(t.legs||{});
  for(const [key,leg] of legs)if(leg.state==='check')add('orange',destName[key]+' · ยังไม่แน่ใจว่าโพสต์ขึ้นหรือยัง',title+' · โปรแกรมไม่ส่งซ้ำ รอผลตรวจหรือคำยืนยันของคุณ',button('task:'+t.id,'ตรวจและยืนยัน','hot'));
  const seen=button('taskSeen:'+t.id,'รับทราบ','bare');
  if(t.stopped&&!t.stopped.seen&&t.stage==='review')add('orange','งานหยุดที่ขั้น '+(stageNames[t.stopped.stage]||t.stopped.stage),title+' · '+t.stopped.why,button('task:'+t.id,'ดูและทำต่อ')+seen);
  if(['partial','publish','failed'].includes(t.stage)&&new Date(t.at)>recent)for(const [key,leg] of legs){
   if(leg.seen)continue;
   if(leg.state==='failed')add('orange',destName[key]+' โพสต์ไม่สำเร็จ',title+(leg.note?' · '+leg.note:'')+' · ช่องทางอื่นไม่กระทบ',button('task:'+t.id,'ดูและลองใหม่')+seen);
   if(leg.holdKind==='late')add('orange',destName[key]+' เลยเวลาแล้ว เก็บคลิปไว้ให้',title,button('task:'+t.id,'เลือกว่าจะโพสต์ไหม')+seen);
  }
 }
 return found;
}
const stageNames={search:'ค้นหาสินค้า',creative:'เขียนบท',render:'สร้างคลิป',publish:'โพสต์'};
const codexButtons=()=>button('codexLogin','เข้าสู่ระบบ Codex','hot')+button('codexCheck',icon('RefreshCw')+' ตรวจอีกครั้ง');
function attentionHtml(limit=99){
 const all=attention();
 return all.slice(0,limit).map(x=>'<div class="attention is-'+x.tone+'">'+icon('TriangleAlert')+'<div class="grow"><b>'+esc(x.text)+'</b><small class="blockline">'+esc(x.detail)+'</small></div><span class="line wrap">'+x.buttons+'</span></div>').join('')+
  (all.length>limit?'<p class="muted">และอีก '+(all.length-limit)+' เรื่อง</p>':'');
}
function bannersHtml(){
 const mode={simulation:tab==='phones'?['simulation','โหมดจำลอง · บัญชี มือถือ และผลงานเป็นของจำลอง ไม่ได้ตรวจอุปกรณ์จริง']:null,development:['development','โหมดพัฒนา · ใช้บัญชีและมือถือจริง · สร้างคลิปและโพสต์จริงเฉพาะเมื่อคุณกด · ส่วนที่ขึ้น “ยังไม่เคยทดสอบกับของจริง” ยังไม่เคยลองกับบริการจริง']}[state.mode]||
  (state.channel==='rc'?['development','รุ่นทดสอบก่อนขาย · บางขั้นตอนยังไม่เคยยืนยันกับบริการจริง ตรวจโพสต์ทุกครั้งหลังใช้งาน']:null);
 return (state.runtimeMode==='settings'?'<div class="block" role="status"><small>เปิดเฉพาะหน้าตั้งค่า · คิวงานยังไม่เริ่มทำงาน</small></div>':'')+
  (mode?'<p class="mode-banner '+mode[0]+'" role="note">'+icon('TriangleAlert')+esc(mode[1])+'</p>':'')+
  (state.offline?'<div class="attention is-orange" role="status">'+icon('TriangleAlert')+'<div class="grow"><b>ต่ออินเทอร์เน็ตไม่ได้ ตั้งแต่ '+at(state.offline)+' น.</b><small class="blockline">งานทั้งหมดรออยู่และจะทำต่อเองเมื่อเน็ตกลับมา ไม่ต้องกดอะไร</small></div></div>':'')+
  (state.fault&&tab!=='dashboard'?'<div class="attention is-red" role="alert">'+icon('TriangleAlert')+'<div class="grow"><b>คิวงานสะดุด โปรแกรมกำลังลองใหม่เอง</b><small class="blockline">'+esc(state.fault.text)+'</small></div>'+button('tab:dashboard','ดูรายละเอียด')+'</div>':'');
}

const thaiDay=s=>new Date(s).toLocaleDateString('th-TH',{day:'numeric',month:'short',timeZone:'Asia/Bangkok'});
const dayKey=s=>new Date(s).toLocaleDateString('sv-SE',{timeZone:'Asia/Bangkok'});
const dayTime=s=>(dayKey(s)===dayKey(Date.now())?'วันนี้':thaiDay(s))+' '+at(s)+' น.';
const fileSize=n=>n>=1e9?(n/1073741824).toFixed(1)+' GB':Math.max(1,Math.round(n/1048576))+' MB';
const skeleton=n=>'<div class="skeleton" aria-hidden="true">'+'<i></i>'.repeat(n)+'</div><p class="sr-only" role="status">กำลังโหลด</p>';
const problem=(text,action)=>'<div class="block page-problem" role="alert">'+icon('TriangleAlert')+'<div class="grow"><b>โหลดข้อมูลไม่สำเร็จ</b><small class="blockline">'+esc(text)+'</small></div>'+button(action,'ลองใหม่')+'</div>';

/** One page's own data. A newer request wins; the page redraws when an answer arrives. */
function remote(){
 return {data:null,error:'',loading:false,at:0,turn:0,
  async load(url,add){
   const mine=++this.turn;this.loading=true;
   try{const got=await fetchJSON(url,{},30000);if(mine===this.turn){this.data=add?add(this.data,got):got;this.error=''}}
   catch(error){if(mine===this.turn)this.error=error.message}
   finally{if(mine===this.turn){this.loading=false;this.at=Date.now();if(!modal.open)draw()}}
  }};
}
// Sign-in of the script writer, used from several pages.
featureTabs.push({key:'',hidden:true,order:0,icon:'',label:'',view:()=>'',async click(action){
 if(action==='codexLogin'){await act('codexLogin');notify('เปิดหน้าต่างเข้าสู่ระบบ Codex แล้ว เสร็จแล้วกดตรวจอีกครั้ง');return true}
 if(action==='codexCheck'){
  const found=await act('codexCheck');
  notify(found.signedIn?'Codex พร้อมแล้ว งานที่รออยู่จะทำต่อเอง':found.note,!found.signedIn);
  setupData.load('/api/setup');return true;
 }
 return false;
}});
