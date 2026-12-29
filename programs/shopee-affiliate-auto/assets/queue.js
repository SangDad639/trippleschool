// หน้าคิวโพสต์. Uses app.js's helpers ($, $$, esc, icon, button, opt, popup, notify, request, refresh, act, cap,
// capNote, firstOff, destName, destIcon, legText, legTone, at, dot, acct, phoneLive…), which exist by the time any of
// these functions runs. The screen sends only ids the server issued: a clip id, a task id, account ids. The file
// itself goes to /api/upload as the raw body; product details and links are read on the server.
Object.assign(icons,{
 ListVideo:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 12H3M16 6H3M12 18H3"/><path d="m16 12 5 3-5 3v-6Z"/></svg>',
 Archive:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="20" height="5" x="2" y="3" rx="1"/><path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8M10 12h4"/></svg>',
 FilePen:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12.5 22H18a2 2 0 0 0 2-2V7l-5-5H6a2 2 0 0 0-2 2v9.5"/><path d="M14 2v4a2 2 0 0 0 2 2h4M13.4 12.6a2 2 0 1 1 3 3L11 21l-4 1 1-4Z"/></svg>',
 History:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5M12 7v5l4 2"/></svg>'
});
const queueIntents={hold:['เก็บไว้รอโพสต์','Archive','ยังไม่ส่งไปไหน เลือกส่งเองภายหลัง ไม่หมดอายุ'],draft:['บันทึกแบบร่าง','FilePen','เก็บเป็นแบบร่างในแอป Shopee ของมือถือ ยังไม่โพสต์'],publish:['โพสต์','Send','โพสต์ตามเวลาที่เลือก เลยเวลาเกิน 2 ชม. จะข้าม']};
const queueShort={hold:'เก็บไว้',draft:'ทำแบบร่าง',publish:'โพสต์เลย'};
const queueIntentName=t=>t.intent==='preview'?'ดูอย่างเดียว':(queueIntents[t.intent]||queueIntents.hold)[0];
let queueForm={clip:'',aiClip:'',product:'',intent:'hold',at:'',dest:{fb:{on:false,account:'',page:''},yt:{on:false,account:'',channel:''},ph:{on:false,account:''}},captions:{fb:'',yt:'',ph:''}};
let queueUpload={busy:false,percent:0,error:''},queueRequestId='',queueShow='open';

const queueInfo=()=>state.postQueue||{clips:[],products:[],limits:{maxMb:300,minSeconds:1,maxSeconds:180,phCaption:150}};
const queueOpen=t=>!taskEnded(t)||t.stage==='check';
const queueTasks=()=>state.tasks.filter(t=>t.kind==='manual'||queueOpen(t)||['drafted','partial'].includes(t.stage));
let queueMore=40;
const queueSendKey=(intent,key)=>intent==='draft'&&key==='ph'?'phoneDraft':publishCap[key];
const queueProducts=()=>{
 const list=[],sel=state.selectedProduct;
 if(sel)list.push({value:'selected',label:(sel.ready?'':'(ยังไม่พร้อม) ')+'จากหน้าสินค้า · '+(sel.name||''),ready:!!sel.ready,note:sel.note||''});
 for(const p of queueInfo().products)list.push({value:'task:'+p.task,label:p.name,ready:true,note:''});
 return list;
};

