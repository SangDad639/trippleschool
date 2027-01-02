// ผลของแต่ละช่องทาง: words, colours, the window of one clip, and every answer a person can give about a post.
// A destination in "check" may already be public: nothing is sent again until a person says there is no post.
const stage=t=>t.stage==='publish'&&t.intent==='hold'?'เก็บไว้รอโพสต์':t.stage==='publish'&&t.intent==='draft'?'รอบันทึกแบบร่าง':({search:'ค้นหาสินค้า',creative:'เขียนบทและแคปชัน',render:'สร้างคลิป',publish:'รอโพสต์',done:'โพสต์ครบแล้ว',partial:'โพสต์ได้บางช่องทาง',missed:'ข้าม · เลยเวลาเกิน 2 ชม.',review:t.stopped?'หยุดไว้ · รอคุณตัดสินใจ':t.publish?'หยุดไว้':'ทดสอบพร้อมตรวจ',check:'รอตรวจสอบโพสต์',cancelled:'หยุดงานแล้ว',drafted:'บันทึกแบบร่างแล้ว · ยังไม่โพสต์'})[t.stage];
// Public, but the product link is not where it should be: the post is not simply "done".
const linkProblem=leg=>leg.state==='done'?({failed:'โพสต์แล้ว · แปะลิงก์ไม่สำเร็จ',unconfirmed:'โพสต์แล้ว · ยังไม่เห็นลิงก์สินค้า',skipped:'โพสต์แล้ว · ไม่ได้แปะลิงก์'}[leg.link?.state]||''):'';
// Cancelled tasks keep the last worker state for diagnostics. Do not present an old wait or retry as a live one.
const displayLeg=(t,leg)=>t.stage==='cancelled'&&!leg.receipt&&!leg.draftReceipt&&!leg.submitted&&!leg.running&&['wait','retry','hold'].includes(leg.state)
 ?{...leg,state:'cancelled',phoneWait:''}:leg;
