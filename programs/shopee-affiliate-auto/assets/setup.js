// หน้าเริ่มต้นใช้งาน and the check before a set starts. The server decides what is ready (readiness.py); this page
// only shows it and opens the right place to fix each point.
const setupData=remote(),preflightData={};
let setupSeen=0;
function checkRow(x,compact){
 const [i,tone]=x.ok===true?['CircleCheck','green']:x.ok===null?['CircleDashed','dim']:x.must?['CircleX','red']:['TriangleAlert','orange'];
 return '<li class="check-row">'+'<span class="'+tone+'">'+icon(i)+'</span><span class="grow"><b>'+esc(x.title)+'</b>'+(x.text?'<small class="blockline">'+esc(x.text)+'</small>':'')+'</span>'+
  (x.fix&&x.ok!==true?button(x.fix.action,esc(x.fix.label),x.must&&x.ok===false&&!compact?'hot':''):'')+'</li>';
}
const checkList=(items,compact)=>'<ul class="check-list">'+items.map(x=>checkRow(x,compact)).join('')+'</ul>';
function setupSteps(d){
 const done=list=>list.filter(x=>x.must).every(x=>x.ok!==false);
 return [
  ['เตรียมคอมพิวเตอร์','โปรแกรมที่ต้องมีในเครื่องนี้',d.computer,done(d.computer)],
  ['เชื่อมบัญชีหลัก','ใช้หาสินค้า สร้างลิงก์ และสร้างคลิป',d.accounts,done(d.accounts)],
  ['เลือกที่จะโพสต์','เชื่อมอย่างน้อย 1 ช่องทาง เพิ่มทีหลังได้',d.targets,done(d.targets)],
  ['ตั้งชุดแรก','เลือกสินค้า แนวคลิป เวลา และปลายทาง แล้วกด Play',d.flow,done(d.flow)]
 ];
}
function setupView(){
 const top=title('เริ่มต้นใช้งาน','ทำตามทีละข้อจากบนลงล่าง โปรแกรมตรวจให้ว่าข้อไหนพร้อมแล้ว',button('setupAgain',icon('RefreshCw')+' ตรวจใหม่','',setupData.loading));
 if(!setupData.data)return top+(setupData.error?problem(setupData.error,'setupAgain'):skeleton(4));
 const steps=setupSteps(setupData.data),ready=steps.filter(s=>s[3]).length,now=steps.findIndex(s=>!s[3]);
 return top+(setupData.error?problem(setupData.error,'setupAgain'):'')+
  '<div class="setup-progress" role="status"><progress max="'+steps.length+'" value="'+ready+'" aria-label="ความคืบหน้า"></progress><span>'+(ready===steps.length?'พร้อมใช้งานแล้ว':'เสร็จ '+ready+' จาก '+steps.length+' ข้อ')+'</span></div>'+
  steps.map(([name,hint,items,ok],i)=>'<details class="block setup-step'+(ok?' is-done':'')+'" '+(i===now||(now<0&&i===steps.length-1)?'open':'')+'><summary><span class="step-number">'+(ok?icon('Check'):i+1)+'</span><span class="grow"><b>'+name+'</b><small class="blockline">'+hint+'</small></span>'+icon('ChevronDown')+'</summary>'+checkList(items)+'</details>').join('')+
  (now<0?'<div class="block pair"><div><b>ตั้งค่าครบแล้ว</b><small class="blockline">ลองทำคลิป 1 ครั้งก่อนเปิดตาราง จะได้เห็นคลิปและแคปชันจริงโดยไม่โพสต์</small></div>'+button('tab:flow','ไปที่ Flow อัตโนมัติ','hot')+'</div>':'');
}
/** The same check for one set, shown in the start window. */
function preflightHtml(rowId){
 const p=preflightData[rowId];
 if(!p)return '<div id="preflight" class="preflight" aria-live="polite">'+icon('CircleDashed')+' กำลังตรวจความพร้อม…</div>';
 if(p.error)return '<div id="preflight" class="preflight orange">'+icon('TriangleAlert')+' ตรวจความพร้อมไม่สำเร็จ · '+esc(p.error)+'</div>';
 const bad=p.items.filter(x=>x.ok===false),stop=bad.filter(x=>x.must);
 if(!bad.length)return '<div id="preflight" class="preflight green">'+icon('CircleCheck')+' พร้อมเริ่ม'+(p.unknown?' · '+p.unknown+' ข้อจะตรวจอีกครั้งก่อนใช้':'')+'</div>';
 return '<details id="preflight" class="preflight" '+(stop.length?'open':'')+'><summary class="'+(stop.length?'red':'orange')+'">'+icon('TriangleAlert')+' '+(stop.length?'ยังขาด '+stop.length+' ข้อก่อนเริ่มโพสต์':'เริ่มได้ · มี '+bad.length+' ข้อที่ควรรู้')+'</summary>'+checkList(bad,true)+'</details>';
}
async function preflightLoad(rowId){
 delete preflightData[rowId];
 try{preflightData[rowId]=await fetchJSON('/api/preflight?row='+encodeURIComponent(rowId),{},30000)}catch(error){preflightData[rowId]={error:error.message}}
 const place=$('#preflight');if(place&&current?.id===rowId)place.outerHTML=preflightHtml(rowId);
}
featureTabs.push({key:'setup',order:.5,icon:'Rocket',label:'เริ่มต้นใช้งาน',view:setupView,
 watch(){if(tab==='setup'&&!setupData.loading&&Date.now()-Math.max(setupData.at,setupSeen)>8000){setupSeen=Date.now();setupData.load('/api/setup')}},
 async click(action){if(action!=='setupAgain')return false;await setupData.load('/api/setup?fresh=1');return true}});
