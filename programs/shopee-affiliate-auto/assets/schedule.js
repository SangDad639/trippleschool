// จำนวนคลิป วัน และเวลาโพสต์ของแต่ละชุด. Uses app.js's draft, preset, popup and field helpers.
const dayNames=['จ.','อ.','พ.','พฤ.','ศ.','ส.','อา.'],dayFull=['จันทร์','อังคาร','พุธ','พฤหัสบดี','ศุกร์','เสาร์','อาทิตย์'];
const scheduleDays=s=>s.days||[0,1,2,3,4,5,6];
const daysText=s=>scheduleDays(s).length===7?'ทุกวัน':scheduleDays(s).map(d=>dayNames[d]).join(' ');
const daysField=s=>'<fieldset class="days"><legend>โพสต์วันไหนบ้าง</legend>'+dayNames.map((n,i)=>'<label title="'+dayFull[i]+'"><input type="checkbox" data-day="'+i+'" aria-label="'+dayFull[i]+'" '+(scheduleDays(s).includes(i)?'checked':'')+'><span>'+n+'</span></label>').join('')+'</fieldset>';
const autoReserveLabel='อัตโนมัติ · ขั้นต่ำ 100 รายการต่อชุด';
const autoReserveGoal=slots=>Math.min(120,Math.max(100,Math.ceil(slots*1.25)));
function reserveField(){
 const target=draft.reserveAuto?'auto':draft.reserveTarget||0;
 return '<fieldset class="spread-set"><legend>คลังสินค้าสำรอง</legend>'+
  '<label>จำนวนสินค้าที่เตรียมไว้<select id="reserveTarget">'+
   opt(0,'ปิด',target)+opt('auto',autoReserveLabel,target)+
   [6,12,15,24,30,40,50,60,90,100,120].map(n=>opt(n,n+' รายการ',target)).join('')+
  '</select></label><small id="reserveHint" class="blockline"></small>'+
  '<label class="spread-choice" id="oldStockChoice"><input type="checkbox" id="reserveFallback" '+(draft.reserveFallback!==false?'checked':'')+'><span>ใช้สินค้าเก่าระหว่างพักค้นหาเมื่อคลังพร้อมใช้หมด<small class="blockline">เฉพาะประวัติชุดเดิมที่ตรวจราคาและสต็อกภายใน 48 ชั่วโมง ผ่านกฎห้ามซ้ำ มีรูปและลิงก์ยืนยัน ถ้าไม่มีให้รอ</small></span></label>'+
  '<label class="spread-choice" id="reserveWhilePaused"><input type="checkbox" id="primeReserve" '+(draft.primeReserve?'checked':'')+'><span>เติมคลังให้ครบหนึ่งครั้งระหว่างพัก Flow<small class="blockline">เริ่มเมื่อบัญชีพร้อม ใช้การค้นหาและลิงก์จริง ยังไม่สร้างคลิปหรือโพสต์</small></span></label>'+
  '</fieldset><fieldset class="spread-set"><legend>ตั้งเวลาแบบด่วน</legend>'+
  button('hourlySlots',icon('Clock')+' ตั้ง 24 รอบ ทุกชั่วโมง · <span id="hourlyTarget"></span>','bare')+
  '<div class="line wrap">'+[45,30,20,15].map(m=>button('everySlots:'+m,'ทุก '+m+' นาที · '+1440/m+' รอบ','bare')).join('')+
  '</div><small>ปุ่มนาทีจะจัดเวลาตลอดวัน ปิดการสุ่ม และคงโหมดคลังที่เลือกไว้</small></fieldset>';
}
function reserveHint(){
 const slots=draft.schedule.times.length;
 if(draft.reserveAuto)draft.reserveTarget=autoReserveGoal(slots);
 const n=draft.reserveTarget||0;
 $('#hourlyTarget').textContent=n?'สำรอง '+(draft.reserveAuto?autoReserveGoal(24):Math.max(autoReserveGoal(24),n))+' รายการ':'ปิดคลังอยู่';
 $('#reserveWhilePaused').hidden=!n;
 $('#oldStockChoice').hidden=!n;
 if(!n){draft.primeReserve=false;$('#primeReserve').checked=false}
 $('#reserveHint').textContent=!n?'ค้นหาเมื่อถึงรอบผลิต ยังไม่เติมคลัง':
  (draft.reserveAuto?'เป้าอัตโนมัติ '+n+' รายการ · เผื่อ 25% ขั้นต่ำ 100 รายการต่อชุด · ':'')+'เมื่อเปิด Flow จะเติมระหว่างรอทุกวัน รวมถึงวันที่ไม่มีโพสต์ · ใช้ '+slots+' รายการต่อวันโพสต์ รวมทุกปลายทาง · คลังรวมทุกชุดสูงสุด 1,000 รายการ · เติมรอบละไม่เกิน 5 รายการด้วยลิงก์จริง เว้นอย่างน้อย 10 นาทีต่อบัญชีระหว่างรอบ เก็บ 7 วันนับจากเวลาที่แต่ละรายการเข้าคลัง เริ่มทยอยตรวจราคาและสต็อกตั้งแต่ 36 ชม. รอบละไม่เกิน 3 รายการ เมื่อครบ 48 ชม. จะแยกไว้รอตรวจ';
}
function coverageText(row){
 const m=row.reserveStatus?.minutes;
 if(!Number.isFinite(m))return '';
 const hours=Math.floor(m/60),minutes=m%60;
 const period=[hours>=24?Math.floor(hours/24)+' วัน':'',(hours%24||!m)?hours%24+' ชม.':'',minutes?minutes+' นาที':''].filter(Boolean).join(' ');
 if(!row.active)return 'เทียบอัตราใช้ในวันโพสต์ ประมาณ '+period;
 return 'คาดว่าจะพอใช้อีก '+period+' หากไม่เติมเพิ่ม';
}
function reserveCounts(s){
 const figures=[['ค้นพบล่าสุด',s.discovered],['ผ่านกฎรอบล่าสุด',s.passed],['รอสร้างลิงก์หรือตรวจลิงก์',s.pending]];
 return '<dl class="reserve-counts" aria-label="ผลค้นหาและคิวสร้างลิงก์">'+figures.map(([label,n])=>
  '<div><dt>'+label+'</dt><dd>'+(Number.isInteger(n)?n+' รายการ':'ยังไม่มีข้อมูล')+'</dd></div>').join('')+'</dl>';
}
function reserveInfo(row){
 if(!row.reserveTarget)return '';
 const s=row.reserveStatus||{},n=s.ready||0,sp=acct(row.sp)?.spStatus;
 const note=n>=row.reserveTarget?'ครบตามเป้า':!row.active&&!row.primeReserve?'พักเติมคลัง':
  state.mode==='simulation'?'โหมดจำลอง · ไม่เติมสินค้าจริง':
  (row.primeReserve?'เปิดเติมคลังครั้งเดียว · พักโพสต์อยู่ · ':'')+
  (sp?.remaining||sp?.hold?spWaitLabel(acct(row.sp))+(n?' · ใช้สินค้าที่เตรียมไว้ได้':''):
   s.poolFull?'คลังรวมเต็ม จะเติมต่อเมื่อมีที่ว่าง':
   s.note||(row.primeReserve?'ทยอยเติมสินค้า':'เติมคลังอัตโนมัติระหว่างรอรอบโพสต์ รวมถึงวันที่ไม่มีโพสต์'));
 const summary=[row.reserveAuto?autoReserveLabel:'กำหนดจำนวนเอง',coverageText(row),
  s.early?'รอตรวจล่วงหน้า '+s.early+' รายการ':'',
  s.stale?'รอตรวจราคาและสต็อกอีก '+s.stale+' รายการ':''].filter(Boolean).join(' · ');
 return '<div class="modal-notice"><b>สินค้าสำรองพร้อมใช้ '+n+' / '+row.reserveTarget+' รายการ</b>'+
  reserveCounts(s)+
  '<small class="blockline">เก็บคิวที่ผ่านกฎไว้ 6 ชม. · เติมรอบละไม่เกิน '+(s.batchSize||5)+' รายการ · เว้นอย่างน้อย 10 นาทีต่อบัญชีระหว่างรอบ</small>'+
  (state.reservePool?'<small class="blockline">คลังรวมทุกชุด ใช้พื้นที่ '+state.reservePool.used+' / '+state.reservePool.limit.toLocaleString('en-US')+' รายการ</small>':'')+
  '<small class="blockline">เก็บ 7 วันนับจากเวลาที่แต่ละรายการเข้าคลัง'+(s.firstExpiry?' · รายการแรกหมดอายุ '+esc(dayTime(s.firstExpiry)):'')+' · เริ่มตรวจราคาและสต็อกซ้ำเมื่อครบ 36 ชม. รอบละไม่เกิน 3 รายการ</small>'+
  (s.fallback?'<small class="blockline">สินค้าเก่าที่ตรวจภายใน 48 ชม. ใช้ได้ระหว่างพักค้นหา '+s.fallback+' รายการ · ไม่อ้างราคาและสต็อก</small>':'')+
  '<small class="blockline">'+esc(summary)+'</small>'+
  (s.low?'<b class="orange blockline" role="status">คลังเหลือใช้ไม่ถึง 6 ชั่วโมง</b>':'')+
  (s.capacity?'<small class="orange blockline">'+esc(s.capacity)+'</small>':'')+
  '<small class="blockline">'+esc(note)+'</small></div>';
}
function scheduleView(){
 const s=draft.schedule;
 popup('จำนวนคลิปและเวลา','<div class="stack">'+(s.auto?'<p class="modal-notice">ชุดนี้ใช้การเกลี่ยเวลาอัตโนมัติ · จำนวนคลิปและวันมีผล ส่วนเวลาด้านล่างจะใช้เมื่อเปลี่ยนเป็นเวลาที่ตั้งเองในหน้าเริ่มงาน</p>':'')+'<label>เลือก Preset<select id="preset">'+opt('','กำหนดเอง',preset)+state.presets.map(p=>opt(p.id,p.name+' · '+p.times.length+' คลิป',preset)).join('')+'</select></label><div class="line wrap">'+button('newPreset',icon('Bookmark')+' บันทึกเป็น Preset ใหม่')+(preset?button('updatePreset','อัปเดต Preset')+button('deletePreset',icon('Trash2')+' ลบ Preset','bare red'):'')+'</div><div id="presetEdit"></div>'+daysField(s)+'<div class="fields">'+field('คลิปต่อวัน','qty',s.times.length,'number','min="1" max="96" required')+field('ผลิตล่วงหน้า (นาที)','lead',s.lead,'number','min="0" max="1440" required')+'<label>สุ่มเวลา<select id="jitter">'+[0,5,10,15].map(n=>opt(n,n?'± '+n+' นาที':'ปิด',s.jitter)).join('')+'</select></label><label>ลำดับของชุด<select id="priority">'+[['1','ทำก่อน'],['0','ปกติ'],['-1','ทำทีหลัง']].map(([v,l])=>opt(v,l,String(draft.priority||0))).join('')+'</select></label></div>'+reserveField()+button('spread',icon('Clock')+' เกลี่ยเวลาให้ห่างเท่ากันทั้งวัน')+'<div><div class="slot dim"><span>ลำดับ</span><span>เวลาโพสต์ (24 ชม.)</span><span>เริ่มผลิต</span></div><div id="times"></div></div><small>เวลาไทย · ยืนยันจะเปลี่ยนเฉพาะชุดนี้ · อัปเดต Preset จะใช้กับการเลือกครั้งถัดไป</small></div>',footer('saveSchedule','ยืนยัน'));
 timeFields();
}
// A native time field can switch to AM/PM with the browser locale.
const clockTime=/^(?:[01]\d|2[0-3]):[0-5]\d$/;
const twoDigits=n=>String(n).padStart(2,'0');
const timeOfDay=minutes=>twoDigits(Math.floor(minutes/60)%24)+':'+twoDigits(minutes%60);
function minutesOfDay(t){
 const [h,m]=t.split(':').map(Number);
 return h*60+m;
}
function startTime(t,lead){
 if(!clockTime.test(t))return '—';
 const v=minutesOfDay(t)-lead;
 return timeOfDay(v+1440)+(v<0?' · วันก่อน':'');
}
function timeFields(){
 reserveHint();
 $('#times').innerHTML=draft.schedule.times.map((t,i)=>
  '<div class="slot"><span>'+twoDigits(i+1)+'</span><div class="slot-time">'+
  '<input type="text" inputmode="numeric" autocomplete="off" pattern="'+clockTime.source+'" placeholder="00:00" data-time="'+i+'" value="'+esc(t)+'" aria-label="เวลาโพสต์ '+(i+1)+' (24 ชั่วโมง)" required>'+
  '<button type="button" data-action="clock" aria-expanded="false" aria-label="เลือกเวลาโพสต์ '+(i+1)+'" title="เลือกเวลาแบบ 24 ชั่วโมง">'+icon('Clock')+'</button></div>'+
  '<output>'+startTime(t,draft.schedule.lead)+'</output></div>'
 ).join('');
}
function updateTime(input){
 const value=input.value;
 if(/^\d{4}$/.test(value))input.value=value.slice(0,2)+':'+value.slice(2);
 input.setCustomValidity(clockTime.test(input.value)?'':'กรอกเวลาแบบ 24 ชั่วโมง ตั้งแต่ 00:00 ถึง 23:59');
 draft.schedule.times[input.dataset.time]=input.value;
 input.closest('.slot').querySelector('output').textContent=startTime(input.value,draft.schedule.lead);
}
function closeClock(){
 const picker=$('#timePicker');
 if(!picker)return;
 picker.closest('.slot').querySelector('[data-action="clock"]').setAttribute('aria-expanded','false');
 picker.remove();
}
function toggleClock(slot){
 const open=slot.querySelector('#timePicker'),trigger=slot.querySelector('[data-action="clock"]');
 closeClock();
 if(open)return trigger.focus();
 const time=slot.querySelector('input').value;
 const [hour,minute]=clockTime.test(time)?time.split(':'):['',''];
 const options=(count,chosen)=>Array.from({length:count},(_,n)=>opt(twoDigits(n),twoDigits(n),chosen)).join('');
 const picker=document.createElement('div');
 picker.id='timePicker';
 picker.innerHTML='<select aria-label="ชั่วโมง">'+(!hour?'<option disabled selected value="">ชม.</option>':'')+options(24,hour)+'</select> : '+
  '<select aria-label="นาที">'+(!minute?'<option disabled selected value="">นาที</option>':'')+options(60,minute)+'</select>'+button('closeClock','ปิด');
 slot.append(picker);
 trigger.setAttribute('aria-expanded','true');
 picker.querySelector('select').focus();
}
/** A preset holds times; whether the Auto Agent spreads them stays this set's own choice. */
function usePreset(p){draft.schedule={...draft.schedule,times:[...p.times],lead:p.lead,jitter:p.jitter,days:[...scheduleDays(p.days?p:draft.schedule)]}}
document.addEventListener('change',event=>{
 const el=event.target;
 if(el.dataset?.day!==undefined)draft.schedule.days=$$('[data-day]:checked').map(x=>Number(x.dataset.day));
 if(el.id==='priority')draft.priority=Number(el.value);
 if(el.id==='reserveTarget'){draft.reserveAuto=el.value==='auto';draft.reserveTarget=draft.reserveAuto?0:Number(el.value);reserveHint()}
 if(el.id==='primeReserve')draft.primeReserve=el.checked;
 if(el.id==='reserveFallback')draft.reserveFallback=el.checked;
});
