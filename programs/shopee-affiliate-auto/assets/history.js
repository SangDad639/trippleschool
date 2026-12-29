// หน้าประวัติโพสต์. Read a page at a time from the server, also work that left the live state long ago.
const historyData=remote();
const historyFilter={q:'',dest:'',state:''};
let historyTimer=0,historyStamp='';
const historyStates=[['','ทุกผลลัพธ์'],['posted','โพสต์แล้ว'],['check','รอตรวจสอบ'],['failed','ไม่สำเร็จ'],['missed','ข้ามเพราะเลยเวลา'],['draft','แบบร่าง'],['stopped','หยุดกลางทาง']];
const historyUrl=cursor=>'/api/history?'+new URLSearchParams({...historyFilter,...(cursor?{cursor}:{})});
const historyLoad=()=>historyData.load(historyUrl());
function postTarget(key,target){
 const a=acct(target?.account);if(!a)return '';
 return key==='fb'?a.pages?.find(p=>p.id===target.page)?.name||a.name:key==='yt'?(a.channels||[]).find(c=>c.id===target.channel)?.name||a.name:a.name;
}
function historyPhoneProof(id,leg){
 const receipt=leg.receipt||leg.draftReceipt;
 if(!receipt)return '';
 const status=queueAiProof('ph',leg)||(receipt.aiLabel===false?'งานนี้ไม่ได้ขอเปิดป้าย AI':'ไม่มีบันทึกยืนยันป้าย AI');
 const hasImage=Array.isArray(receipt.evidence)&&receipt.evidence.some(f=>/^phone-\d{2,}-before-send\.png$/.test(f));
 return '<small class="blockline">'+esc(status)+'</small>'+(hasImage?button('historyProof:'+id,icon('Eye')+' ดูภาพก่อนส่ง','bare'):'');
}
function historyRow(t){
 const legs=displayLegs(t).map(([key,leg])=>{
  const url=safePost(key,leg.url),where=postTarget(key,t.targets?.[key]);
  return '<li><span class="line">'+destIcon(key)+'<span class="grow"><b class="'+legTone(leg)+'">'+esc(t.stopped&&leg.state==='wait'?'ยังไม่ได้ส่ง':legText(leg))+'</b><small class="blockline">'+esc(destName[key]+(where?' · '+where:'')+(leg.postedAt?' · '+dayTime(leg.postedAt):''))+'</small></span></span>'+
   (key==='ph'?historyPhoneProof(t.id,leg):'')+(url?external(url,'เปิดโพสต์'):'')+(leg.note?'<small class="history-note">'+esc(leg.note)+'</small>':'')+'</li>';
 }).join('');
 return '<article class="block history-card"><div class="pair"><div class="line history-product">'+(safeProductImage(t.product?.image)?'<img src="'+esc(safeProductImage(t.product.image))+'" alt="" width="48" height="48" loading="lazy" referrerpolicy="no-referrer">':'<span class="symbol">'+icon('Video')+'</span>')+
  '<div><b>'+esc(t.product?.name||t.name||'คลิป')+'</b><small class="blockline">'+esc([dayTime(t.at),rowName(t),t.test?'ทดสอบ':'',t.seconds?Math.round(t.seconds)+' วินาที':''].filter(Boolean).join(' · '))+'</small></div></div>'+button('historyOpen:'+t.id,'ดูรายละเอียด')+'</div>'+
  (t.stopped?'<p class="attention is-orange">'+icon('TriangleAlert')+'<span>'+esc('หยุดที่ขั้น'+(stageNames[t.stopped.stage]||'')+' · '+t.stopped.why)+'</span></p>':'')+(legs?'<ul class="history-legs">'+legs+'</ul>':'')+'</article>';
}
function historyView(){
 const d=historyData.data,filtered=Object.values(historyFilter).some(Boolean);
 const tools='<div class="tools history-tools"><label class="search">'+icon('Search')+'<input id="historyQ" type="search" aria-label="ค้นหาชื่อสินค้า ร้าน หรือชุด" placeholder="ค้นหาชื่อสินค้า ร้าน หรือชุด" value="'+esc(historyFilter.q)+'"></label>'+
  '<select id="historyDest" aria-label="ช่องทาง">'+opt('','ทุกช่องทาง',historyFilter.dest)+destinations.map(k=>opt(k,destName[k],historyFilter.dest)).join('')+'</select>'+
  '<select id="historyState" aria-label="ผลลัพธ์">'+historyStates.map(([v,l])=>opt(v,l,historyFilter.state)).join('')+'</select></div>';
 const body=!d?(historyData.error?problem(historyData.error,'historyAgain'):skeleton(4)):
  (historyData.error?problem(historyData.error,'historyAgain'):'')+(d.items.map(historyRow).join('')||(filtered?'<div class="block empty"><p>ไม่พบงานตามตัวกรองนี้</p>'+button('historyClear','ล้างตัวกรอง')+'</div>':empty('ยังไม่มีประวัติ','เมื่อโพสต์ครั้งแรก ผลของทุกช่องทางจะอยู่ที่นี่พร้อมลิงก์เปิดดู',button('tab:setup','เริ่มต้นใช้งาน','hot'))))+
  (d.cursor?'<div class="center">'+button('historyMore',historyData.loading?'กำลังโหลด…':'ดูเพิ่ม','',historyData.loading)+'</div>':'');
 return title('ประวัติโพสต์','ผลแยกทุกช่องทาง พร้อมลิงก์เปิดโพสต์จริง')+tools+body;
}
featureTabs.push({key:'history',order:8,icon:'History',label:'ประวัติโพสต์',view:historyView,
 watch(){
  if(tab!=='history'){historyStamp='';return}
  // Read again when a job finished or a destination changed, not on every look at the state. A long list the person
  // is reading stays as it is.
  const stamp=JSON.stringify(state.tasks.filter(terminal).map(t=>[t.id,t.stage,Object.values(t.legs||{}).map(l=>l.state)]));
  if(stamp===historyStamp||historyData.loading)return;
  const first=!historyStamp;historyStamp=stamp;
  if(first||!historyData.data||historyData.data.items.length<=40)historyLoad();
 },
 async click(action,key){
  if(action==='historyAgain'){await historyLoad();return true}
  if(action==='historyClear'){Object.assign(historyFilter,{q:'',dest:'',state:''});await historyLoad();return true}
  if(action==='historyMore'){await historyData.load(historyUrl(historyData.data.cursor),(old,got)=>({items:[...old.items,...got.items],cursor:got.cursor}));return true}
  if(action==='historyOpen'){await showTask(key);return true}
  if(action==='historyProof'){
   const res=await fetch('/api/history-phone-proof?id='+encodeURIComponent(key),{cache:'no-store'});
   if(!res.ok)throw Error('ไม่มีภาพก่อนส่งของงานนี้');
   const url=URL.createObjectURL(await res.blob());
   popup('หน้าจอ Shopee ก่อนส่ง','<div class="phone-screen"><div class="phone-frame"><img src="'+url+'" alt="ภาพก่อนกดส่งใน Shopee"></div></div>');
   modal.addEventListener('close',()=>URL.revokeObjectURL(url),{once:true});
   return true;
  }
  return false;
 }});
document.addEventListener('input',event=>{if(event.target.id!=='historyQ')return;historyFilter.q=event.target.value.trim();clearTimeout(historyTimer);historyTimer=setTimeout(historyLoad,300)});
document.addEventListener('change',event=>{const el=event.target;if(el.id==='historyDest')historyFilter.dest=el.value;else if(el.id==='historyState')historyFilter.state=el.value;else return;historyLoad()});
