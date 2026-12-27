// ⟳ อัปเดต: clip styles from the server first, then the program itself (updater.py). The program closes and
// opens again by itself. Ported from Thaimart Affiliate Auto 0.1.5 app.js. Uses app.js's helpers.
const UPDATE_EVERY_MS=30*60*1000,UPDATE_GIVE_UP_MS=10*60*1000;
let updateTimer=0;
/** -> [what happened, whether it is a problem] */
async function syncStyles(){
 if(!cap('syncCatalog').on)return ['ใช้แนวคลิปที่มากับโปรแกรม',false];
 try{
  const result=await request({action:'syncCatalog'});
  await loadCatalog();await refresh(!modal.open);
  const center=result?.center||{};
  if(center.ok)return ['อัปเดตแนวคลิปแล้ว',false];
  if(center.busy)return ['กำลังอัปเดตแนวคลิปอยู่',false];
  return ['ใช้แนวคลิปเดิมต่อ ('+(center.message||'อัปเดตไม่สำเร็จ')+')',true];
 }catch(error){return ['ใช้แนวคลิปเดิมต่อ ('+error.message+')',true]}
}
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
function startUpdateWatch(){watchUpdate();clearInterval(updateTimer);updateTimer=setInterval(watchUpdate,UPDATE_EVERY_MS)}
async function updateAll(el){
 el.disabled=true;el.textContent='กำลังอัปเดต…';
 let info;
 try{
  const [styles,failed]=await syncStyles();
  try{info=await updateRequest('check')}
  catch(error){return notify(styles+' · ตรวจรุ่นโปรแกรมไม่สำเร็จ: '+error.message,true)}
  if(!info.enabled)return notify(styles+' · ชุดนี้เป็นโค้ดสำหรับพัฒนา ไม่อัปเดตตัวเอง',failed);
  if(!info.latest)return notify(styles+' · โปรแกรมเป็นรุ่นล่าสุดแล้ว (v'+info.current+')',failed);
  popup('มีโปรแกรมรุ่นใหม่ v'+esc(info.latest),'<div class="stack"><p>'+esc(styles)+'</p>'+
   '<p>ตอนนี้ใช้ v'+esc(info.current)+' กด “อัปเดตเลย” แล้วโปรแกรมจะดาวน์โหลดรุ่นใหม่ ปิดตัวเอง แล้วเปิดใหม่เอง หน้านี้จะโหลดใหม่เมื่อเสร็จ</p>'+
   '<p class="muted">บัญชี มือถือ คิวงาน และตารางโพสต์อยู่ครบเหมือนเดิม</p>'+
   (info.notes?'<p class="muted update-notes">'+esc(info.notes)+'</p>':'')+
   (info.busy?'<p class="modal-notice is-error" id="updateBusy" role="alert">รอขั้นตอนที่กำลังทำอยู่ให้จบก่อน ปุ่มอัปเดตจะกดได้เองเมื่อเสร็จ</p>':'')+'</div>',
   button('close','ไว้ทีหลัง')+button('installUpdate','อัปเดตเลย','hot',info.busy));
  if(info.busy)waitUntilIdle();
 }finally{el.disabled=false;markUpdate(info)}
}
/** The popup opened while a step ran: enable the button once that step ends. */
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
async function installUpdate(el){
 el.disabled=true;el.textContent='กำลังดาวน์โหลด…';
 try{showUpdating((await updateRequest('apply',UPDATE_GIVE_UP_MS)).version)}
 catch(error){notify(error.message,true);el.disabled=false;el.textContent='อัปเดตเลย'}
}
function showUpdating(version){
 window.shopeeUpdating=true;clearInterval(poll);clearInterval(updateTimer);
 popup('กำลังอัปเดตเป็น v'+esc(version),'<div class="stack"><p>โปรแกรมกำลังปิดแล้วเปิดใหม่ หน้านี้จะโหลดใหม่เองเมื่อเสร็จ</p><p class="muted">ไม่ต้องปิดหน้านี้ ถ้ามีหน้าต่างดำเปิดขึ้นมาใหม่ ปล่อยไว้ได้เลย นั่นคือโปรแกรมรุ่นใหม่</p></div>');
 // Every start makes a new page token: a different one, seen twice, is the reopened program.
 const before=token,started=Date.now();let ups=0;
 const tick=setInterval(async()=>{
  let now='';
  try{const res=await fetch('/api/account',{cache:'no-store'});if(res.ok)now=(await res.json()).token||''}catch{}
  ups=now&&now!==before?ups+1:0;
  if(ups>=2){clearInterval(tick);location.replace('/?v='+encodeURIComponent(version))}
  if(Date.now()-started>UPDATE_GIVE_UP_MS){clearInterval(tick);notify('โปรแกรมยังไม่เปิดขึ้นมาใหม่ ลองเปิดจากไอคอน เปิด Shopee Affiliate Auto อีกครั้ง',true)}
 },2000);
}
