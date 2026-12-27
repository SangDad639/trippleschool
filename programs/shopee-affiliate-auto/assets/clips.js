// หน้าทดลองสร้างคลิป. Uses app.js's helpers ($, esc, icon, button, popup, request, refresh, act, cap, capNote…),
// which exist by the time any of these functions runs. The server checks every script again; the screen
// only shows and sends what the person chose. Nothing on this page posts: "ส่งเข้าคิว" asks first.
Object.assign(icons,{
 Clapperboard:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.2 6 3 11l-.9-2.4c-.3-1.1.3-2.2 1.3-2.5l13.5-4c1.1-.3 2.2.3 2.5 1.3Z"/><path d="m6.2 5.3 3.1 3.9M12.4 3.4l3.1 4"/><path d="M3 11h18v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/></svg>',
 Download:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5M12 15V3"/></svg>',
 Send:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/></svg>'
});
const CLIP_BANDS={one:[80,110],bridge:[125,150],last:[100,125]},CLIP_SLACK=8;
const CLIP_LIMITS={fb:1500,yt:100,ph:150};
const clipVoice={woman:'ผู้หญิงพูด',man:'ผู้ชายพูด',voiceover:'เสียงบรรยาย'};
const clipReqState={intent:['กำลังส่ง','blue'],sent:['ส่งแล้ว รอผล','blue'],done:['ได้แล้ว','green'],refused:['Meta AI ไม่ทำให้','red'],rejected:['ไม่ผ่านการตรวจ','red'],quota:['โควตาหมด','red'],unsent:['ไม่ได้ส่ง','dim'],abandoned:['ยกเลิกแล้ว','dim']};
const clipJobText={running:['กำลังทำ','blue'],done:['เสร็จแล้ว','green'],waiting:['ยังรอผล','orange'],stopped:['ยังไม่ผ่าน','orange'],error:['ไม่สำเร็จ','red']};
let clipTask='',clipStatus={id:'',data:null},clipDraft=null,clipSig='',clipTimer=0,clipFocus=null;

const clipSaid=s=>(String(s||'').match(/[฀-๿A-Za-z0-9]/g)||[]).length;
const clipBand=(i,n)=>n===1?CLIP_BANDS.one:i>=n-1?CLIP_BANDS.last:CLIP_BANDS.bridge;
const clipFind=id=>state.tasks.find(t=>t.id===id);
const clipOpen=t=>t.stage==='review'&&!t.running;
const clipCandidates=()=>state.tasks.filter(t=>t.product?.name).slice().reverse();
const clipJob=id=>state.clipJobs?.[id];
const clipBusy=id=>clipJob(id)?.state==='running';
const clipFile=(t,kind,extra='')=>'/api/clip-file?task='+encodeURIComponent(t.id)+'&kind='+kind+extra;
const clipMoney=v=>typeof v==='number'?v.toLocaleString('th-TH',{maximumFractionDigits:2})+' บาท':'';
const clipMade=t=>{const r=clipStatus.id===t.id&&clipStatus.data?.render?.receipt;return !!(r&&t.video&&t.creative&&r.creativeHash===t.creative.hash&&r.outputHash===t.video.hash)};
const clipLink=s=>/^https:\/\/s\.shopee\.co\.th\/[\w-]+$/.test(s||'')?'<a href="'+esc(s)+'" target="_blank" rel="noopener noreferrer">'+esc(s)+'</a>':esc(s||'');

