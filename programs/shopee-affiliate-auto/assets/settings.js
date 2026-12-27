// หน้าตั้งค่า. Each block saves on its own button; the server checks every value again (actions.py _settings).
const SAFE_LIMITS={gap:10,perDay:0};
const limitOf=(key,account)=>({...SAFE_LIMITS,...(state.settings?.limits?.[key]||{}),...(account?.limits||{})});
const limitFields=(id,value)=>'<label class="limit"><span>ห่างกันอย่างน้อย</span><input type="number" min="0" max="720" required data-limit="'+id+':gap" value="'+value.gap+'"><span>นาที</span></label>'+
 '<label class="limit"><span>ไม่เกินวันละ</span><input type="number" min="0" max="200" required data-limit="'+id+':perDay" value="'+value.perDay+'"><span>โพสต์</span></label>';
function readLimit(id){
 const inputs=$$('[data-limit^="'+id+':"]');
 if(!inputs.every(el=>el.reportValidity()))throw Error('ใส่ตัวเลขให้ถูกต้องก่อนบันทึก');
 return Object.fromEntries(inputs.map(el=>[el.dataset.limit.split(':')[1],Number(el.value)]));
}
function accountLimitRow(a){
 const own=!!a.limits,l=limitOf(a.service,a);
 return '<li><span class="line">'+destIcon(a.service)+'<span class="grow"><b>'+esc(a.name)+'</b><small class="blockline">'+(own?'ตั้งแยกไว้ · ห่าง '+l.gap+' นาที · '+(l.perDay?'วันละไม่เกิน '+l.perDay:'ไม่จำกัดจำนวน'):'ใช้ค่ารวม')+'</small></span></span><span class="line">'+button('limitEdit:'+a.id,own?'แก้':'ตั้งแยก')+(own?button('limitClear:'+a.id,'ใช้ค่ารวม','bare'):'')+'</span></li>';
}
function settingsView(){
 const s=state.settings||{},late=s.late==='keep'?'keep':'skip',keep=s.keepClips||0;
 const posters=state.accounts.filter(a=>destinations.includes(a.service)&&a.connected);
 const radio=(v,label,hint)=>'<label class="choice-line"><input type="radio" name="late" value="'+v+'" '+(late===v?'checked':'')+'><span><b>'+label+'</b><small class="blockline">'+hint+'</small></span></label>';
 const member=$('#schoolAccount')?.textContent||'';
 return title('ตั้งค่า','มีผลกับทุกชุด งานที่ส่งไปแล้วไม่เปลี่ยน')+'<div class="settings-grid">'+
 '<section class="block"><h2>จังหวะการโพสต์</h2><p>เว้นระยะเพื่อไม่ให้เพจหรือช่องเดียวกันโพสต์ติดกันหลายคลิป รวมถึงตอนเปิดคอมหลังปิดไปนาน</p>'+
  destinations.map(k=>'<fieldset class="limit-set"><legend>'+destIcon(k)+' '+destName[k]+'</legend>'+limitFields(k,limitOf(k))+'</fieldset>').join('')+
  '<small>จำนวนต่อวัน 0 คือไม่จำกัด นับแยกทีละเพจ ช่อง และเครื่อง</small><div class="end">'+button('saveLimits','บันทึกจังหวะ','hot')+'</div></section>'+
 '<section class="block"><h2>ตั้งแยกรายบัญชี</h2><p>บัญชีใหม่ควรเริ่มช้ากว่าบัญชีที่ใช้มานาน</p>'+(posters.length?'<ul class="limit-list">'+posters.map(accountLimitRow).join('')+'</ul>':'<p>ยังไม่มีบัญชีปลายทางที่เชื่อมแล้ว</p>'+button('tab:input','เชื่อมบัญชี'))+'</section>'+
 '<section class="block"><h2>งานที่เลยเวลา</h2><p>ใช้เมื่อเลยเวลาโพสต์เกิน 2 ชั่วโมง เช่น ปิดคอมไว้</p><fieldset class="plain"><legend class="sr-only">งานที่เลยเวลา</legend>'+radio('skip','ข้าม','ไม่โพสต์ย้อนหลัง รอบถัดไปทำตามปกติ')+radio('keep','เก็บคลิปไว้ให้เลือก','คลิปที่ทำเสร็จแล้วรอคุณกดโพสต์เอง')+'</fieldset><div class="end">'+button('saveLate','บันทึก','hot')+'</div></section>'+
 '<section class="block"><h2>พื้นที่เก็บคลิป</h2><p>ลบเฉพาะไฟล์คลิปของงานที่จบแล้ว ประวัติและลิงก์โพสต์ยังอยู่</p><label>เก็บคลิปไว้<select id="keepClips">'+[[0,'ตลอด ไม่ลบเอง'],[7,'7 วัน'],[14,'14 วัน'],[30,'30 วัน'],[60,'60 วัน'],[90,'90 วัน']].map(([v,l])=>opt(v,l,keep)).join('')+'</select></label><div class="end">'+button('tab:library','เปิดคลังวิดีโอ')+button('saveKeep','บันทึก','hot')+'</div></section>'+
 '<section class="block"><h2>แนวคลิปจาก Triple School</h2><p>'+esc(centerStatus())+'</p>'+capNote('syncCatalog')+'<div class="end">'+button('syncCatalog',icon('RefreshCw')+' ดึงแนวคลิปใหม่','',!cap('syncCatalog').on)+'</div></section>'+
 '<section class="block"><h2>สมาชิกและสิทธิ์ใช้งาน</h2><p><b>'+esc(member)+'</b></p><p>โปรแกรมตรวจสิทธิ์กับ Triple School เป็นระยะ ถ้าสิทธิ์หมด งานที่ตั้งไว้จะหยุดรอ ข้อมูลไม่หาย</p><div class="end">'+button('memberOpen','ดูบัญชีและตรวจสิทธิ์')+'</div></section>'+
 '<section class="block"><h2>รุ่นของโปรแกรม</h2><p>ใช้อยู่ v'+esc(state.version)+(state.channel==='rc'?' · รุ่นทดสอบก่อนขาย':'')+'</p><p>การอัปเดตเก็บบัญชี คิว และตารางไว้ครบ</p><div class="end">'+button('checkUpdate','ตรวจรุ่นใหม่')+'</div></section>'+
 '<section class="block"><h2>แจ้งปัญหา</h2><p>ส่งข้อความหรือภาพหน้าจอถึงทีม Triple School ไม่มีรหัสผ่านหรือคุกกี้ส่งไปด้วย</p><div class="end">'+button('feedbackOpen','เปิดแชทแจ้งปัญหา')+'</div></section></div>';
}
async function saveSettings(value,text){await act('settings',{value});notify(text)}
featureTabs.push({key:'settings',order:20,icon:'Settings',label:'ตั้งค่า',view:settingsView,
 async click(action,key){
  if(action==='saveLimits'){await saveSettings({limits:Object.fromEntries(destinations.map(k=>[k,readLimit(k)]))},'บันทึกจังหวะการโพสต์แล้ว');return true}
  if(action==='saveLate'){await saveSettings({late:$('input[name="late"]:checked').value},'บันทึกแล้ว');return true}
  if(action==='saveKeep'){
   const days=Number($('#keepClips').value);
   if(days&&!(state.settings?.keepClips)){popup('ลบคลิปเก่าอัตโนมัติ','<p>คลิปของงานที่จบเกิน '+days+' วันจะถูกลบออกจากเครื่องนี้ภายใน 1 ชั่วโมง และลบต่อเนื่องทุกวัน</p><small>ไฟล์ที่ลบแล้วกู้คืนไม่ได้ ถ้ามีคลิปที่อยากเก็บ ให้บันทึกไฟล์จากคลังวิดีโอก่อน</small>',button('close','ยกเลิก')+button('keepYes:'+days,'ลบเมื่อครบ '+days+' วัน','danger'));return true}
   await saveSettings({keepClips:days},'บันทึกแล้ว');return true;
  }
  if(action==='keepYes'){await act('settings',{value:{keepClips:Number(key)}});modal.close();notify('จะลบคลิปเมื่อครบ '+key+' วัน');return true}
  if(action==='limitEdit'){const a=acct(key);popup('จังหวะของ '+esc(a.name),'<div class="limit-set">'+limitFields('own',limitOf(a.service,a))+'</div><small>ใช้แทนค่ารวมเฉพาะบัญชีนี้ ทุกเพจและช่องในบัญชีนับแยกกัน</small>',footer('limitSave:'+a.id));return true}
  if(action==='limitSave'){await act('accountLimits',{id:key,value:readLimit('own')});modal.close();notify('บันทึกจังหวะของบัญชีนี้แล้ว');return true}
  if(action==='limitClear'){await act('accountLimits',{id:key,value:null});notify('กลับไปใช้ค่ารวมแล้ว');return true}
  if(action==='memberOpen'){$('#schoolAccount').click();return true}
  if(action==='checkUpdate'){$('[data-action="updateAll"]').click();return true}
  if(action==='feedbackOpen'){if(typeof window.fbToggle==='function')window.fbToggle(true);else notify('แชทแจ้งปัญหายังไม่พร้อม รอสักครู่แล้วลองใหม่',true);return true}
  return false;
 }});
