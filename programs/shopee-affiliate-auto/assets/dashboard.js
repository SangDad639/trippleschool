// หน้า Dashboard. Job counts are actuals. Reserve coverage is a labelled estimate.
const legState=(t,key)=>t.legs?.[key]?.state;
const isPosted=t=>Object.values(t.legs||{}).some(l=>['done','comment'].includes(l.state));
const realTasks=()=>state.tasks.filter(t=>!(t.test&&!t.publish)&&t.intent!=='preview');
function countLegs(tasks,states){return tasks.reduce((n,t)=>n+Object.values(t.legs||{}).filter(l=>states.includes(l.state)).length,0)}
function weekChart(tasks){
 const days=Array.from({length:7},(_,i)=>{const d=new Date();d.setDate(d.getDate()-6+i);return dayKey(d)});
 const posted=days.map(day=>destinations.map(key=>tasks.filter(t=>['done','comment'].includes(legState(t,key))&&dayKey(t.legs[key].postedAt||t.at)===day).length));
 const most=Math.max(1,...posted.map(p=>p.reduce((a,b)=>a+b,0)));
 return '<div class="week" role="img" aria-label="โพสต์สำเร็จ 7 วัน '+posted.map((p,i)=>days[i].slice(5)+' '+p.reduce((a,b)=>a+b,0)+' โพสต์').join(', ')+'">'+posted.map((p,i)=>{
  const sum=p.reduce((a,b)=>a+b,0);
  return '<div><b>'+(sum||'')+'</b><span class="week-bar" style="height:'+Math.max(sum?6:2,Math.round(sum/most*100))+'%">'+p.map((n,j)=>n?'<i class="dest-'+destinations[j]+'" style="flex:'+n+'"></i>':'').join('')+'</span><small>'+(i===6?'วันนี้':thaiDay(days[i]+'T12:00:00+07:00'))+'</small></div>';
 }).join('')+'</div><div class="week-key">'+destinations.map(k=>'<span><i class="dest-'+k+'"></i>'+destName[k]+'</span>').join('')+'</div>';
}
function healthList(){
 const line=(tone,label,text,action)=>'<li>'+dot(tone)+'<span class="grow"><b>'+esc(label)+'</b><small class="blockline">'+esc(text)+'</small></span>'+(action||'')+'</li>';
 const items=['sp','ai','fb','yt'].map(key=>{
  const all=state.accounts.filter(a=>a.service===key),good=all.filter(a=>a.connected&&!state.holds?.[a.id]);
  if(!all.length)return line(required.includes(key)?'red':'dim',services[key],'ยังไม่มีบัญชี',button('tab:input','เชื่อม','bare'));
  if(key==='sp'&&all.some(a=>a.spStatus)){
   const waiting=all.filter(a=>a.spStatus?.remaining>0),available=good.filter(a=>!spBlocked(a));
   const checked=available.filter(a=>a.fresh&&a.spStatus?.search?.state==='ok'&&a.spStatus?.link?.state==='ok');
   const soonest=waiting.map(a=>a.spStatus.until).sort()[0];
   const challenge=all.find(a=>a.progress==='challenge'&&!a.spStatus?.remaining);
   const detail=challenge?spWaitLabel(challenge):waiting.length?'พักค้นหา '+waiting.length+' จาก '+all.length+' รายการ · ลองได้เร็วสุด '+dayTime(soonest):
    all.some(a=>a.spStatus?.listDenied)?'อ่านรายการสินค้าใหม่ไม่ได้':
    all.some(a=>a.spStatus?.hold==='captcha')?'รอตรวจบัญชี':
    !available.length?'รอเข้าสู่ระบบ':'ตรวจค้นหาและลิงก์ผ่าน '+checked.length+' จาก '+all.length+' รายการ';
   return line(checked.length===all.length?'green':'orange',services[key],detail,button('tab:input','ดู','bare'));
  }
  return line(good.length===all.length?'green':good.length?'orange':'red',services[key],good.length+' จาก '+all.length+' บัญชีใช้ได้',good.length<all.length?button('tab:input','ดู','bare'):'');
 });
 const phones=(state.phones?.devices||[]).filter(d=>d.saved),ready=phones.filter(d=>d.state==='ready').length;
 items.push(phones.length?line(ready===phones.length?'green':'orange','มือถือ',ready+' จาก '+phones.length+' เครื่องพร้อม',button('tab:phones','ดู','bare')):line('dim','มือถือ','ยังไม่มีเครื่องที่บันทึกไว้',button('tab:phones','เชื่อม','bare')));
 items.push(line(state.holds?.codex?'red':'green','Codex เขียนบท',state.holds?.codex?'รอคุณแก้ไข':'ไม่มีปัญหาที่พบ'));
 return '<ul class="health">'+items.join('')+'</ul>';
}
function dashboard(){
 const real=realTasks(),today=dayKey(Date.now()),mine=real.filter(t=>dayKey(t.at)===today&&t.stage!=='cancelled');
 const top=title('ภาพรวม',new Date().toLocaleDateString('th-TH',{weekday:'long',day:'numeric',month:'long',year:'numeric',timeZone:'Asia/Bangkok'})+' · เวลาไทย','<span class="line wrap">'+button('tab:queue',icon('ListVideo')+' คิวโพสต์')+button('tab:history',icon('History')+' ประวัติโพสต์')+'</span>');
 const need=attentionHtml(6);
 if(!state.rows.length&&!real.length)return top+need+empty('ยังไม่มีงาน','ทำตามหน้าเริ่มต้นใช้งานทีละข้อ แล้วกลับมาดูผลที่นี่',button('tab:setup','เริ่มต้นใช้งาน','hot'))+
  (state.accounts.some(a=>a.spStatus?.remaining>0)?'<section class="block"><h2>ความพร้อม</h2>'+healthList()+'</section>':'');
 const waiting=real.filter(t=>!taskEnded(t)&&t.intent!=='hold'),next=waiting.slice().sort((a,b)=>a.at.localeCompare(b.at));
 const week=real.filter(t=>Date.now()-new Date(t.at)<7*864e5),sent=countLegs(week,['done','comment']),failed=countLegs(week,['failed']);
 const metric=(label,value,hint='',tone='')=>'<div><small>'+label+'</small><strong class="'+tone+'">'+value+'</strong><small class="metric-hint">'+hint+'</small></div>';
 const running=state.rows.filter(r=>r.active).length;
 const metrics=[metric('คลิปวันนี้',mine.length,'โพสต์แล้ว '+mine.filter(isPosted).length+' คลิป'),
  metric('โพสต์สำเร็จวันนี้',countLegs(mine,['done','comment']),'จาก '+mine.reduce((n,t)=>n+Object.keys(t.legs||{}).length,0)+' ปลายทาง','green'),
  metric('รอดำเนินการ',waiting.length,next[0]?'รอบถัดไป '+dayTime(next[0].at):'ไม่มีงานรอ'),
  metric('ไม่สำเร็จ 7 วัน',failed,sent+failed?'สำเร็จ '+sent+' ปลายทาง':'ยังไม่มีการโพสต์',failed?'red':''),
  metric('ชุดที่เปิดทำงาน',running+' / '+state.rows.length,running?'':'ยังไม่เปิดชุดใด')].join('');
 const queue=next.slice(0,6).map(t=>button('task:'+t.id,'<time>'+dayTime(t.at)+'</time><span class="grow"><b>'+esc(t.product?.name||'รอค้นหาสินค้า')+'</b><small class="blockline">'+esc(rowName(t))+' · '+stage(t)+'</small></span>'+legDots(t),'queue')).join('');
 const done=real.filter(isPosted).slice().sort((a,b)=>b.at.localeCompare(a.at)).slice(0,6);
 const rows=state.rows.map(r=>{
  const all=mine.filter(t=>t.row===r.id),[text,tone]=status(r);
  return '<tr><td>'+button('results:'+r.id,pic(r)+'<span>'+esc(name(r))+'</span>','bare')+'</td>'+destinations.map(key=>'<td>'+(r.dest[key].on?all.filter(t=>['done','comment'].includes(legState(t,key))).length+' / '+all.filter(t=>t.legs?.[key]).length:'<span class="dim">ปิด</span>')+'</td>').join('')+'<td>'+button('activity:'+r.id,dot(tone)+esc(text),'bare '+tone)+'</td></tr>';
 }).join('');
 return top+(need?'<section aria-label="รอคุณจัดการ" class="attention-list"><h2>รอคุณจัดการ</h2>'+need+'</section>':'')+
  '<div class="block metrics dash-metrics">'+metrics+'</div>'+
  state.rows.filter(r=>r.reserveTarget&&r.productRules&&r.sp).map(r=>'<section class="block"><h2>คลังสินค้าสำรอง · '+esc(name(r))+'</h2>'+reserveInfo(r)+'</section>').join('')+
  '<div class="split"><section class="block"><h2>โพสต์สำเร็จ 7 วัน</h2>'+weekChart(real)+'</section><section class="block"><h2>ความพร้อม</h2>'+healthList()+'</section></div>'+
  '<div class="split"><section class="block"><div class="pair"><h2>คิวถัดไป</h2>'+button('tab:queue','ดูทั้งหมด','bare')+'</div>'+(queue||'<p>ยังไม่มีงานรอ</p>')+'</section>'+
  '<section class="block"><div class="pair"><h2>โพสต์ล่าสุด</h2>'+button('tab:history','ดูประวัติ','bare')+'</div>'+(done.map(t=>button('task:'+t.id,'<span class="grow"><b>'+esc(t.product?.name||t.name)+'</b><small class="blockline">'+dayTime(t.at)+' · '+esc(rowName(t))+'</small></span>'+legDots(t),'queue')).join('')||'<p>ยังไม่มีโพสต์ที่ยืนยันแล้ว</p>')+'</section></div>'+
  (rows?'<section class="block report"><h2>วันนี้แยกตามชุด</h2><div class="scroll"><table><thead><tr><th>ชุด</th><th>Facebook</th><th>YouTube</th><th>Shopee</th><th>สถานะ</th></tr></thead><tbody>'+rows+'</tbody></table></div></section>':'');
}
const rowName=t=>{const r=state.rows.find(r=>r.id===t.row);return r?name(r):t.kind==='manual'?'เพิ่มเองจากคิว':t.name||''};