function clipDraftFor(t){
 const c=t.creative;
 if(!c){clipDraft=null;return null}
 if(!clipDraft||clipDraft.task!==t.id||clipDraft.hash!==c.hash)
  clipDraft={task:t.id,hash:c.hash,scene:c.scene||'',presenter:c.presenter||'',parts:[...(c.parts||[])],captions:{fb:'',yt:'',ph:'',...(c.captions||{})}};
 return clipDraft;
}
function clipCount(text,[least,most]){
 const n=clipSaid(text),tone=n>most+CLIP_SLACK||n<least-CLIP_SLACK?'red':n>most||n<least?'orange':'green';
 return '<small class="clip-count '+tone+'">'+n+' ตัวอักษร · ควร '+least+'–'+most+'</small>';
}
function clipLimit(text,limit){
 const n=String(text||'').length;
 return '<small class="clip-count '+(n>limit?'red':'dim')+'">'+n+' / '+limit+'</small>';
}
function clipPicker(){
 const chosen=state.selectedProduct,rows=state.rows.filter(r=>r.designs?.length);
 const hand=chosen?'<div class="social-account-card clip-handover"><div class="pair"><b>'+esc(chosen.name)+'</b><span class="'+(chosen.ready?'green':'orange')+'">'+dot(chosen.ready?'green':'orange')+(chosen.ready?'มีลิงก์แล้ว':'ยังไม่พร้อม')+'</span></div>'+
  '<small>'+esc(clipMoney(chosen.price))+(chosen.shop?' · '+esc(chosen.shop):'')+'</small>'+(chosen.note?'<small class="orange">'+esc(chosen.note)+'</small>':'')+
  (rows.length?'<label>ใช้แนวคลิปและ Meta AI ของชุด<select id="clipRow">'+rows.map(r=>opt(r.id,name(r),rows[0].id)).join('')+'</select></label>':'<small class="orange">ยังไม่มีชุดที่เปิดแนวคลิป ตั้งที่หน้า Flow ก่อน</small>')+
  '<div class="line">'+button('clipFromProduct',icon('Plus')+' ทดลองกับสินค้านี้','hot',!chosen.ready||!rows.length)+'</div></div>'
  :'<small class="connection-detail">เลือกสินค้าได้ที่หน้าสินค้า Shopee หรือเลือกจากผลทดสอบด้านล่าง</small>';
 const list=clipCandidates().map(t=>{
  const r=state.rows.find(x=>x.id===t.row),tags=[t.creative?'มีบท':'',t.video?'มีคลิป':'',clipOpen(t)?'':stage(t)].filter(Boolean).join(' · ');
  return button('clipPick:'+t.id,'<span class="grow"><b>'+esc(t.product.name)+'</b><small class="blockline">'+esc(r?name(r):t.name)+' · '+esc(clipMoney(t.product.price))+(tags?' · '+esc(tags):'')+'</small></span>'+icon('ChevronRight'),'choice'+(t.id===clipTask?' selected':''));
 }).join('');
 return '<section class="block clip-pick" aria-label="เลือกสินค้า"><h2>เลือกสินค้า</h2>'+hand+'<div class="stack clip-list">'+(list||'<small>ยังไม่มีงานที่ได้สินค้า กด “ดูสินค้าและลิงก์ 1 ครั้ง” ที่หน้า Flow ก่อน</small>')+'</div></section>';
}
function clipJobLine(t){
 const job=clipJob(t.id);if(!job)return '';
 const [label,tone]=clipJobText[job.state]||clipJobText.error,what=job.kind==='render'?'สร้างคลิป':'เขียนบท';
 return '<p class="clip-job '+tone+'" role="status">'+(job.state==='running'?'<i class="phone-spin" aria-hidden="true"></i>':dot(tone))+'<span><b>'+what+' · '+label+'</b>'+(job.note?'<small>'+esc(job.note)+'</small>':'')+'</span></p>';
}
function clipScript(t){
 const d=clipDraftFor(t),open=clipOpen(t),busy=clipBusy(t.id),c=t.creative;
 const len=String(t.config?.length??'auto');
 const head='<div class="pair clip-head"><h3>บทพูดและแคปชัน</h3><div class="line"><label class="clip-inline">ความยาว<select id="clipLength">'+[['auto','AI เลือก'],['10','10 วินาที'],['20','20 วินาที'],['30','30 วินาที']].map(([v,l])=>opt(v,l,len)).join('')+'</select></label>'+
  button('clipCreative',icon('RefreshCw')+(c?' เขียนใหม่':' เขียนบทและแคปชัน'),c?'':'hot',!open||busy||!cap('creative').on)+'</div></div>'+capNote('creative');
 const checks=(clipStatus.id===t.id&&clipStatus.data?.checks)||[];
 const problems=checks.length&&!c?'<ul class="clip-checks" role="alert">'+checks.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul>':'';
 if(!d)return '<section class="block clip-script">'+head+problems+'<small>ยังไม่มีบท กดเขียนบทเพื่อให้ AI เลือกแนวคลิป ฉาก ผู้นำเสนอ และเขียนแคปชันจากข้อมูลสินค้าจริง</small></section>';
 const n=d.parts.length;
 const parts=d.parts.map((p,i)=>'<label class="clip-field">ช่วงที่ '+(i+1)+' · '+(i*10)+'–'+((i+1)*10)+' วินาที<textarea id="clipPart'+i+'" data-clip="part" data-index="'+i+'" rows="3" '+(open?'':'readonly')+'>'+esc(p)+'</textarea>'+clipCount(p,clipBand(i,n))+'</label>').join('');
 const caps=['fb','yt','ph'].map(k=>'<label class="clip-field"><span class="clip-label">'+destIcon(k)+destName[k]+'</span><textarea id="clipCap'+k+'" data-clip="caption" data-key="'+k+'" rows="'+(k==='fb'?4:2)+'" '+(open?'':'readonly')+'>'+esc(d.captions[k])+'</textarea>'+clipLimit(d.captions[k],CLIP_LIMITS[k])+'</label>').join('');
 return '<section class="block clip-script">'+head+
  '<div class="clip-facts"><span>'+icon('Clapperboard')+esc(c.styleName||c.style)+'</span><span>'+esc(clipVoice[c.voice]||'')+'</span><span>'+esc(c.length)+' วินาที</span><span>'+(c.source==='person'?'แก้เอง':'AI เขียน')+'</span></div>'+
  '<div class="clip-grid2"><label class="clip-field">ฉาก<textarea id="clipScene" data-clip="scene" rows="2" '+(open?'':'readonly')+'>'+esc(d.scene)+'</textarea></label><label class="clip-field">ผู้นำเสนอ<textarea id="clipPresenter" data-clip="presenter" rows="2" '+(open?'':'readonly')+'>'+esc(d.presenter)+'</textarea></label></div>'+
  '<h4>บทพูด</h4>'+parts+'<h4>ตัวอย่างแคปชัน · ลิงก์ Affiliate ใส่ให้ตอนโพสต์</h4>'+caps+
  '<div class="line clip-actions">'+button('clipEdit',icon('Check')+' บันทึกบทที่แก้','',!open||busy)+'<small>ระบบตรวจบทกับข้อมูลสินค้าทุกครั้ง ห้ามใส่ลิงก์หรือโปรโมชันที่ไม่มีจริง</small></div></section>';
}
function clipRequests(t){
 const data=clipStatus.id===t.id?clipStatus.data:null,reqs=data?.render?.requests||[],unclear=data?.render?.unclear||[];
 if(!reqs.length)return '';
 const rows=reqs.map(r=>{const [label,tone]=clipReqState[r.state]||clipReqState.sent,what=r.kind==='image'?'ภาพต้นแบบ':'คลิปช่วงที่ '+r.index;
  return '<li><span class="'+tone+'">'+dot(tone)+esc(what)+' · '+label+'</span>'+(r.note?'<small>'+esc(r.note)+'</small>':'')+(unclear.includes(r.id)?button('clipAbandon:'+r.id,'ตรวจแชทแล้ว ยืนยันสร้างใหม่','danger'):'')+'</li>'}).join('');
 return '<ol class="clip-requests" aria-label="คำขอที่ส่ง Meta AI">'+rows+'</ol>';
}
function clipRender(t){
 const open=clipOpen(t),busy=clipBusy(t.id),receipt=clipMade(t);
 const started=(clipStatus.id===t.id&&clipStatus.data?.render?.requests?.length)||0;
 const player=receipt?'<div class="clip-player"><video controls playsinline preload="metadata" src="'+esc(clipFile(t,'clip'))+'"></video><div class="stack"><b>'+esc(t.video.seconds)+' วินาที · '+esc(t.video.width)+'×'+esc(t.video.height)+'</b><small>ตรวจแล้ว: เล่นได้ แนวตั้ง 9:16 ความยาวและเสียงตรงบท</small><a class="button" href="'+esc(clipFile(t,'clip','&download=1'))+'" download>'+icon('Download')+' ดาวน์โหลดคลิป</a></div></div>'
  :t.image?'<div class="clip-player"><img src="'+esc(t.image)+'" alt="ภาพต้นแบบ" width="180" height="320"></div>':'';
 return '<section class="block clip-render"><div class="pair clip-head"><h3>คลิปจาก Meta AI</h3>'+
  button('clipRender',icon('Video')+(started&&!receipt?' ตรวจผลและทำต่อ':' สร้างคลิป'),receipt?'':'hot',!open||busy||!t.creative||!cap('render').on||receipt)+'</div>'+capNote('render')+
  '<small>เริ่มที่ 10 วินาที แล้วต่อทีละ 10 วินาทีตามบท ใช้บัญชี Meta AI ของชุดนี้ ถ้าโปรแกรมปิดกลางทาง จะตรวจคำขอเดิมก่อน ไม่ส่งซ้ำ</small>'+
  clipRequests(t)+player+'</section>';
}
function clipQueueBlock(t){
 const r=state.rows.find(x=>x.id===t.row),dests=r?usedDests(r):[],receipt=clipMade(t);
 const off=firstOff(dests.map(k=>publishCap[k]));
 const why=!clipOpen(t)?'อยู่ในคิวแล้ว · '+stage(t):!receipt?'สร้างคลิปก่อน':!dests.length?'ชุดนี้ยังไม่ได้เลือกปลายทาง':off;
 return '<section class="block clip-queue"><div class="pair clip-head"><div><h3>ส่งเข้าคิวโพสต์</h3><small>ปุ่มอื่นในหน้านี้ไม่โพสต์ คลิปเข้าคิวเมื่อคุณกดปุ่มนี้เท่านั้น</small></div>'+
  button('clipQueue',icon('Send')+' ส่งเข้าคิว','',!!why)+'</div>'+(why?'<small class="connection-cap" role="note">'+icon('TriangleAlert')+' '+esc(why)+'</small>':'<small>'+dests.map(k=>esc(destName[k])).join(' · ')+'</small>')+'</section>';
}
function clipsView(){
 const t=clipTask&&clipFind(clipTask);
 const work=t?'<div class="clip-work"><section class="block clip-product"><div class="pair"><div><h2>'+esc(t.product.name)+'</h2><small>'+esc(clipMoney(t.product.price))+(t.product.shop?' · '+esc(t.product.shop):'')+'</small></div><span class="'+(clipOpen(t)?'green':'dim')+'">'+dot(clipOpen(t)?'green':'dim')+(clipOpen(t)?'ทดลองได้':esc(stage(t)))+'</span></div>'+
  (t.affiliate?'<div class="format-example-link">'+clipLink(t.affiliate)+'</div>':'')+clipJobLine(t)+'</section>'+clipScript(t)+clipRender(t)+clipQueueBlock(t)+'</div>'
  :'<div class="clip-work"><div class="block empty"><span class="symbol">'+icon('Clapperboard')+'</span><h2>เลือกสินค้าทางซ้าย</h2><p>เขียนบท ดูแคปชัน และสร้างคลิปตัวอย่างได้ก่อนตัดสินใจโพสต์</p></div></div>';
 return title('ทดลองสร้างคลิป','เลือกสินค้า เขียนบทและแคปชัน แล้วสร้างคลิปด้วย Meta AI · ปุ่มดูตัวอย่างไม่โพสต์')+'<div class="clip-layout">'+clipPicker()+work+'</div>';
}
async function clipLoadStatus(){
 const id=clipTask;if(!id)return;
 try{
  const data=await fetchJSON('/api/clip-status?task='+encodeURIComponent(id));
  if(id===clipTask){clipStatus={id,data};if(tab==='clips')draw()}
 }catch(error){if(id===clipTask)notify(error.message,true)}
}
function clipsWatch(){
 clearTimeout(clipTimer);
 if(tab!=='clips')return;
 if(clipFocus&&document.activeElement===document.body){
  const el=document.getElementById(clipFocus.id);
  if(el){el.focus({preventScroll:true});try{el.setSelectionRange(clipFocus.start,clipFocus.end)}catch{}}
 }
 const t=clipTask&&clipFind(clipTask),job=t&&clipJob(t.id);
 const sig=t?[t.id,job?.state,job?.at,t.creative?.hash,t.video?.hash,t.stage].join(':'):'';
 if(t&&sig!==clipSig){clipSig=sig;clipLoadStatus()}
 if(job?.state==='running')clipTimer=setTimeout(()=>refresh().catch(()=>{}),3000);
}
function clipPayload(){
 return {scene:clipDraft.scene,presenter:clipDraft.presenter,parts:clipDraft.parts,captions:clipDraft.captions};
}
async function clipsClick(action,key){
 if(!action.startsWith('clip'))return false;
 if(action==='clipPick'){clipTask=key;clipDraft=null;clipSig='';draw();return true}
 if(action==='clipFromProduct'){
  const result=await act('clipFromProduct',{rowId:$('#clipRow')?.value||''});
  clipTask=result.taskId;clipSig='';draw();notify('เพิ่มสินค้าเข้าหน้าทดลองแล้ว กดเขียนบทต่อได้เลย');return true;
 }
 const t=clipFind(clipTask);if(!t)return true;
 if(action==='clipCreative'){
  const v=$('#clipLength')?.value||'auto';
  await act('clipCreative',{taskId:t.id,length:v==='auto'?'auto':Number(v)});
  notify('กำลังเขียนบทและแคปชัน ใช้โควตา Codex 1–2 ครั้ง');return true;
 }
 if(action==='clipEdit'){
  if(!clipDraft)return true;
  await act('clipEdit',{taskId:t.id,creative:clipPayload()});
  clipDraft=null;notify('บันทึกบทแล้ว ผ่านการตรวจกับข้อมูลสินค้า');return true;
 }
 if(action==='clipRender'){
  await act('clipRender',{taskId:t.id});
  notify('กำลังสร้างคลิปกับ Meta AI อาจใช้เวลาหลายนาที');return true;
 }
 if(action==='clipAbandon'){
  popup('ยืนยันสร้างใหม่','<p>โปรแกรมไม่รู้ว่าคำขอเดิมถึง Meta AI หรือยัง เปิดแชท Meta AI ของบัญชีนี้ดูก่อน</p><p>ถ้ายืนยัน คำขอเดิมจะถูกเก็บเป็นหลักฐาน และครั้งถัดไปจะส่งคำขอใหม่ <b>ซึ่งใช้โควตาเพิ่ม</b></p>',button('close','ยกเลิก')+button('clipAbandonYes:'+key,'ยืนยันสร้างใหม่','danger'));
  return true;
 }
 if(action==='clipAbandonYes'){await act('clipAbandon',{taskId:t.id,requestId:key});modal.close();clipSig='';notify('ยกเลิกคำขอเดิมแล้ว กดสร้างคลิปเพื่อส่งใหม่');return true}
 if(action==='clipQueue'){
  const r=state.rows.find(x=>x.id===t.row);
  popup('ส่งคลิปเข้าคิวโพสต์','<p>คลิปนี้จะเข้าคิวโพสต์ของชุด <b>'+esc(r?name(r):t.name)+'</b> ภายใน 2 ชั่วโมงไปที่</p><ul>'+(r?usedDests(r):[]).map(k=>'<li>'+esc(destName[k])+' · '+esc(destTarget(r,k)||'')+'</li>').join('')+'</ul><small>“เก็บไว้รอโพสต์” ยังไม่ส่งอะไรออกไป สั่งโพสต์ภายหลังได้ที่หน้าคิวโพสต์ · หลังส่งเข้าคิวแล้วแก้บทในหน้านี้ไม่ได้</small>',button('close','ยกเลิก')+button('clipQueuePost','โพสต์ภายใน 2 ชั่วโมง')+button('clipQueueYes','เก็บไว้รอโพสต์','hot'));
  return true;
 }
 if(action==='clipQueueYes'||action==='clipQueuePost'){const post=action==='clipQueuePost';await act('clipQueue',{taskId:t.id,intent:post?'publish':'hold'});modal.close();notify(post?'ส่งเข้าคิวโพสต์แล้ว ดูผลได้ที่ Dashboard':'เก็บไว้ในคิวแล้ว สั่งโพสต์ได้ที่หน้าคิวโพสต์');return true}
 return false;
}
document.addEventListener('input',event=>{
 const el=event.target;if(!el.dataset?.clip||!clipDraft)return;
 const kind=el.dataset.clip;
 if(kind==='part')clipDraft.parts[Number(el.dataset.index)]=el.value;
 else if(kind==='caption')clipDraft.captions[el.dataset.key]=el.value;
 else clipDraft[kind]=el.value;
 clipFocus={id:el.id,start:el.selectionStart,end:el.selectionEnd};
 const counter=el.nextElementSibling;
 if(counter?.classList.contains('clip-count'))counter.outerHTML=kind==='part'?clipCount(el.value,clipBand(Number(el.dataset.index),clipDraft.parts.length)):kind==='caption'?clipLimit(el.value,CLIP_LIMITS[el.dataset.key]):'';
});
document.addEventListener('focusin',event=>{const el=event.target;if(el.dataset?.clip)clipFocus={id:el.id,start:el.selectionStart,end:el.selectionEnd}});
document.addEventListener('focusout',event=>{const el=event.target;if(el.dataset?.clip)setTimeout(()=>{if(el.isConnected)clipFocus=null})});
featureTabs.push({key:'clips',order:4,icon:'Clapperboard',label:'ทดลองสร้างคลิป',view:clipsView,click:clipsClick,watch:clipsWatch});
