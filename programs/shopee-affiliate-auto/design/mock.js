'use strict';
/* Simulated server for the design preview. It never leaves this page. */
(()=>{
const catalog={"templates": [{"id": "authentic", "name": "ใช้งานจริง", "preview": "../assets/c0aee3000020.jpg"}, {"id": "review", "name": "ถือสินค้า", "preview": "../assets/c0aee1000004.jpg"}, {"id": "feature-demo", "name": "เดโมสินค้า", "preview": "../assets/c0aee3000030.jpg"}, {"id": "ugc-quick-review", "name": "รีวิวตัดไว", "preview": "../assets/c0aee3000090.jpg"}, {"id": "showroom-host", "name": "พิธีกรหน้าร้าน", "preview": "../assets/c0aee3000060.jpg"}, {"id": "minimal", "name": "มินิมอล", "preview": "../assets/c0aee3000050.jpg"}, {"id": "warehouse", "name": "โกดัง", "preview": "../assets/c0aee3000070.jpg"}, {"id": "product-curation", "name": "คัดของน่าซื้อ", "preview": "../assets/c0aee3000080.jpg"}], "styles": [{"name": "เพื่อนบอกต่อ", "text": "ใครกำลังหา{สินค้า} ลองดูตัวนี้ก่อนนะ"}, {"name": "นำด้วยราคา", "text": "{ราคา} บาท สำหรับ{สินค้า} เช็กราคาล่าสุดที่ร้าน"}, {"name": "ชวนเปรียบเทียบ", "text": "ก่อนเลือก{สินค้า} ลองเทียบรุ่นนี้อีกตัว"}, {"name": "ตั้งคำถาม", "text": "กำลังเล็ง{สินค้า}อยู่หรือเปล่า?"}, {"name": "ชี้เป้าโปร", "text": "ชี้เป้าดีล {สินค้า} กดดูเงื่อนไขโปรที่ร้านเลย"}, {"name": "สั้นตรงประเด็น", "text": "{สินค้า} • {ราคา} บาท"}, {"name": "เล่าเรื่อง", "text": "ตอนจัดลิสต์ของน่าใช้ เจอ{สินค้า} เลยเอามาฝาก"}, {"name": "เช็กลิสต์", "text": "ก่อนสั่ง{สินค้า} เช็กขนาด สี และเงื่อนไขรับประกัน"}, {"name": "ไอเดียของขวัญ", "text": "กำลังเลือกของขวัญอยู่ไหม ลองดู{สินค้า}"}, {"name": "ชวนลงมือ", "text": "เปิดดู{สินค้า} แล้วเลือกแบบที่ชอบที่หน้าร้าน"}]};
const all=catalog.templates.map(t=>t.id),looks=catalog.styles.map(s=>s.name);
const day=(offset,time)=>{const d=new Date(Date.now()+offset*864e5).toLocaleDateString('sv-SE',{timeZone:'Asia/Bangkok'});return d+'T'+time+':00+07:00'};
const img=n=>'../assets/c0aee'+n+'.jpg';
const account=(id,service,name,extra={})=>({id,service,name,connected:true,pages:[],...extra});
const accounts=[account('sp1','sp','ร้านตัวอย่าง A'),account('ai1','ai','Meta AI ตัวอย่าง'),
 account('fb1','fb','Facebook ตัวอย่าง',{pages:[{id:'p1',name:'บ้านน่าอยู่'},{id:'p2',name:'ของขวัญถูกใจ'},{id:'p3',name:'ครัวง่ายๆ'}]}),
 account('yt1','yt','ช่องบ้านน่าอยู่'),account('ph1','ph','มือถือเครื่องที่ 1',{usb:true,unlocked:false,shopee:true})];
const dest=(fb,yt,ph,page='')=>({fb:{on:fb,account:page?'fb1':'',page,link:'comment'},yt:{on:yt,account:yt?'yt1':'',link:'comment'},ph:{on:ph,account:ph?'ph1':''}});
const rules=(terms,extra={})=>({terms,avoid:'',min:99,max:1500,rate:8,payout:0,order:'payout',pick:'top',repeat:30,extra:false,...extra});
const row=(id,value)=>({id,name:'',photo:'',sp:'sp1',ai:'ai1',dest:dest(false,false,false),schedule:{times:['09:00'],lead:60,jitter:0},productRules:null,length:'auto',designs:[...all],styles:[...looks],custom:'',active:false,events:[],...value});
const event=(time,text)=>({at:day(0,time),text});
const rows=[
 row('r1',{name:'ของใช้ในบ้าน',dest:dest(true,true,true,'p1'),schedule:{times:['08:00','11:00','14:00','17:00','20:00'],lead:60,jitter:5},productRules:rules('ของใช้ในบ้าน, กลิ่นหอมในบ้าน'),active:true,
  events:[event('11:06','Shopee Video รอปลดล็อกหน้าจอมือถือ'),event('11:03','YouTube Shorts โพสต์และแปะลิงก์แล้ว'),event('11:02','Facebook Reels โพสต์และแปะลิงก์แล้ว'),event('10:21','สร้างคลิปแล้ว 20 วินาที'),event('10:04','เขียนบทและแคปชัน 3 ช่องทางแล้ว'),event('10:01','เลือกสินค้าและสร้างลิงก์สั้นแล้ว')]}),
 row('r2',{name:'ของขวัญปีใหม่',dest:dest(true,false,false,'p2'),schedule:{times:['12:00','18:00','21:00'],lead:60,jitter:0},productRules:rules('ของขวัญ, ดอกไม้',{extra:true}),length:10,designs:all.slice(0,3),active:true,events:[event('11:20','กำลังสร้างคลิป')]}),
 row('r3',{name:'ครัวง่ายๆ',dest:dest(true,true,false,'p3'),schedule:{times:['10:00','16:00'],lead:60,jitter:0},productRules:rules('แก้วน้ำ, อุปกรณ์ครัว'),length:20,styles:looks.slice(0,1)})];
const done=(note='')=>({state:'done',url:'#',note});
const caps=(a,b,c)=>({fb:a,yt:b,ph:c});
const task=(id,r,at,stage,name,image,legs,extra={})=>({id,row:r,name:'',at,stage,test:false,running:false,config:{},product:name?{name}:null,image,affiliate:name?'s.shopee.co.th/ตัวอย่าง':'',legs,creative:name?{captions:caps('กลิ่นหอมอ่อนๆ ให้ห้องนั่งเล่นน่านั่งขึ้น ดูรายละเอียดได้ที่ลิงก์','ห้องหอมขึ้นด้วยของชิ้นเดียว #ของใช้ในบ้าน','ห้องหอม น่านั่ง กดดูสินค้าในคลิปได้เลย')}:null,...extra});
const tasks=[
 ...[-6,-5,-4,-3,-2,-1].flatMap((d,i)=>Array.from({length:[3,5,4,6,5,7][i]},(_,n)=>task('h'+i+n,'r1',day(d,'09:00'),'done','ก้านไม้หอม','',{fb:done(),yt:done()}))),
 task('t1','r1',day(0,'08:00'),'done','ก้านไม้หอมปรับอากาศ',img('3000020'),{fb:done(),yt:done(),ph:done()}),
 task('t2','r1',day(0,'11:00'),'publish','เครื่องพ่นไอน้ำทรงไข่',img('3000030'),{fb:done(),yt:done(),ph:{state:'hold',note:'ปลดล็อกหน้าจอมือถือ'}}),
 task('t3','r2',day(0,'12:00'),'render','ช่อดอกไม้ประดิษฐ์','',{fb:{state:'wait'}},{running:true}),
 task('t4','r1',day(0,'14:00'),'search','','',{fb:{state:'wait'},yt:{state:'wait'},ph:{state:'wait'}}),
 task('t5','r1',day(0,'17:00'),'search','','',{fb:{state:'wait'},yt:{state:'wait'},ph:{state:'wait'}}),
 task('t6','r3',day(0,'10:00'),'partial','ถ้วยกาแฟทรงดอกไม้',img('3000090'),{fb:done(),yt:{state:'failed',note:'YouTube ยังไม่ยืนยันว่าคลิปขึ้นแล้ว'}})];
const state={rows,accounts,tasks,presets:[['ลงเบา ๆ',['08:00','13:00','19:00']],['มาตรฐาน',['07:00','10:00','13:00','17:00','20:00']],['เน้นขาย',Array.from({length:10},(_,i)=>String(7+i).padStart(2,'0')+':00')]].map(([name,times],i)=>({id:'s'+i,name,times,lead:60,jitter:0})),removedAccounts:[],settings:{template_url:'',thread:''},revision:0};
const audit={matched:true,terms:['ของใช้ในบ้าน','กลิ่นหอมในบ้าน']};
const preview={updatedAt:day(0,'10:01'),items:[
 {name:'เครื่องพ่นไอน้ำทรงไข่ ขนาดเล็ก',price:399,rate:12,payout:47.88,extra:true,relevance:audit,url:'a'},
 {name:'ก้านไม้หอมปรับอากาศ 100 มล.',price:259,rate:15,payout:38.85,extra:false,relevance:audit,url:'b'},
 {name:'กล่องเก็บของพับได้',price:189,rate:9,payout:17.01,extra:false,relevance:audit,url:'c'},
 {name:'กระเป๋าเครื่องสำอาง',price:220,rate:18,payout:39.6,extra:true,relevance:{...audit,matched:false,reason:'เป็นของใช้ส่วนตัว'},url:'d'},
 {name:'โซฟาปรับนอน',price:4990,rate:8,payout:399.2,extra:false,relevance:audit,url:'e'}]};
let serial=1;const codes={};
const find=id=>state.rows.find(r=>r.id===id);
const log=(r,text)=>r.events.unshift({at:new Date().toISOString(),text});
const actions={
 add:()=>{state.rows.push(row('n'+serial++,{sp:'',ai:'',designs:[],styles:[]}))},
 row:p=>Object.assign(find(p.id),structuredClone(p.value)),
 preset:p=>{const v={...p.value,id:p.value.id||'s'+Date.now()};state.presets=state.presets.filter(x=>x.id!==v.id).concat(v)},
 deletePreset:p=>{state.presets=state.presets.filter(x=>x.id!==p.id)},
 challenge:p=>({code:codes[p.id]=String(1000+Math.floor(Math.random()*9000))}),
 delete:p=>{if(codes[p.id]!==p.code)throw Error('รหัสไม่ถูกต้อง');state.rows=state.rows.filter(r=>r.id!==p.id);state.tasks=state.tasks.filter(t=>t.row!==p.id)},
 cancelTask:p=>{const t=state.tasks.find(x=>x.id===p.taskId);t.stage='cancelled';t.running=false;log(find(p.id),'หยุดงานนี้แล้ว')},
 retryLeg:p=>{const t=state.tasks.find(x=>x.id===p.taskId);t.legs[p.dest]={state:'retry'};t.stage='publish'},
 pause:p=>{const r=find(p.id);r.active=false;state.tasks.forEach(t=>{if(t.row===r.id)t.running=false});log(r,'พักงานหลังจบขั้นตอนปัจจุบัน')},
 resume:p=>{log(find(p.id),'ทำงานเดิมต่อ')},
 run:p=>{ready(find(p.id));find(p.id).active=true;log(find(p.id),'ทำงานตามตาราง')},
 test:p=>{const r=find(p.id);ready(r);state.tasks.push({...task('n'+serial++,r.id,new Date().toISOString(),'search','','',Object.fromEntries(['fb','yt','ph'].filter(k=>r.dest[k].on).map(k=>[k,{state:'wait'}]))),test:true,running:true});log(r,'เริ่มทดสอบ 1 ครั้ง')},
 account:p=>{const a=account('a'+serial++,p.service,p.name,{connected:false});state.accounts.push(a);return a},
 connect:p=>{Object.assign(state.accounts.find(a=>a.id===p.id),{connected:true,usb:true,unlocked:true,shopee:true})},
 deleteAccount:p=>{const a=state.accounts.find(x=>x.id===p.id);if(state.rows.some(r=>[r.sp,r.ai,...Object.values(r.dest).map(d=>d.account)].includes(a.id)))throw Error('บัญชีนี้ใช้อยู่ใน Flow กรุณาเปลี่ยนใน Row นั้นก่อนลบ');state.accounts=state.accounts.filter(x=>x!==a);state.removedAccounts.push(a)},
 restoreAccount:p=>{state.accounts.push(state.removedAccounts.find(a=>a.id===p.id));state.removedAccounts=state.removedAccounts.filter(a=>a.id!==p.id)},
 settings:p=>{state.settings=p.value},reloadPages:()=>{},syncCatalog:()=>{}};
function ready(r){
 if(!r.sp||!r.ai)throw Error('เชื่อมบัญชี Shopee และ Meta AI ให้ครบ');
 const on=Object.entries(r.dest).filter(([,d])=>d.on);
 if(!on.length||on.some(([k,d])=>!d.account||(k==='fb'&&!d.page)))throw Error('เลือกปลายทางอย่างน้อย 1 ช่องทางให้ครบ');
 if(!r.productRules||!r.designs.length||!(r.styles.length||r.custom))throw Error('ตั้งกฎสินค้า แนวคลิป และสไตล์ให้ครบ');
}
window.fetch=async(url,options={})=>{
 const reply=(value,status=200)=>new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});
 if(url==='/api/catalog')return reply(catalog);
 if(url==='/api/state')return reply({state,token:'preview'});
 if(url.startsWith('/api/product-preview'))return reply(url.endsWith('=r1')?preview:{items:[],updatedAt:null,message:'ผลคัดสินค้าจะปรากฏเมื่อระบบค้นหาครั้งแรก'});
 if(url==='/api/action'){const p=JSON.parse(options.body);try{return reply(actions[p.action](p)||{ok:true})}catch(e){return reply({error:e.message},400)}}
 return reply({error:'ไม่มีในหน้าตัวอย่าง'},404);
};
})();
