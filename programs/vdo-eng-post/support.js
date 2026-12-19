/* Support conversation adapted from MV Studio's green feedback panel. */
(() => {
  const root=document.querySelector('#supportRoot')
  const $=s=>root.querySelector(s)
  const panel=$('#support')
  const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
  let files=[],rows=[],kind='bug',timer,loading=false,remote=[],account='',signature=''
  const waiting=()=>rows.some(m=>m.status==='pending')
  async function api(path,body){
    const r=await fetch('/api/support'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
    const data=await r.json()
    if(!r.ok)throw Error(data.error||'ติดต่อโปรแกรมไม่ได้')
    return data
  }
  const status=text=>$('#support-status').textContent=text
  function render(){
    const box=$('#support-messages')
    const nearBottom=box.scrollTop+box.clientHeight>=box.scrollHeight-60
    box.innerHTML=rows.length?rows.map(m=>{
      const update=remote.find(r=>r.id===m.sent)
      const statuses={new:'รับเรื่องแล้ว',approved:'ทีมงานรับแก้',rejected:'ทีมงานยังไม่รับแก้',fixing:'กำลังแก้',fixed:'แก้แล้ว'}
      return '<article class="support-message '+(m.from==='user'?'support-user':'support-ai')+'"><small>'+ (m.from==='user'?(m.kind==='idea'?'💡 ความคิดเห็น':'🐞 แจ้งปัญหา'):'AI ช่วยตอบ')+'</small><p>'+escape(m.text)+'</p>'+
        (m.images||[]).map(im=>'<a href="'+escape(im.url)+'" target="_blank" rel="noopener"><img src="'+escape(im.url)+'" alt="ภาพประกอบปัญหา"></a>').join('')+
        (m.status==='failed'?'<p class="support-error">'+escape(m.error)+'</p><button data-support-retry="'+m.id+'">ลองใหม่</button>':'')+
        (m.report?'<details class="support-report"><summary>ตรวจสรุปรายงาน</summary><b>'+escape(m.report.title)+'</b><p>'+escape(m.report.summary)+'</p><p>'+escape(m.report.steps)+'</p><p>'+escape(m.report.tried)+'</p><small>ส่งข้อความ ภาพแนบ และสรุปนี้ให้ทีม Triple School</small></details>'+
          (m.sent?'<p class="support-success">ส่งให้ทีมแล้ว #'+escape(m.sent)+(update?' · '+escape(statuses[update.status]||update.status)+(update.fixed_version?' · รุ่น '+escape(update.fixed_version):''):'')+'</p>':
          '<button class="support-send" data-support-team="'+m.id+'">ส่งให้ทีมงาน</button>')+
          ' <a href="/api/support/export/'+m.id+'" download>เก็บสรุปเป็นไฟล์</a>':'')+'</article>'
    }).join(''):'<p class="support-empty">เล่าปัญหาหรือเสนอไอเดียได้ที่นี่ แนบรูปหรือวางรูปจากคลิปบอร์ดได้ AI จะช่วยตรวจให้ก่อน คุณเลือกส่งสรุปให้ทีมงานได้ภายหลัง</p>'
    if(nearBottom)box.scrollTop=box.scrollHeight
    $('#support-send').disabled=loading||waiting()
    $('#support-account-name').textContent=account||'บัญชี Triple School สำหรับส่งให้ทีมงาน'
    $('#support-login').hidden=!!account
    $('#support-logout').hidden=!account
  }
  async function poll(){
    if(!panel.open)return
    try{
      const data=await api('')
      rows=data.messages;account=data.account
      const next=JSON.stringify([rows,account,remote])
      if(signature!==next){signature=next;render()}
      status(waiting()?'AI กำลังดูให้อยู่…':'')
    }catch(e){status(e.message)}
    clearTimeout(timer)
    if(panel.open)timer=setTimeout(poll,2500)
  }
  window.openSupportChat=async()=>{
    if(!panel.open)panel.show()
    $('#support-text').focus()
    if(demo){status('ตัวอย่างหน้าแชท เปิดโปรแกรมจริงเพื่อให้ AI ช่วยตอบ');render();return}
    await poll()
    try{remote=await api('/remote');signature='';render()}catch(e){status(e.message)}
  }
  $('#close').onclick=()=>{panel.close();clearTimeout(timer)}
  panel.addEventListener('close',()=>clearTimeout(timer))
  root.addEventListener('click',async e=>{
    const b=e.target.closest('button')
    if(!b)return
    const k=b.dataset.supportKind
    if(k){
      kind=k
      root.querySelectorAll('[data-support-kind]').forEach(el=>el.setAttribute('aria-pressed',String(el.dataset.supportKind===kind)))
    }
    if(b.dataset.supportRemove!==undefined){files.splice(Number(b.dataset.supportRemove),1);attachments()}
    const id=b.dataset.supportRetry||b.dataset.supportTeam
    if(!id)return
    if(b.dataset.supportTeam&&!account){
      $('.support-account').open=true
      $('#support-login [name=email]').focus()
      status('เข้าสู่ระบบ Triple School แล้วกดส่งรายงานนี้อีกครั้ง')
      return
    }
    b.disabled=true
    try{
      await api(b.dataset.supportRetry?'/retry':'/send',{id})
      await poll()
    }catch(err){status(err.message)}finally{if(b.isConnected)b.disabled=false}
  })
  function attachments(){
    $('#support-attachments').innerHTML=files.map((f,i)=>'<span><img src="'+f.uri+'" alt="'+escape(f.name)+'"><button type="button" data-support-remove="'+i+'" aria-label="ลบภาพ '+escape(f.name)+'">×</button></span>').join('')
  }
  async function pick(input){
    for(const f of input){
      if(files.length>=5){status('แนบได้ไม่เกิน 5 รูป');break}
      if(!/^image\/(png|jpeg|webp|gif)$/.test(f.type)){status('เลือกไฟล์ PNG, JPEG, GIF หรือ WebP');continue}
      if(f.size>4*1024*1024){status('รูปละไม่เกิน 4 MB');continue}
      const uri=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(Error('อ่านรูปไม่ได้'));r.readAsDataURL(f)})
      files.push({name:f.name,uri})
    }
    attachments()
  }
  $('#support-file').onchange=e=>{pick(e.target.files).catch(e=>status(e.message));e.target.value=''}
  $('#support-text').addEventListener('paste',e=>{
    const images=[...e.clipboardData.items].filter(i=>i.kind==='file'&&i.type.startsWith('image/')).map(i=>i.getAsFile())
    if(images.length){e.preventDefault();pick(images).catch(e=>status(e.message))}
  })
  $('#support-compose').onsubmit=async e=>{
    e.preventDefault()
    if(demo){status('เปิดโปรแกรมจริงเพื่อให้ AI ช่วยตอบ');return}
    if(loading||waiting())return
    const text=$('#support-text').value.trim()
    if(!text&&!files.length)return
    loading=true;render();status('กำลังส่งให้ AI…')
    try{
      await api('/message',{text,kind,channel:current?.id,step:labels[step],
        images:files.map(f=>({data:f.uri.split(',')[1]}))})
      $('#support-text').value='';files=[];attachments()
      await poll()
    }catch(err){status(err.message)}finally{loading=false;render()}
  }
  $('#support-login').onsubmit=async e=>{
    e.preventDefault()
    const form=e.target,button=form.querySelector('button')
    button.disabled=true
    try{
      await api('/login',{email:form.elements.email.value,password:form.elements.password.value})
      form.elements.password.value=''
      await poll()
    }catch(err){status(err.message)}finally{button.disabled=false}
  }
  $('#support-logout').onclick=async()=>{
    try{await api('/logout',{});remote=[];await poll()}catch(e){status(e.message)}
  }
})()