function queuePhoneLine(id){
 if(!id)return '<small class="orange">ยังไม่ได้เลือกมือถือ</small>';
 const live=phoneLive(id),[label,tone]=phoneLabel(live||{});
 return '<small class="queue-phone '+tone+'">'+dot(tone)+'เลือกไว้แล้ว · '+esc(acct(id)?.name||'')+' · ตอนนี้ '+label+'</small>';
}
function queueDestRow(key){
 const d=queueForm.dest[key],list=state.accounts.filter(a=>a.service===key&&a.connected&&(key!=='ph'||a.serial));
 const select='<select data-q="account:'+key+'" aria-label="'+esc(destName[key])+'">'+opt('',{fb:'เลือกบัญชี Facebook',yt:'เลือกช่อง YouTube',ph:'เลือกมือถือ'}[key],d.account)+list.map(a=>opt(a.id,a.name,d.account)).join('')+'</select>';
 const pages=key==='fb'?pagePicker(d,'data-q="page"'):key==='yt'?channelPicker(d,'data-q="channel"'):'';
 const limit=key==='ph'?queueInfo().limits.phCaption:2200;
 const caption=key==='ph'?'<input data-q="caption:ph" maxlength="'+limit+'" value="'+esc(queueForm.captions.ph)+'" placeholder="แคปชันบรรทัดเดียว ไม่เกิน '+limit+' ตัวอักษร" aria-label="แคปชัน Shopee Video">':'<textarea data-q="caption:'+key+'" rows="2" maxlength="'+limit+'" placeholder="แคปชันของ '+esc(destName[key])+' ใส่ลิงก์ได้" aria-label="แคปชัน '+esc(destName[key])+'">'+esc(queueForm.captions[key])+'</textarea>';
 return '<section class="dest-row queue-dest '+(d.on?'on':'')+'"><button type="button" class="dest-toggle" role="switch" aria-checked="'+d.on+'" data-action="qDest:'+key+'">'+destIcon(key)+'<b>'+destName[key]+'</b><span class="switch" aria-hidden="true"></span></button>'+
 (d.on?'<div class="dest-fields">'+select+pages+'</div>'+(key==='ph'?queuePhoneLine(d.account):'')+(!list.length?'<small class="orange">'+(key==='ph'?'ยังไม่มีมือถือที่ผูกเครื่อง ไปที่หน้าเชื่อมต่อมือถือ':'ยังไม่มีบัญชีที่เชื่อมแล้ว')+'</small>':'')+caption:'')+'</section>';
}
function queueAiRequired(id){
 const clip=queueInfo().clips.find(c=>c.id===id);
 if(clip)return clip.aiLabel===true;
 // A selection from the library may be older than the queue's drop-down list.
 const task=state.tasks.find(t=>t.id===id);
 return task?.aiLabel===true||task?.video?.source==='meta';
}
function queueAiOption(){
 if(!queueForm.dest.ph.on||!queueForm.clip)return '';
 const required=queueAiRequired(queueForm.clip),checked=required||queueForm.aiClip===queueForm.clip;
 return '<label class="line"><input type="checkbox" data-q="aiLabel"'+(checked?' checked':'')+(required?' disabled':'')+'><span>เปิดป้าย “เนื้อหาจาก AI” ใน Shopee Video'+(required?' (อัตโนมัติ)':'')+'</span></label>';
}
function queueClipPicker(){
 const info=queueInfo(),chosen=info.clips.find(c=>c.id===queueForm.clip);
 const options=opt('','เลือกคลิปที่มีอยู่',queueForm.clip)+info.clips.map(c=>opt(c.id,(c.kind==='task'||c.source==='render'?'คลิปที่ทำเสร็จ · ':'อัปโหลด · ')+(c.name||'คลิป')+(c.seconds?' · '+Math.round(c.seconds)+' วิ':''),queueForm.clip)).join('');
 const progress=queueUpload.busy?'<div class="queue-progress" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="'+queueUpload.percent+'" aria-label="กำลังอัปโหลด"><i style="width:'+queueUpload.percent+'%"></i></div><small>กำลังส่งไฟล์ '+queueUpload.percent+'% · โปรแกรมจะตรวจว่าเป็น MP4 จริงและอ่านความยาว</small>':'';
 const preview=chosen&&chosen.kind!=='task'?'<video class="queue-video" src="/api/clip?id='+esc(chosen.id)+'" controls preload="metadata" playsinline aria-label="ตัวอย่างคลิป"></video>':chosen?'<small>คลิปจากงาน Flow · เปิดดูได้ในผลลัพธ์ของชุด</small>':'';
 return '<div class="queue-clip"><div class="line wrap">'+button('qPick',icon('Upload')+' เลือกไฟล์ MP4','hot',queueUpload.busy)+'<input id="qFile" type="file" accept="video/mp4,.mp4" hidden><select data-q="clip" aria-label="คลิปที่มีอยู่">'+options+'</select></div>'+
 '<small>MP4 ไม่เกิน '+info.limits.maxMb+' MB ยาว '+info.limits.minSeconds+'–'+info.limits.maxSeconds+' วินาที · ไฟล์เก็บในโฟลเดอร์งานของโปรแกรม</small>'+progress+(queueUpload.error?'<small class="red" role="alert">'+esc(queueUpload.error)+'</small>':'')+preview+'</div>';
}
function queueIntentPicker(){
 const dests=destinations.filter(k=>queueForm.dest[k].on);
 return '<div class="queue-intents" role="radiogroup" aria-label="วิธีส่ง">'+Object.entries(queueIntents).map(([key,[label,ic,hint]])=>{
  const off=key==='hold'?'':key==='draft'&&dests.some(k=>k!=='ph')?'บันทึกแบบร่างได้เฉพาะ Shopee Video ปิดช่องทางอื่นก่อน':firstOff(dests.map(k=>queueSendKey(key,k)));
  const on=queueForm.intent===key;
  return '<button type="button" role="radio" aria-checked="'+on+'" class="queue-intent '+(on?'on':'')+'" data-action="qIntent:'+key+'" '+(off?'disabled':'')+'>'+icon(ic)+'<b>'+label+'</b><small>'+esc(off||hint)+'</small></button>';
 }).join('')+'</div>'+(queueForm.intent==='publish'?'<label class="queue-at">เวลาโพสต์ (เวลาไทย) · เว้นว่างเพื่อโพสต์ทันที<input type="datetime-local" data-q="at" value="'+esc(queueForm.at)+'"></label>':'');
}
function queueFormView(){
 const products=queueProducts();
 return '<section class="block queue-form" aria-labelledby="qFormTitle"><h2 id="qFormTitle">เพิ่มคลิปเข้าคิว</h2>'+
 '<div class="queue-step"><h3><span>1</span>คลิป</h3>'+queueClipPicker()+'</div>'+
 '<div class="queue-step"><h3><span>2</span>สินค้า</h3><select data-q="product" aria-label="สินค้า">'+opt('','เลือกสินค้าที่มีลิงก์แล้ว',queueForm.product)+products.map(p=>opt(p.value,p.label,queueForm.product)).join('')+'</select>'+
 (products.find(p=>p.value===queueForm.product&&!p.ready)?'<small class="orange">'+esc(products.find(p=>p.value===queueForm.product).note)+'</small>':'')+(!products.length?'<small>ยังไม่มีสินค้าที่มีลิงก์ ไปที่หน้าสินค้า Shopee เพื่อค้นหาและสร้างลิงก์</small>':'')+'</div>'+
 '<div class="queue-step"><h3><span>3</span>ช่องทางและแคปชัน</h3><div class="stack">'+destinations.map(queueDestRow).join('')+queueAiOption()+'</div></div>'+
 '<div class="queue-step"><h3><span>4</span>วิธีส่ง</h3>'+queueIntentPicker()+'</div>'+
 '<div class="pair queue-submit"><small>ปุ่มนี้เพิ่มเข้าคิวเท่านั้น “เก็บไว้รอโพสต์” ไม่ส่งอะไรออกไป</small>'+button('qAdd',icon('Plus')+' เพิ่มเข้าคิว','hot',queueUpload.busy)+'</div></section>';
}
function queueAiProof(key,leg){
 if(key!=='ph')return '';
 if(leg.receipt?.aiLabel===true)return 'ตรวจแล้วว่าเปิดป้ายเนื้อหาจาก AI ก่อนโพสต์';
 if(!leg.receipt&&leg.draftReceipt?.aiLabel===true)return 'ตรวจแล้วว่าเปิดป้ายเนื้อหาจาก AI ก่อนบันทึกแบบร่าง';
 return '';
}
function queueLegLine(t,key,leg){
 leg=displayLeg(t,leg);
 const tone=leg.phoneWait?'orange':leg.state==='draft'?'green':legTone(leg);
 const text=leg.phoneWait?'รอมือถือ':leg.state==='wait'&&t.intent==='hold'?'เก็บไว้ ยังไม่ส่ง':leg.state==='wait'&&t.intent==='draft'?'รอบันทึกแบบร่าง':legText(leg);
 const note=leg.phoneWait||leg.note||'';
 const proof=[leg.receipt&&'มีหลักฐานโพสต์',leg.draftReceipt&&'มีหลักฐานแบบร่าง',queueAiProof(key,leg),...(leg.evidence||[]).map(f=>'ไฟล์ '+f)].filter(Boolean).join(' · ');
 return '<li class="queue-leg"><span class="line">'+destIcon(key)+'<b>'+destName[key]+'</b></span><span class="'+tone+'">'+dot(tone)+esc(text)+'</span>'+(note?'<small>'+esc(note)+'</small>':'')+(proof?'<small class="queue-proof">'+esc(proof)+'</small>':'')+legActions(t,key,leg)+'</li>';
}
function queueCard(t){
 const r=state.rows.find(r=>r.id===t.row),open=queueOpen(t);
 const who=t.kind==='manual'?'เพิ่มจากคิวโพสต์':'จาก Flow · '+esc(r?name(r):t.name);
 const live=open&&t.stage!=='check',canDraft=Object.keys(t.legs||{}).every(k=>k==='ph'),unsent=!Object.values(t.legs||{}).some(l=>l.submitted||l.receipt||l.running||['done','draft'].includes(l.state));
 const intents=live&&t.intent!=='preview'?Object.keys(queueIntents).filter(k=>k!==t.intent&&(k!=='draft'||canDraft)).map(k=>button('qSetIntent:'+t.id+':'+k,icon(queueIntents[k][1])+' '+queueShort[k],'',k!=='hold'&&!!firstOff(Object.keys(t.legs||{}).map(d=>queueSendKey(k,d))))).join(''):
  t.stage==='drafted'?button('qSetIntent:'+t.id+':publish',icon('Send')+' โพสต์จากแบบร่าง','',!cap('publishPh').on):'';
 const later=live&&t.intent==='publish'?(new Date(t.at)>Date.now()||Object.values(t.legs||{}).some(l=>l.spaced)?button('qNow:'+t.id,icon('Send')+' โพสต์ทันทีที่พร้อม'):'')+(unsent?button('qMove:'+t.id,icon('Clock')+' เลื่อนเวลา'):''):'';
 const edit=live&&t.kind==='manual'&&unsent?button('qEdit:'+t.id,icon('FilePen')+' แก้แคปชัน'):'';
 const controls=live?(t.paused?button('qResume:'+t.id,icon('Play')+' ทำต่อ'):button('qPause:'+t.id,icon('Pause')+' พัก'))+button('qCancel:'+t.id,t.kind==='manual'?'หยุดงานนี้':'ข้ามรอบนี้','bare red'):'';
 return '<article class="social-account-card queue-card'+(open?'':' is-closed')+'"><div class="pair connection-card-head"><div><h3>'+esc(t.product?.name||t.name||'คลิป')+'</h3><small>'+who+' · '+(live?stage(t)+' · ':'')+dayTime(t.at)+(t.seconds?' · '+Math.round(t.seconds)+' วินาที':'')+'</small></div><span class="queue-badge is-'+esc(t.intent||'hold')+'">'+esc(queueIntentName(t))+'</span></div>'+
 (t.intentNote?'<p class="phone-fix">'+icon('TriangleAlert')+'<span>'+esc(t.intentNote)+'</span></p>':'')+(t.parked&&t.parked!==t.intentNote?'<small class="connection-cap" role="note">'+icon('TriangleAlert')+' '+esc(t.parked)+'</small>':'')+
 '<ul class="queue-legs">'+Object.entries(t.legs||{}).map(([k,l])=>queueLegLine(t,k,l)).join('')+'</ul>'+
 '<div class="line wrap connection-actions">'+edit+later+intents+controls+button('task:'+t.id,icon('Eye')+' ดูคลิปและผล','bare')+button('qHistory:'+t.id,icon('History')+' ประวัติ','bare')+'</div></article>';
}
function queueHistory(t){
 const r=state.rows.find(r=>r.id===t.row),events=t.kind==='manual'?(t.events||[]):(r?.events||[]);
 const made=(t.history||[]).map(h=>'<li><time>'+at(h.at)+'</time><span>'+esc(h.why)+' · เคยถึงขั้น '+esc(stage({stage:h.stage})||h.stage)+'</span></li>').join('');
 const proof=Object.entries(t.legs||{}).map(([k,l])=>[destName[k],l.receipt&&'โพสต์ '+String(typeof l.receipt==='object'?JSON.stringify(l.receipt):l.receipt).slice(0,120),l.draftReceipt&&'แบบร่าง',queueAiProof(k,l),l.url,...(l.evidence||[])].filter(Boolean)).filter(x=>x.length>1).map(x=>'<li>'+x.map(esc).join(' · ')+'</li>').join('');
 popup('ประวัติ · '+esc(t.product?.name||t.name||'คลิป'),'<div class="stack"><h3>หลักฐานรายช่องทาง</h3>'+(proof?'<ul class="queue-proof-list">'+proof+'</ul>':'<p>ยังไม่มีหลักฐาน</p>')+(made?'<h3>ทำใหม่เพราะเปลี่ยนการตั้งค่า</h3><ol>'+made+'</ol>':'')+'<h3>'+(t.kind==='manual'?'เหตุการณ์':'เหตุการณ์ของทั้งชุด')+'</h3><ol>'+events.slice(0,60).map(e=>'<li><time>'+at(e.at)+'</time><span>'+esc(e.text)+'</span></li>').join('')+'</ol></div>');
}
function queueView(){
 const all=queueTasks(),order=(a,b)=>queueShow==='open'?a.at.localeCompare(b.at):b.at.localeCompare(a.at);
 const picked=all.filter(t=>queueShow==='open'?queueOpen(t):!queueOpen(t)).sort(order),shown=picked.slice(0,queueMore);
 const tabs='<div class="line queue-filter" role="tablist">'+[['open','รอส่ง / กำลังทำ'],['closed','จบแล้ว']].map(([k,l])=>'<button type="button" role="tab" aria-selected="'+(queueShow===k)+'" data-action="qShow:'+k+'" class="'+(queueShow===k?'active':'')+'">'+l+' · '+all.filter(t=>k==='open'?queueOpen(t):!queueOpen(t)).length+'</button>').join('')+'</div>';
 return title('คิวโพสต์','คลิปเดียวกันลงหลายช่องทาง แคปชันและผลแยกช่อง · เวลาไทย')+'<div class="queue-layout">'+queueFormView()+
 '<section class="queue-list" aria-label="งานในคิว">'+tabs+(shown.map(queueCard).join('')||'<div class="block empty"><p>'+(queueShow==='open'?'ยังไม่มีงานรอส่ง เพิ่มคลิปจากแบบฟอร์มนี้ หรือเปิดชุดที่หน้า Flow อัตโนมัติ':'ยังไม่มีงานที่จบแล้ว')+'</p></div>')+(picked.length>shown.length?'<div class="center">'+button('qMore','ดูเพิ่มอีก '+(picked.length-shown.length)+' งาน')+'</div>':'')+(queueShow==='closed'?button('tab:history','ดูประวัติทั้งหมด','bare'):'')+'</section></div>';
}
function queueRedraw(){if(tab==='queue'&&!modal.open)draw()}
function queueUploadFile(file){
 const limits=queueInfo().limits;
 queueUpload={busy:false,percent:0,error:''};
 if(!/\.mp4$/i.test(file.name)&&file.type!=='video/mp4'){queueUpload.error='เลือกไฟล์ MP4';return queueRedraw()}
 if(file.size>limits.maxMb*1024*1024){queueUpload.error='ไฟล์ใหญ่เกิน '+limits.maxMb+' MB';return queueRedraw()}
 queueUpload.busy=true;queueRedraw();
 const xhr=new XMLHttpRequest();
 xhr.open('POST','/api/upload');
 xhr.setRequestHeader('X-App-Token',token);xhr.setRequestHeader('Content-Type','video/mp4');xhr.setRequestHeader('X-File-Name',encodeURIComponent(file.name.slice(-120)));
 xhr.upload.onprogress=e=>{if(e.lengthComputable){queueUpload.percent=Math.round(e.loaded/e.total*100);const bar=$('.queue-progress i');if(bar)bar.style.width=queueUpload.percent+'%'}};
 xhr.onload=async()=>{
  let data={};try{data=JSON.parse(xhr.responseText)}catch{}
  queueUpload.busy=false;
  if(xhr.status!==200){queueUpload.error=data.error||'อัปโหลดไม่สำเร็จ';return queueRedraw()}
  queueForm.clip=data.clip.id;queueForm.aiClip='';notify('รับคลิปแล้ว · '+Math.round(data.clip.seconds)+' วินาที');
  try{await refresh(false)}catch{}
  queueRedraw();
 };
 xhr.onerror=()=>{queueUpload={busy:false,percent:0,error:'การเชื่อมต่อขาดระหว่างส่งไฟล์ กรุณาลองใหม่'};queueRedraw()};
 xhr.send(file);
}
async function queueSubmit(){
 const f=queueForm;
 if(!f.clip)throw Error('เลือกคลิปก่อน');
 if(!f.product)throw Error('เลือกสินค้าก่อน');
 const on=destinations.filter(k=>f.dest[k].on);
 if(!on.length)throw Error('เปิดอย่างน้อย 1 ช่องทาง');
 const missing=on.find(k=>!f.dest[k].account||(k==='fb'&&!f.dest.fb.page)||(k==='yt'&&channelMissing(f.dest.yt))||!f.captions[k].trim());
 if(missing)throw Error('เลือก'+(missing==='fb'?'เพจ ':missing==='yt'?'ช่อง ':'')+'บัญชี และเขียนแคปชันของ '+destName[missing]+' ให้ครบ');
 queueRequestId=queueRequestId||crypto.randomUUID();
 const product=f.product==='selected'?{from:'selected'}:{from:'task',id:f.product.slice(5)};
 const aiLabel=f.dest.ph.on&&(queueAiRequired(f.clip)||f.aiClip===f.clip);
 const result=await act('queueAdd',{requestId:queueRequestId,clip:f.clip,aiLabel,product,intent:f.intent,at:f.intent==='publish'?f.at:'',dest:f.dest,captions:f.captions});
 queueRequestId='';queueShow='open';
 queueForm={...queueForm,clip:'',aiClip:'',captions:{fb:'',yt:'',ph:''}};
 notify(result.reused?'งานนี้อยู่ในคิวแล้ว':'เพิ่มเข้าคิวแล้ว · '+queueIntents[f.intent][0]);
 queueRedraw();
}
async function queueClick(action,key,index){
 if(action==='qPick'){$('#qFile').click();return true}
 if(action==='qDest'){queueForm.dest[key].on=!queueForm.dest[key].on;if(queueForm.intent==='draft'&&key!=='ph'&&queueForm.dest[key].on)queueForm.intent='hold';queueRedraw();return true}
 if(action==='qIntent'){queueForm.intent=key;queueRedraw();return true}
 if(action==='qMore'){queueMore+=40;queueRedraw();return true}
 if(action==='qShow'){queueMore=40;queueShow=key;queueRedraw();return true}
 if(action==='qAdd'){await queueSubmit();return true}
 if(action==='qSetIntent'){await act('queueIntent',{taskId:key,intent:index});notify('เปลี่ยนเป็น '+queueIntents[index][0]+' แล้ว');return true}
 if(action==='qPause'){await act('queuePause',{taskId:key});notify('พักงานนี้แล้ว');return true}
 if(action==='qResume'){await act('queueResume',{taskId:key});notify('ทำงานนี้ต่อแล้ว');return true}
 if(action==='qCancel'){await act('queueCancel',{taskId:key});notify('หยุดงานนี้แล้ว เก็บประวัติและหลักฐานไว้');return true}
 if(action==='qNow'){await act('queueNow',{taskId:key});notify('จะโพสต์ทันทีที่คลิปพร้อม ไม่รอเวลา');return true}
 if(action==='qMove'){const t=state.tasks.find(t=>t.id===key);popup('เลื่อนเวลาโพสต์','<div class="stack"><p>'+esc(t.product?.name||t.name||'คลิป')+' · เดิม '+dayTime(t.at)+'</p>'+field('วันและเวลาใหม่ (เวลาไทย)','moveAt',new Date(new Date(t.at).getTime()+7*36e5).toISOString().slice(0,16),'datetime-local','required')+'</div>',footer('qMoveYes:'+key,'เลื่อนเวลา'));return true}
 if(action==='qMoveYes'){if(!$('#moveAt').reportValidity())return true;await act('queueMove',{taskId:key,at:$('#moveAt').value});modal.close();notify('เลื่อนเวลาแล้ว');return true}
 if(action==='qEdit'){
  const t=state.tasks.find(t=>t.id===key),max=k=>k==='ph'?queueInfo().limits.phCaption:2200;
  popup('แก้แคปชัน','<div class="stack">'+Object.keys(t.legs).map(k=>'<label>'+destName[k]+'<textarea rows="4" data-edit-caption="'+k+'" maxlength="'+max(k)+'">'+esc(t.creative?.captions?.[k]||'')+'</textarea></label>').join('')+'<small>ใช้คลิปเดิม ไม่สร้างใหม่</small></div>',footer('qEditYes:'+key));return true}
 if(action==='qEditYes'){await act('queueEdit',{taskId:key,captions:Object.fromEntries($$('[data-edit-caption]').map(el=>[el.dataset.editCaption,el.value]))});modal.close();notify('บันทึกแคปชันแล้ว');return true}
 if(action==='qNoPost'){
  popup('ยืนยันว่าไม่มีโพสต์จริง','<p>เปิดดู '+esc(destName[index])+' แล้วไม่พบโพสต์ของคลิปนี้ใช่ไหม ระบบจะเก็บบันทึกการส่งครั้งก่อนไว้ แล้วส่งใหม่เฉพาะช่องทางนี้ 1 ครั้ง</p><small>ถ้ายังไม่ได้ตรวจ ให้ตรวจก่อน เพื่อไม่ให้โพสต์ซ้ำ</small>',button('close','ยกเลิก')+button('qNoPostYes:'+key+':'+index,'ไม่มีโพสต์จริง ส่งใหม่','hot'));return true}
 if(action==='qNoPostYes'){const done=await act('legNoPost',{taskId:key,dest:index});modal.close();notify(done?.closed||'จะส่งใหม่เฉพาะ '+destName[index]);return true}
 if(action==='qHistory'){queueHistory(state.tasks.find(t=>t.id===key));return true}
 return false;
}
document.addEventListener('input',event=>{
 const el=event.target,k=el.dataset?.q;if(!k)return;
 if(k.startsWith('caption:'))queueForm.captions[k.slice(8)]=el.value;
 if(k==='at')queueForm.at=el.value;
});
document.addEventListener('change',event=>{
 const el=event.target;
 if(el.id==='qFile'&&el.files[0]){queueUploadFile(el.files[0]);el.value='';return}
 const k=el.dataset?.q;if(!k)return;
 if(k==='clip'){queueForm.clip=el.value;queueForm.aiClip=''}
 if(k==='aiLabel')queueForm.aiClip=el.checked?queueForm.clip:'';
 if(k==='product')queueForm.product=el.value;
 if(k==='page'){queueForm.dest.fb.page=el.value;el.size=1}
 if(k==='channel')queueForm.dest.yt.channel=el.value;
 if(k.startsWith('account:')){const d=k.slice(8);queueForm.dest[d].account=el.value;if(d==='fb')queueForm.dest.fb.page='';if(d==='yt')queueForm.dest.yt.channel=''}
 if(k==='clip'||k==='product'||k.startsWith('account:'))queueRedraw();
});
featureTabs.push({key:'queue',order:6,icon:'ListVideo',label:'คิวโพสต์',view:queueView,click:queueClick});
