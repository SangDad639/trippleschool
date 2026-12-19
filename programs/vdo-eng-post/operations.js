(() => {
 if (demo) {document.querySelector('#ops-open').hidden=true;return}
 document.body.insertAdjacentHTML('beforeend',`
 <dialog id="ops" class="amp">
 <header><strong>สรุปงาน · 0.3.4</strong><button data-close aria-label="ปิด">×</button></header>
 <div class="tools"><button id="folder">เปิดโฟลเดอร์ผลงาน</button><button id="sync">รวมคลิปตอนนี้</button><button id="alerts">แจ้งเตือน</button><button id="reload">รีเฟรช</button></div>
 <p id="health"></p><div id="metrics"></div>
 <div class="tools"><select id="scope" aria-label="ช่อง"></select><select id="period" aria-label="ช่วงเวลา"><option value="all">ทุกช่วงเวลา</option><option value="night">เมื่อคืน 18.00–06.00</option><option value="today">วันนี้</option><option value="week">7 วันล่าสุด</option></select><input type="search" id="query" placeholder="ค้นหาชื่อเรื่อง"></div>
 <details id="gallery"></details><details id="settings"><summary>ตั้งค่าความชอบและตรวจความพร้อมของช่อง</summary><div id="preferences"></div></details>
 <p role="status" class="info"></p><div id="jobs"></div>
 </dialog>
 <dialog id="desk" class="amp">
 <header><strong>แจ้งปัญหา · เสนอความคิดเห็น</strong><button data-close aria-label="ปิด">×</button></header>
 <small id="context"></small><div id="messages"></div>
 <form id="ticket"><div class="tools"><label><input type="radio" name="kind" value="bug" checked> แจ้งปัญหา</label><label><input type="radio" name="kind" value="idea"> เสนอความคิดเห็น</label></div>
 <textarea required maxlength="2600" placeholder="เล่าปัญหาหรือไอเดีย วางภาพได้สูงสุด 5 รูป · กรุณาปิดบังข้อมูลส่วนตัว"></textarea>
 <div id="pictures"></div><label><input type="checkbox" name="log"> แนบสถานะและข้อความผิดพลาดของงาน</label>
 <div class="tools"><label class="attach">＋ แนบรูป<input type="file" accept="image/*" multiple hidden></label><button class="primary">บันทึกในเครื่อง</button></div></form>
 <small>ยังไม่เชื่อมศูนย์รับเรื่องของทีมงาน · ดาวน์โหลด ZIP เพื่อส่งเอง</small><p role="status" class="info"></p>
 </dialog>`)
 const el=id=>document.getElementById(id), ops=el('ops'),desk=el('desk')
 const call=(name,body)=>request('ops/'+name,body)
 let clips=[],rows=[],context={},pics=[],last
 const info=(dlg,msg)=>dlg.querySelector('.info').textContent=msg
 async function run(dlg,fn,b){
   if(b)b.disabled=true
   info(dlg,'กำลังตรวจสอบ…')
   try{info(dlg,await fn()||'')}catch(e){info(dlg,e.message)}
   finally{if(b)b.disabled=false}
 }
 const fmt=t=>t?new Date(t*1000).toLocaleString('th-TH',{timeZone:'Asia/Bangkok',dateStyle:'short',timeStyle:'short'}):''
 function render(){
   const id=el('scope').value, q=el('query').value.toLowerCase()
   const day=86400, today=Math.floor((Date.now()/1000+25200)/day)*day-25200
   const [from,to]={all:[0,Infinity],today:[today,today+day],week:[today-6*day,today+day],night:[today-21600,today+21600]}[el('period').value]
   const jobs=rows.filter(c=>!id||id===c.id).flatMap(c=>c.tasks.map(t=>({...t,c}))).filter(t=>t.at>=from&&t.at<to&&t.title.toLowerCase().includes(q)).sort((a,b)=>b.at-a.at)
   const videos=clips.filter(v=>(!id||v.channel===id)&&v.modified>=from&&v.modified<to&&v.title.toLowerCase().includes(q))
   el('gallery').innerHTML='<summary>คลิปทั้งหมด รวมเวอร์ชันทดลอง · '+videos.length+'</summary>'+videos.map(v=>`<article><small>${fmt(v.modified)} · ${esc(v.channelName)}</small><a target="_blank" href="/videos/${v.id}">${esc(v.title)}</a></article>`).join('')
   const counts=[['งานที่มีคลิป',t=>t.clip],['โพสต์แล้ว',t=>t.state==='posted'],['พร้อมโพสต์',t=>t.state==='ready'],['ต้องตรวจ',t=>['unknown','failed','partial','missed'].includes(t.state)||t.preview==='paused']]
   el('metrics').innerHTML=counts.map(([k,f])=>`<div><b>${jobs.filter(f).length}</b>${k}</div>`).join('')
   el('jobs').innerHTML=jobs.map(t=>`<article data-channel="${t.c.id}" data-job="${t.id}">
   <small>${esc(t.c.name)} · ${fmt(t.at)||'ยังไม่ได้ผลิต'}</small><strong>${esc(t.title)}</strong>
   <div class="tools"><span>${esc(t.retry?'ยังไม่ได้โพสต์ · สลับเพจไม่สำเร็จ':t.preview==='paused'?'พักการสร้าง':states[t.state]||t.state)}</span>
   ${t.clip?'<a target="_blank" href="/clip/'+t.c.id+'/'+t.id+'">ดูคลิป</a>':''}
   ${/^https:\/\/(www\.|m\.)?facebook\.com\//.test(t.url)?'<a target="_blank" rel="noopener" href="'+esc(t.url)+'">เปิดโพสต์</a>':''}
   ${t.retry&&!t.c.active?'<button data-repeat>ลองโพสต์ใหม่</button>':''}
   ${t.preview==='paused'&&t.state==='queued'&&!t.c.active?'<button data-resume>สร้างต่อ</button>':''}
   <button data-issue>แจ้งปัญหา</button></div>
   ${t.note&&!t.retry?'<small>'+esc(t.note)+'</small>':''}
   ${t.facts?'<details><summary>ผลตรวจเรื่อง</summary>'+esc([t.facts.reason,...t.facts.sources].join(' '))+'</details>':''}</article>`).join('')||'ไม่มีงานในช่วงนี้'
 }
 function settings(){
   const c=rows.find(x=>x.id===el('scope').value),p=c?.preferences||{}
   el('preferences').innerHTML=c?`<p>เพจ ${esc(c.page||'ยังไม่เลือก')} · KIE ${c.key?'มีคีย์แล้ว':'ยังไม่มีคีย์'} · เครดิตล่าสุด ${c.balance??'–'}</p>
   <button id="preflight">ตรวจเพจและเครดิตสด</button>
   ${[['notes','แนวเรื่องและวิธีเล่า'],['likes','ชอบ · จากต้นแบบที่เลือก'],['avoid','หลีกเลี่ยง · เรื่องที่เลือกแก้แทน']].map(([k,v])=>`<label>${v}<textarea id="amp-${k}" maxlength="1200">${esc(p[k]||'')}</textarea></label>`).join('')}
   <label><input id="facts" type="checkbox" ${p.facts?'checked':''}> ให้ Codex ตรวจแหล่งอ้างอิงก่อนเรนเดอร์ พักงานถ้ายืนยันไม่ได้</label>
   <button class="primary" id="saveprefs">บันทึกความชอบ</button>`:'เลือกช่องด้านบนก่อน'
 }
 async function load(sync=false){
   const data=await call(sync?'sync':'dashboard',sync?{}:undefined)
   clips=data.library||[]
   rows=data.rows
   const selected=el('scope').value
   el('scope').innerHTML='<option value="">ทุกช่อง</option>'+rows.map(c=>`<option value="${c.id}">${esc(c.name)}</option>`).join('')
   el('scope').value=selected
   el('health').textContent=[data.error,'รวมแล้ว '+data.exported+' คลิป','ว่าง '+data.free+' GB',data.backup?'สำรอง '+data.backup.slice(6):'รอสำรอง'].filter(Boolean).join(' · ')
   settings();render()
 }
 el('scope').onchange=()=>{settings();render()}
 el('period').onchange=el('query').oninput=render
 el('ops-open').onclick=()=>{ops.showModal();run(ops,()=>load())}
 async function repeat(id,task){
   const data=await call('dashboard'),c=data.rows.find(x=>x.id===id),t=c?.tasks.find(x=>x.id===task)
   if(!t?.retry||c.active)throw Error('กรุณาพักช่องและตรวจสอบสถานะอีกครั้ง')
   if(!confirm('โพสต์คลิปเดิม “'+t.title+'” ไปยัง '+c.page+' ตอนนี้?'))return
   await request('action/retryIdentity',{id,task,revision:c.revision})
   if(ops.open)await load()
   else monitor.close()
   await refresh()
   return 'เริ่มตรวจเพจและส่งคลิปเดิมแล้ว'
 }
 async function action(b){
   const id=el('scope').value
   switch(b.id){
    case 'reload':return load()
    case 'folder': await call('open',{});return
    case 'sync':return load(true)
    case 'alerts':
     if(!('Notification' in window))return 'เบราว์เซอร์ไม่รองรับ'
     if(localStorage.ampAlerts==='on'){localStorage.ampAlerts='off';return 'ปิดแจ้งเตือนแล้ว'}
     if(await Notification.requestPermission()!=='granted')return 'ไม่ได้รับสิทธิ์แจ้งเตือน'
     localStorage.ampAlerts='on';notify();return 'เปิดแจ้งเตือนเมื่อเปิดหน้าโปรแกรมอยู่'
    case 'preflight':{
     const d=await call('check',{id})
     return 'พบเพจ '+d.page+' · '+d.balance+' เครดิต · ว่าง '+d.free+' GB'
    }
    case 'saveprefs':{
     const p=await call('preferences',{id,notes:el('amp-notes').value,likes:el('amp-likes').value,avoid:el('amp-avoid').value,facts:el('facts').checked})
     rows.find(c=>c.id===id).preferences=p
     return 'บันทึกแล้ว'
    }
   }
 }
 ops.addEventListener('click',e=>{
   const b=e.target.closest('button')
   if(b?.id)run(ops,()=>action(b),b)
   if(b?.hasAttribute('data-resume')){
     const d=b.closest('article').dataset,c=rows.find(x=>x.id===d.channel)
     if(confirm('สร้างต่อจากขั้นตอนที่บันทึกไว้? ขั้นตอนที่เหลืออาจใช้เครดิต KIE'))run(ops,async()=>{
       await request('action/previewClip',{id:c.id,revision:c.revision,task:d.job})
       await load()
       return 'เข้าคิวสร้างต่อแล้ว'
     },b)
   }
 })
 function showPics(){
   el('pictures').innerHTML=pics.map((p,i)=>`<button type="button" data-remove="${i}" aria-label="ลบภาพ ${i+1}"><img src="data:image/jpeg;base64,${p}" alt=""> ×</button>`).join('')
 }
 async function add(files){
   for(const f of files){
     if(pics.length>=5)throw Error('แนบได้สูงสุด 5 รูป')
     if(!f.type.startsWith('image/')||f.size>12000000)throw Error('เลือกภาพขนาดไม่เกิน 12 MB')
     const im=await createImageBitmap(f),canvas=document.createElement('canvas')
     const ratio=Math.min(1,1400/Math.max(im.width,im.height))
     canvas.width=im.width*ratio;canvas.height=im.height*ratio
     canvas.getContext('2d').drawImage(im,0,0,canvas.width,canvas.height)
     im.close();pics.push(canvas.toDataURL('image/jpeg',.84).split(',')[1]);showPics()
   }
 }
 const form=el('ticket'),input=form.querySelector('textarea'),file=form.querySelector('[type=file]')
 file.onchange=()=>{const files=[...file.files];file.value='';run(desk,()=>add(files))}
 desk.onpaste=e=>{if(e.clipboardData.files.length){e.preventDefault();run(desk,()=>add([...e.clipboardData.files]))}}
 async function messages(){
   const items=await call('history')
   el('messages').innerHTML=items.reverse().map(x=>`<article><small>${fmt(x.at)} · ${x.kind==='idea'?'ไอเดีย':'ปัญหา'} · ${esc(x.channel)} ${esc(x.title)}</small><div>${esc(x.text)}</div>
   <small>แนบ ${x.images} รูป ${x.diagnostic?' · มีข้อมูลวิเคราะห์':''}</small>
   <div class="tools"><a download href="/ops/report/${x.id}">ดาวน์โหลด ZIP</a>${x.answer?'':'<button data-ai="'+x.id+'">ให้ AI ช่วยดู</button>'}</div>
   ${x.answer?'<p>'+esc(x.answer)+'</p>':''}</article>`).join('')||'เล่าอาการและขั้นตอนที่พบปัญหาได้เลย'
   el('messages').scrollTop=el('messages').scrollHeight
 }
 form.onsubmit=e=>{
   e.preventDefault()
   run(desk,async()=>{
     await call('report',{...context,text:input.value,kind:form.elements.kind.value,log:form.elements.log.checked,images:pics})
     input.value='';pics=[];showPics();await messages();return 'บันทึกในเครื่องแล้ว'
   },form.querySelector('.primary'))
 }
 document.addEventListener('click',e=>{
   const b=e.target.closest('button')
   if(!b)return
   if(b.hasAttribute('data-close')&&b.closest('.amp')){b.closest('dialog').close();return}
   if(b.dataset.remove!==undefined&&desk.contains(b)){pics.splice(+b.dataset.remove,1);showPics();return}
   if(b.dataset.ai&&desk.contains(b)){
     if(confirm('ส่งข้อมูลรายงานนี้และภาพแนบให้ Codex วิเคราะห์?'))run(desk,async()=>{await call('assist',{key:b.dataset.ai});await messages()},b)
     return
   }
   if(b.matches('#help,[data-issue]')){e.preventDefault();e.stopImmediatePropagation();window.openSupportChat();return}
   if(!b.matches('[data-repeat]'))return
   e.stopImmediatePropagation()
   const d=b.closest('article[data-job]')?.dataset|| (monitor.contains(b)?monitor.dataset:{})
   const id=d.channel||current?.id,task=d.job||d.task
   if(b.hasAttribute('data-repeat')){
     if(ops.open)run(ops,()=>repeat(id,task),b)
     else repeat(id,task).catch(err=>alert(err.message))
     return
   }
   const c=list.find(x=>x.id===id)||rows.find(x=>x.id===id)
   if((context.id!==id||context.task!==task)&&(input.value||pics.length)){
     if(!confirm('เปลี่ยนงานและล้างข้อความร่างเดิม?'))return
     input.value='';pics=[];showPics()
   }
   context={id,task}
   el('context').textContent=[c?.name||c?.config?.name,c?.tasks.find(t=>t.id===task)?.title].filter(Boolean).join(' · ')||'ทั่วไป'
   desk.showModal();run(desk,messages);input.focus()
 },true)
 async function notify(){
   if(localStorage.ampAlerts!=='on'||!('Notification' in window)||Notification.permission!=='granted')return
   try{
     const data=await call('dashboard'),next={}
     for(const c of data.rows)for(const t of c.tasks){
       next[t.id]=t.state+'/'+t.preview
       if(last&&last[t.id]!==next[t.id]&&(['ready','posted','failed','unknown','missed','partial'].includes(t.state)||t.preview==='paused')){
         new Notification(c.name,{body:(t.preview==='paused'?'พักการสร้าง':states[t.state])+' · '+t.title,tag:t.id})
       }
     }
     last=next
   }catch(e){console.warn('แจ้งเตือน',e.message)}
 }
 notify();setInterval(notify,15000)
})()