const legText=leg=>leg.state==='cancelled'?'หยุดงานแล้ว':linkProblem(leg)||legWord(leg);
const legWord=leg=>leg.phoneWait&&!['done','draft','failed','missed','check'].includes(leg.state)?'รอมือถือ':leg.holdKind==='late'&&leg.state==='hold'?'เลยเวลา · เก็บคลิปไว้ให้':leg.state==='failed'&&leg.receipt?'โพสต์แล้ว · แปะลิงก์ไม่สำเร็จ':({wait:'รอเวลาโพสต์',publish:'กำลังส่ง',comment:'โพสต์แล้ว · กำลังแปะลิงก์',done:'สำเร็จ',retry:'กำลังลองใหม่',hold:'รอคุณแก้ไข',failed:'ไม่สำเร็จ',check:'รอตรวจสอบ · อาจโพสต์แล้ว',missed:'ข้าม · เลยเวลา',draft:'แบบร่าง · ยังไม่โพสต์'})[leg.state];
function results(r){
 const list=jobs(r).slice().reverse();
 popup('ผลลัพธ์ · '+esc(name(r)),'<div class="stack"><small>วันที่และเวลาโพสต์ตามเวลาไทย</small>'+(list.map(t=>button('task:'+t.id,(t.image?'<img src="'+t.image+'" width="58" height="58" alt="">':'')+'<span class="grow"><b>'+esc(t.product?.name||'รอค้นหาสินค้า')+'</b><small>'+taskWhen(t)+' · '+stage(t)+(t.auto?' · เกลี่ยเวลาอัตโนมัติ':'')+'</small></span>'+legDots(t)+icon('ChevronRight'),'choice')).join('')||'<p>ยังไม่มีผลงาน</p>')+'</div>');
}
const legTone=leg=>linkProblem(leg)?'orange':({done:'green',check:'orange',hold:'red',failed:'red',retry:'purple',publish:'blue',comment:'blue'})[leg.state]||'dim';
const displayLegs=t=>Object.entries(t.legs||{}).map(([k,l])=>[k,displayLeg(t,l)]);
const legDots=t=>'<span class="leg-dots">'+displayLegs(t).map(([key,leg])=>'<i class="'+legTone(leg)+'" title="'+destName[key]+' · '+legText(leg)+'">'+destIcon(key)+'</i>').join('')+'</span>';
const POST_HOSTS={fb:['www.facebook.com','facebook.com','m.facebook.com'],yt:['www.youtube.com','youtube.com','youtu.be','studio.youtube.com'],ph:['shopee.co.th','www.shopee.co.th','sv.shopee.co.th']};
function safePost(key,raw){
 if(typeof raw!=='string'||!raw.trim())return '';
 try{const u=new URL(raw);return u.protocol==='https:'&&!u.username&&!u.password&&POST_HOSTS[key]?.includes(u.host)?u.href:''}catch{return ''}
}
const external=(url,label)=>'<a class="task-external-link" href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+label+' '+icon('ExternalLink')+'</a>';
function targetLinks(t){
 const dest=t.config?.dest||{},pageId=String(dest.fb?.page||''),links=[];
 if(t.legs?.fb&&/^\d+$/.test(pageId))links.push(external('https://www.facebook.com/profile.php?id='+pageId,'เปิดหน้าเพจ'));
 const channel=String(dest.yt?.channel||acct(dest.yt?.account)?.channel?.id||'');
 if(t.legs?.yt&&/^UC[\w-]{22}$/.test(channel))links.push(external('https://www.youtube.com/channel/'+channel,'เปิดช่อง YouTube'));
 return links.join('');
}
function clipPlayer(t){
 if(!/^[a-f0-9]{32}$/.test(t.id)||!(t.kind==='manual'||t.video))return '';
 const poster=t.kind!=='manual'&&t.image?' poster="'+esc(t.image)+'"':'';
 return '<video src="'+(t.kind==='manual'?'/api/clip?id=':'/api/clip-file?kind=clip&task=')+t.id+'"'+poster+' controls preload="metadata" playsinline aria-label="คลิป"></video>';
}
function taskView(t){
 const r=state.rows.find(r=>r.id===t.row),legs=displayLegs(t),sends=['draft','publish'].includes(t.intent);
 const media=(t.video?.status!=='deleted'&&clipPlayer(t))||(t.image?'<img src="'+esc(t.image)+'" alt="'+esc(t.product?.name)+'"><span class="phone-play">'+icon('Play')+'</span>':'<div class="phone-empty">'+icon('Video')+'<small>'+(t.video?.status==='deleted'?'ลบไฟล์คลิปแล้ว':stage(t))+'</small></div>');
 const notice=stoppedNotice(t)+(t.error&&!t.stopped?'<p class="modal-notice is-error" role="alert">'+esc(t.error)+'</p>':'')+(stepMinutes(t)>=LONG_STEP_MINUTES?'<p class="modal-notice" role="status">ขั้นนี้ทำมาแล้ว '+stepMinutes(t)+' นาที นานผิดปกติ ดูหน้าต่าง Chrome หรือมือถือที่กำลังทำงาน ถ้านิ่งอยู่ ให้ปิดแล้วเปิดโปรแกรมใหม่ โปรแกรมจะตรวจผลเดิมก่อน ไม่ส่งซ้ำ</p>':'');
 popup(stage(t),notice+'<div class="task-layout"><div class="phone-frame">'+media+'</div><div class="stack"><div><b>'+esc(t.product?.name||'รอค้นหาสินค้า')+'</b><small class="blockline">'+esc(r?name(r):t.kind==='manual'?'คิวโพสต์':t.name)+' · '+intentLabel(t)+'</small><small class="blockline task-timing">'+(t.test?'ทดสอบเมื่อ ':'กำหนดโพสต์ ')+taskWhen(t)+' · เวลาไทย</small></div>'+
 (t.intentNote?'<p class="phone-fix">'+icon('TriangleAlert')+'<span>'+esc(t.intentNote)+'</span></p>':'')+
 (t.affiliate?'<div class="format-example-link">'+(/^https:\/\/s\.shopee\.co\.th\/[\w-]+$/.test(t.affiliate)?'<a href="'+esc(t.affiliate)+'" target="_blank" rel="noopener noreferrer">'+esc(t.affiliate)+'</a>':esc(t.affiliate))+'</div>':'')+
 '<section><h3>แต่ละปลายทาง</h3>'+legs.map(([key,leg])=>'<div class="leg"><div class="pair"><span class="line">'+destIcon(key)+'<b>'+destName[key]+'</b></span><span class="'+legTone(leg)+'">'+dot(legTone(leg))+legText(leg)+'</span></div>'+(leg.phoneWait||leg.note?'<small>'+esc(leg.phoneWait||leg.note)+'</small>':'')+legProof(leg)+(typeof t.creative?.captions?.[key]==='string'&&t.creative.captions[key]?'<p>'+esc(t.creative.captions[key])+'</p>':'')+'<div class="line">'+(safePost(key,leg.url)?external(safePost(key,leg.url),'เปิดโพสต์จริง'):leg.receipt?'<small>โพสต์แล้ว · บริการไม่ได้ให้ลิงก์กลับมา</small>':'')+'</div>'+legActions(t,key,leg)+'</div>').join('')+'</section>'+(!sends&&!taskEnded(t)&&t.intent!=='preview'?'<small>เก็บไว้ ยังไม่ส่งไปไหน · เลือกวิธีส่งที่หน้าคิวโพสต์</small>'+button('tab:queue',icon('Send')+' ไปหน้าคิวโพสต์'):'')+'</div></div>','',true);
 modal.classList.add('task-dialog');
 const foot=document.createElement('footer');foot.className='task-actions';
 foot.innerHTML=button(r&&tab!=='history'?'results:'+r.id:'close',icon('ArrowLeft')+' ย้อนกลับ','bare task-back')+targetLinks(t)+(!taskEnded(t)?button(t.kind==='manual'?'qCancel:'+t.id:'cancelTask:'+t.id,'หยุดงานนี้','danger'):'');
 $('#modal').append(foot);
}
function activity(r){
 popup('กำลังทำอะไรอยู่',activityContent(r),r.hold==='template'?button('templates:'+r.id,'เลือกแนวคลิป','hot'):status(r)[1]==='red'?button('reconnectHold','แก้ไข')+button('resume','ตรวจสอบและทำต่อ','hot',stockBlocked(r)):button('results:'+r.id,'ดูผลลัพธ์'));
 activityRow=r.id;
}
function nextCheck(t,r){
 if(t.stage==='search'&&(r.reserveStatus?.ready||(!t.test&&t.slot&&r.reserveStatus?.fallback)))return t.retryAt||0;
 const sp=t.stage==='search'?acct(t.config?.sp||r.sp)?.spStatus:null;
 return Math.max(t.retryAt||0,sp?.remaining>0?Date.parse(sp.until)/1000:0);
}
// Later slots can also expire during a shared pause, before their own search has even started.
function searchDeadlineWarning(r){
 const risks=[];
 let ready=r.reserveStatus?.ready||0;
 let fallback=r.reserveStatus?.fallback||0;
 for(const t of jobs(r).slice().sort((a,b)=>a.at.localeCompare(b.at))){
  if(t.stage!=='search'||t.running||t.paused||t.intent!=='publish'||(!r.active&&!t.go))continue;
  if(ready>0){ready--;continue}
  if(!t.test&&t.slot&&fallback>0){fallback--;continue}
  const retry=nextCheck(t,{...r,reserveStatus:null});
  const deadlines=Object.values(t.legs||{}).map(l=>l.deadline).filter(d=>d>0&&d<retry);
  if(deadlines.length)risks.push('รอบ '+dayTime(t.at)+' · หมดเวลา '+dayTime(Math.min(...deadlines)*1000)+' · ค้นได้เร็วสุด '+dayTime(retry*1000));
 }
 return risks.length?'<div class="modal-notice is-error" role="note"><b>ถ้ายังต้องรอถึงรอบค้นหาถัดไป โปรแกรมจะข้ามงานเหล่านี้</b>'+
  risks.map(s=>'<small class="blockline">'+esc(s)+'</small>').join('')+'</div>':'';
}
function activityContent(r){
 const pending=jobs(r).find(t=>t.running&&t.stage!=='cancelled')||jobs(r).find(t=>!taskEnded(t));
 const waits=pending?Object.entries(pending.legs||{}).filter(([,l])=>l.phoneWait||l.holdKind==='noPhone').map(([k,l])=>'<small class="blockline orange">'+esc(destName[k]+' · '+(l.phoneWait||l.note))+'</small>').join(''):'';
 const retry=pending?nextCheck(pending,r):0;
 const fallback=pending?.stage==='search'&&pending.slot&&!pending.test&&r.reserveStatus?.fallback;
 const timing=retry>Date.now()/1000?(fallback?' · ตรวจสินค้าเก่าอีกครั้ง ':pending.stage==='search'?' · ค้นหาได้เร็วสุด ':' · ตรวจอีกครั้ง ')+dayTime(retry*1000):'';
 return reserveInfo(r)+'<div class="pair"><b>'+esc(name(r))+'</b><span class="'+status(r)[1]+'">'+esc(status(r)[0])+'</span></div>'+(pending?'<p class="activity-task">ขั้นปัจจุบัน · '+esc(stage(pending))+' · '+intentLabel(pending)+timing+'</p>'+waits:'')+searchDeadlineWarning(r)+'<ol>'+r.events.map(e=>'<li><time>'+at(e.at)+'</time><span>'+esc(e.text)+'</span></li>').join('')+'</ol>'+(r.hold==='template'?'<p>เลือกแนวคลิปใหม่ แล้วกด Play อีกครั้ง</p>':spBlocked(acct(r.sp))?'<p>'+esc(spWaitLabel(acct(r.sp)))+(stockReady(r)?' · คลังยังใช้ได้':'')+'</p>':r.hold?'<p>แก้ไขในหน้าบริการ แล้วกดตรวจสอบและทำต่อ</p>':'');
}
function legProof(leg){
 const parts=[leg.draftReceipt&&'บันทึกแบบร่างแล้ว',...(leg.evidence||[]).map(f=>'หลักฐาน '+f)].filter(Boolean);
 return parts.length?'<small class="queue-proof">'+esc(parts.join(' · '))+'</small>':'';
}
/** What a person can do about one destination. Used by the clip window and the post queue. */
function legActions(t,key,leg){
 if(t.slim||t.stage==='cancelled'||!['draft','publish'].includes(t.intent)||!['failed','hold','check'].includes(leg.state))return '';
 const off=!cap(t.intent==='draft'&&key==='ph'?'phoneDraft':publishCap[key]).on,unsure=leg.submitted&&!leg.receipt,where=destName[key];
 const again=leg.state==='check'?(key==='ph'?'':button('retryLeg:'+t.id+':'+key,icon('RefreshCw')+' ตรวจอีกครั้ง','',off)):
  button('retryLeg:'+t.id+':'+key,icon('RefreshCw')+(leg.holdKind==='late'?' โพสต์ตอนนี้':unsure?' ตรวจแล้วลองใหม่':' ลองใหม่เฉพาะช่องทางนี้'),'',off);
 const answer=unsure?button('legFound:'+t.id+':'+key,icon('CircleCheck')+' พบโพสต์แล้ว')+button('qNoPost:'+t.id+':'+key,icon('TriangleAlert')+' ไม่มีโพสต์จริง','bare',off):'';
 const hint=leg.state==='check'?'<small>'+(key==='ph'?'เปิดแอป Shopee ในมือถือ ดูที่วิดีโอของฉัน':'เปิดดูที่ '+where)+' แล้วเลือกคำตอบ โปรแกรมไม่ส่งซ้ำจนกว่าคุณยืนยัน'+(leg.retryAt>Date.now()/1000?' · โปรแกรมจะตรวจเองอีกครั้ง '+at(leg.retryAt*1000)+' น.':'')+'</small>':'';
 return '<div class="leg-actions">'+hint+'<span class="line wrap">'+again+answer+'</span></div>';
}
function stoppedNotice(t){
 if(!t.stopped||t.stage!=='review')return '';
 return '<div class="attention is-orange" role="alert">'+icon('TriangleAlert')+'<div class="grow"><b>หยุดที่ขั้น'+esc(stageNames[t.stopped.stage]||'')+'</b><small class="blockline">'+esc(t.stopped.why)+'</small></div>'+(t.slim?'':button('retryTask:'+t.id,'ทำต่อจากขั้นเดิม','hot'))+'</div>';
}
/** Everything that stops this set, each with its own way out. */
function holdFixes(r){
 const holds=state.holds||{},fixes=[];
 if(holds.codex)fixes.push(['Codex เขียนบท',codexButtons()]);
 for(const [key,id] of [['sp',r.sp],['ai',r.ai],...usedDests(r).map(k=>[k,r.dest[k].account])]){
  if(id&&holds[id])fixes.push([services[key]+' · '+(acct(id)?.name||''),key==='ph'?button('tab:phones','เปิดหน้ามือถือ','hot'):button('connect:'+id,'เข้าสู่ระบบ','hot',acct(id)?.spStatus?.remaining>0)]);
 }
 for(const k of usedDests(r))if(holds['target:'+r.dest[k].account+':'+(r.dest[k].page||r.dest[k].channel||'')])fixes.push([destName[k]+' · เพจหรือช่องใช้ไม่ได้',button('dest:'+r.id,'เลือกใหม่','hot')]);
 if(holds['row:'+r.id])fixes.push(['แนวคลิปถูกถอน',button('templates:'+r.id,'เลือกแนวคลิป','hot')]);
 for(const t of jobs(r))if(!taskEnded(t))for(const [k,l] of Object.entries(t.legs||{}))if(l.state==='hold')fixes.push([destName[k]+' · '+(l.note||legText(l)),l.holdKind==='noPhone'?button('dest:'+r.id,'เลือกมือถือ','hot'):button('task:'+t.id,'ดูงานนี้')]);
 return fixes;
}
function holdView(r){
 const fixes=holdFixes(r);
 popup('แก้ไข · '+esc(name(r)),fixes.length?'<ul class="check-list">'+fixes.map(([label,go])=>'<li><b class="grow">'+esc(label)+'</b><span class="line wrap">'+go+'</span></li>').join('')+'</ul><small>แก้แล้ว งานที่รออยู่จะทำต่อเอง</small>':'<p>ไม่พบเรื่องที่ค้างแล้ว กดตรวจสอบและทำต่อได้เลย</p>',button('close','ปิด')+button('resume','ตรวจสอบและทำต่อ',fixes.length?'':'hot',stockBlocked(r)));
}
async function showTask(id){
 const live=state.tasks.find(t=>t.id===id);
 if(live&&!live.slim)return taskView(live);
 popup('กำลังเปิดประวัติ',skeleton(2));
 taskView((await fetchJSON('/api/history-item?id='+encodeURIComponent(id))).task);
}
featureTabs.push({key:'',hidden:true,order:0,icon:'',label:'',view:()=>'',async click(action,key,index){
 if(action==='legFound'){
  popup('พบโพสต์แล้ว','<div class="stack"><p>จะบันทึกว่า '+esc(destName[index])+' โพสต์แล้ว และไม่ส่งซ้ำ</p>'+field('ลิงก์โพสต์ (ไม่ใส่ก็ได้)','postUrl','','url','placeholder="https://" maxlength="500"')+'</div>',footer('legFoundYes:'+key+':'+index,'บันทึกว่าโพสต์แล้ว'));return true;
 }
 if(action==='legFoundYes'){await act('legPosted',{taskId:key,dest:index,url:$('#postUrl').value.trim()});await showTask(key);notify('บันทึกว่าโพสต์แล้ว');return true}
 if(action==='retryTask'){await act('retryTask',{taskId:key});await showTask(key);notify('ทำต่อจากขั้นที่หยุดไว้');return true}
 if(action==='taskSeen'){await act('taskSeen',{taskId:key});notify('เอาออกจากรายการแล้ว ดูย้อนหลังได้ที่หน้าประวัติโพสต์');return true}
 if(action==='reconnectHold'){holdView(current);return true}
 return false;
}});
