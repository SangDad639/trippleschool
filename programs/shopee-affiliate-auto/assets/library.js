// หน้าคลังวิดีโอ: every clip on this computer, where it went, and the room it takes.
const libraryData=remote();
let libraryQ='',libraryTimer=0,libraryOpen=false;
const libraryUrl=before=>'/api/library?'+new URLSearchParams({q:libraryQ,...(before?{before}:{})});
const libraryLoad=()=>libraryData.load(libraryUrl());
const librarySrc=c=>(c.kind==='upload'?'/api/clip?id=':'/api/clip-file?kind=clip&task=')+encodeURIComponent(c.id);
function libraryCard(c){
 const legs=Object.entries(c.legs).map(([key,s])=>'<span class="'+legTone({state:s})+'" title="'+esc(destName[key]+' · '+legText({state:s}))+'">'+destIcon(key)+'<span class="sr-only">'+esc(destName[key]+' '+legText({state:s}))+'</span></span>').join('');
 return '<article class="block clip-card"><video src="'+librarySrc(c)+'#t=0.5" controls preload="metadata" playsinline aria-label="'+esc(c.name)+'"></video><div class="clip-card-text"><b>'+esc(c.name)+'</b><small>'+esc([Math.round(c.seconds)+' วินาที',fileSize(c.size),dayTime(c.at*1000)].join(' · '))+'</small><span class="line clip-legs">'+(legs||'<small>'+(c.kind==='upload'?'อัปโหลดเอง ยังไม่ส่งไปไหน':'ยังไม่ส่งไปไหน')+'</small>')+'</span></div>'+
  '<div class="line wrap">'+button('libraryQueue:'+c.id,icon('Send')+' ส่งเข้าคิว')+(c.kind==='job'?button('historyOpen:'+c.id,'รายละเอียด','bare'):'')+
  '<a class="button bare" href="'+(c.kind==='upload'?'/api/clip?id='+encodeURIComponent(c.id):'/api/clip-file?kind=clip&download=1&task='+encodeURIComponent(c.id))+'" download="'+esc(c.name.slice(0,60))+'.mp4">'+icon('Download')+' บันทึกไฟล์</a>'+
  button('libraryAsk:'+c.id,icon('Trash2')+' ลบ','bare red',!!c.keep)+'</div>'+(c.keep?'<small>'+esc(c.keep)+' จึงยังลบไม่ได้</small>':'')+'</article>';
}
function libraryView(){
 const d=libraryData.data,top=title('คลังวิดีโอ','คลิปทั้งหมดที่เก็บในเครื่องนี้ ใช้ซ้ำกับช่องทางอื่นได้โดยไม่ต้องสร้างใหม่');
 if(!d)return top+(libraryData.error?problem(libraryData.error,'libraryAgain'):skeleton(4));
 const keep=state.settings?.keepClips||0,u=d.usage;
 return top+(u.low?'<div class="attention is-orange">'+icon('TriangleAlert')+'<div class="grow"><b>พื้นที่ในเครื่องเหลือ '+fileSize(u.free)+'</b><small class="blockline">ต่ำกว่า 1 GB โปรแกรมจะหยุดสร้างคลิปใหม่จนกว่าจะมีที่ว่าง</small></div></div>':'')+
  '<div class="block pair library-usage"><div class="line">'+icon('HardDrive')+'<div><b>'+u.clips+' คลิป · '+fileSize(u.bytes)+'</b><small class="blockline">พื้นที่ว่าง '+fileSize(u.free)+' · '+(keep?'ลบคลิปของงานที่จบแล้วเมื่อครบ '+keep+' วัน':'เก็บคลิปไว้ตลอด')+'</small></div></div>'+button('tab:settings','ตั้งการลบอัตโนมัติ')+'</div>'+
  '<div class="tools"><label class="search">'+icon('Search')+'<input id="libraryQ" type="search" aria-label="ค้นหาชื่อคลิปหรือสินค้า" placeholder="ค้นหาชื่อคลิปหรือสินค้า" value="'+esc(libraryQ)+'"></label></div>'+
  (libraryData.error?problem(libraryData.error,'libraryAgain'):'')+
  (d.items.length?'<div class="clip-grid">'+d.items.map(libraryCard).join('')+'</div>':libraryQ?'<div class="block empty"><p>ไม่พบคลิปชื่อนี้</p></div>':empty('ยังไม่มีคลิป','คลิปที่ AI สร้างและไฟล์ที่คุณอัปโหลดจะอยู่ที่นี่',button('tab:clips','ทดลองสร้างคลิป','hot')))+
  (d.before?'<div class="center">'+button('libraryMore',libraryData.loading?'กำลังโหลด…':'ดูเพิ่ม','',libraryData.loading)+'</div>':'');
}
featureTabs.push({key:'library',order:4.5,icon:'Film',label:'คลังวิดีโอ',view:libraryView,
 watch(){if(tab!=='library'){libraryOpen=false;return}if(!libraryOpen){libraryOpen=true;libraryLoad()}},
 async click(action,key){
  if(action==='libraryAgain'){await libraryLoad();return true}
  if(action==='libraryMore'){await libraryData.load(libraryUrl(libraryData.data.before),(old,got)=>({...got,items:[...old.items,...got.items]}));return true}
  if(action==='libraryQueue'){queueForm.clip=key;tab='queue';location.hash='queue';draw();notify('เลือกคลิปนี้แล้ว เลือกสินค้าและช่องทางต่อได้เลย');return true}
  if(action==='libraryAsk'){
   const c=libraryData.data.items.find(c=>c.id===key);
   popup('ลบคลิปนี้','<p><b>'+esc(c.name)+'</b> จะถูกลบออกจากเครื่องนี้ ได้พื้นที่คืน '+fileSize(c.size)+'</p><small>โพสต์ที่ขึ้นไปแล้วไม่หาย ประวัติ แคปชัน และลิงก์ยังอยู่ครบ ไฟล์คลิปกู้คืนไม่ได้</small>',button('close','ยกเลิก')+button('libraryDelete:'+key,'ลบคลิป','danger'));return true;
  }
  if(action==='libraryDelete'){const r=await act('libraryDelete',{id:key});modal.close();notify('ลบคลิปแล้ว ได้พื้นที่คืน '+fileSize(r.freed));await libraryLoad();return true}
  return false;
 }});
document.addEventListener('input',event=>{if(event.target.id!=='libraryQ')return;libraryQ=event.target.value.trim();clearTimeout(libraryTimer);libraryTimer=setTimeout(libraryLoad,300)});
