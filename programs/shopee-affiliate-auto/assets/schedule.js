// จำนวนคลิป วัน และเวลาโพสต์ของแต่ละชุด. Uses app.js's draft, preset, popup and field helpers.
const dayNames=['จ.','อ.','พ.','พฤ.','ศ.','ส.','อา.'],dayFull=['จันทร์','อังคาร','พุธ','พฤหัสบดี','ศุกร์','เสาร์','อาทิตย์'];
const scheduleDays=s=>s.days||[0,1,2,3,4,5,6];
const daysText=s=>scheduleDays(s).length===7?'ทุกวัน':scheduleDays(s).map(d=>dayNames[d]).join(' ');
const daysField=s=>'<fieldset class="days"><legend>โพสต์วันไหนบ้าง</legend>'+dayNames.map((n,i)=>'<label title="'+dayFull[i]+'"><input type="checkbox" data-day="'+i+'" aria-label="'+dayFull[i]+'" '+(scheduleDays(s).includes(i)?'checked':'')+'><span>'+n+'</span></label>').join('')+'</fieldset>';
function scheduleView(){
 const s=draft.schedule;
 popup('จำนวนคลิปและเวลา','<div class="stack">'+(s.auto?'<p class="modal-notice">ชุดนี้ใช้การเกลี่ยเวลาอัตโนมัติ · จำนวนคลิปและวันมีผล ส่วนเวลาด้านล่างจะใช้เมื่อเปลี่ยนเป็นเวลาที่ตั้งเองในหน้าเริ่มงาน</p>':'')+'<label>เลือก Preset<select id="preset">'+opt('','กำหนดเอง',preset)+state.presets.map(p=>opt(p.id,p.name+' · '+p.times.length+' คลิป',preset)).join('')+'</select></label><div class="line wrap">'+button('newPreset',icon('Bookmark')+' บันทึกเป็น Preset ใหม่')+(preset?button('updatePreset','อัปเดต Preset')+button('deletePreset',icon('Trash2')+' ลบ Preset','bare red'):'')+'</div><div id="presetEdit"></div>'+daysField(s)+'<div class="fields">'+field('คลิปต่อวัน','qty',s.times.length,'number','min="1" max="30" required')+field('ผลิตล่วงหน้า (นาที)','lead',s.lead,'number','min="0" max="1440" required')+'<label>สุ่มเวลา<select id="jitter">'+[0,5,10,15].map(n=>opt(n,n?'± '+n+' นาที':'ปิด',s.jitter)).join('')+'</select></label><label>ลำดับของชุด<select id="priority">'+[['1','ทำก่อน'],['0','ปกติ'],['-1','ทำทีหลัง']].map(([v,l])=>opt(v,l,String(draft.priority||0))).join('')+'</select></label></div>'+button('spread',icon('Clock')+' เกลี่ยเวลาให้ห่างเท่ากันทั้งวัน')+'<div><div class="slot dim"><span>ลำดับ</span><span>เวลาโพสต์ (24 ชม.)</span><span>เริ่มผลิต</span></div><div id="times"></div></div><small>เวลาไทย · ยืนยันจะเปลี่ยนเฉพาะชุดนี้ · อัปเดต Preset จะใช้กับการเลือกครั้งถัดไป</small></div>',footer('saveSchedule','ยืนยัน'));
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
});
