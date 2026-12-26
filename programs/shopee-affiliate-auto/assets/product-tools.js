// The other tabs of หน้าสินค้า Shopee: pasted links, the blacklist and the product history. Loaded by products.js.
// Each tab puts {view, watch, click} in ppPanels. Every rule is applied by the server (features/product_links.py and
// product_tools.py); this file only shows what it answered.
const pt={links:'',linksProblem:'',block:'',what:'product',problem:'',busy:false,report:null,find:'',q:'',row:'',timer:0,
 linksStamp:'',listsStamp:'',usedStamp:'',usedLists:''};
const ptLinks=remote(),ptLists=remote(),ptUsed=remote();
const PT_SHOWN=100,PT_PART_BYTES=150000,PT_PART_LINES=2000;
const ptProblem=text=>text?'<small class="red" role="alert">'+esc(text)+'</small>':'';
const ptAgain=(from,action)=>from.error?problem(from.error,action):'';

// ----- pasted links -----
const ptLinksUrl=()=>'/api/products?kind=links&account='+encodeURIComponent(pp.account);
function ptLine(l){
 return '<li class="'+(l.ok?'':'is-out')+'">'+icon(l.ok?'CircleCheck':'TriangleAlert')+'<div class="grow"><b>'+esc(l.name||l.text)+'</b><small>บรรทัดที่ '+l.line+(l.name?' · '+esc(l.text):'')+'</small>'+
  '<small class="'+(l.ok?'green':'orange')+'">'+esc(l.ok?'เป็นสินค้า Affiliate ราคาและค่าคอมมาจาก Shopee':l.why)+'</small></div></li>';
}
function ptLinksResult(){
 const p=ptLinks.data?.preview;
 if(ptLinks.error)return ptAgain(ptLinks,'ptLinksAgain');
 if(!ptLinks.data||(ptLinks.loading&&p?.account!==pp.account))return skeleton(2);
 if(!p||p.account!==pp.account)return '<section class="block"><p class="product-preview-empty">ยังไม่เคยตรวจลิงก์ด้วยบัญชีนี้ วางลิงก์ด้านบนแล้วกด “ตรวจลิงก์”</p></section>';
 const good=p.lines.filter(l=>l.ok).length;
 return '<section class="block product-results pp-results" aria-live="polite"><div class="pair product-results-head"><div><h3>ผลตรวจลิงก์'+(p.simulated?' <span class="badge purple">จำลอง</span>':'')+'</h3><small>ใช้ได้ '+good+' จาก '+p.lines.length+' ลิงก์ · '+esc(dayTime(p.updatedAt))+'</small></div></div>'+
  '<ol class="pt-lines">'+p.lines.map(ptLine).join('')+'</ol>'+(p.items.length?ppRowsHead+p.items.map(i=>ppItem(i,p)).join(''):'')+'</section>';
}
function ptLinksView(){
 return capNote('search')+capNote('makeLink')+ppSelected()+'<section class="block pt-form" aria-label="วางลิงก์สินค้า"><div class="stack">'+ppAccountPicker()+
  '<label>ลิงก์สินค้า Shopee · บรรทัดละ 1 ลิงก์ ครั้งละไม่เกิน 10 ลิงก์<textarea id="pt-links" rows="5" maxlength="20000" spellcheck="false" placeholder="https://shopee.co.th/ชื่อสินค้า-i.123.456&#10;https://s.shopee.co.th/xxxx ชื่อสินค้า">'+esc(pt.links)+'</textarea></label>'+ptProblem(pt.linksProblem)+
  '<div class="pair pp-run"><small>โปรแกรมหาสินค้านี้ในรายการ Affiliate ของ Shopee ด้วยชื่อ แล้วรับเฉพาะเมื่อร้านและสินค้าตรงกับลิงก์ · ถ้าลิงก์ไม่มีชื่อสินค้า ให้พิมพ์ชื่อต่อท้ายในบรรทัดเดียวกัน</small>'+button('ptCheckLinks',icon('Search')+' ตรวจลิงก์','hot',ppCannotAsk())+'</div></div></section>'+
  ppStatus(['links','link'])+ptLinksResult();
}
ppPanels.links={view:ptLinksView,items:()=>ptLinks.data?.preview?.items||[],
 watch(){
  const latest=state.productPage?.previews?.find(p=>p.account===pp.account&&p.kind==='links'),job=ppJob();
  const stamp=[pp.account,latest?.updatedAt,job?.status,job?.at,ppListsStamp()].join('|');
  if(!pp.account||stamp===pt.linksStamp)return;
  pt.linksStamp=stamp;ptLinks.load(ptLinksUrl());
 },
 async click(action){
  if(action==='ptLinksAgain'){await ptLinks.load(ptLinksUrl());return true}
  if(action!=='ptCheckLinks')return false;
  pt.linksProblem=pt.links.trim()?'':'วางลิงก์สินค้า Shopee ก่อน';
  if(pt.linksProblem){draw();$('#pt-links').focus();return true}
  try{await request({action:'importProducts',account:pp.account,text:pt.links})}
  catch(error){pt.linksProblem=error.message;draw();return true}
  await refresh();notify('กำลังตรวจลิงก์ ผลจะขึ้นด้านล่าง');return true;
 }};

// ----- the blacklist -----
/** Long lists go in parts the server takes in one request; ``from`` keeps the line numbers right. */
function ptParts(text){
 const parts=[],size=s=>new TextEncoder().encode(JSON.stringify(s)).length;
 let lines=[],bytes=0,from=0;
 const close=next=>{if(lines.some(l=>l.trim()))parts.push({from,text:lines.join('\n')});lines=[];bytes=0;from=next};
 text.split(/\r?\n/).forEach((line,n)=>{
  if(lines.length&&(bytes+size(line)>PT_PART_BYTES||lines.length>=PT_PART_LINES))close(n);
  lines.push(line);bytes+=size(line);
 });
 close(0);
 return parts;
}
/** Short links are opened one by one, so an answer may take longer than other actions. */
const ptSend=value=>fetchJSON('/api/action',{method:'POST',headers:{'Content-Type':'application/json','X-App-Token':token},body:JSON.stringify(value)},120000);
async function ptAdd(){
 const parts=ptParts(pt.block),report={added:0,already:0,refused:[],refusedCount:0,queued:0};
 pt.report=null;pt.problem=parts.length?'':'วางลิงก์หรือรายการก่อน';
 if(pt.problem){draw();$('#pt-block').focus();return}
 pt.busy=true;draw();
 try{
  for(const part of parts){
   const got=await ptSend({action:'blockProducts',what:pt.what,text:part.text});
   report.added+=got.added;report.already+=got.already;report.refusedCount+=got.refusedCount;report.queued=got.queued;
   report.refused.push(...got.refused.map(r=>({...r,line:r.line+part.from})));
  }
  if(!report.refusedCount)pt.block='';
 }catch(error){pt.problem=(report.added?'เพิ่มแล้ว '+report.added+' รายการ แล้วหยุด · ':'')+error.message}
 finally{pt.busy=false;pt.report=report.added||report.already||report.refusedCount?report:null;pp.turn++;await refresh()}
}
function ptReport(r){
 if(!r)return '';
 const text=['เพิ่มใหม่ '+r.added+' รายการ',r.already?'มีอยู่แล้ว '+r.already:'',r.refusedCount?'เพิ่มไม่ได้ '+r.refusedCount+' บรรทัด':'',r.queued?'มี '+r.queued+' คลิปในคิวที่ใช้สินค้าในบัญชีดำ หยุดเองได้ที่คิวโพสต์':''].filter(Boolean).join(' · ');
 return '<div class="phone-scanline pp-status '+(r.refusedCount?'is-wait':'')+'" role="status">'+icon(r.refusedCount?'TriangleAlert':'CircleCheck')+'<div><b>'+esc(text)+'</b>'+
  r.refused.slice(0,20).map(l=>'<small>บรรทัดที่ '+l.line+' · '+esc(l.text)+' · '+esc(l.why)+'</small>').join('')+(r.refusedCount>20?'<small>และอีก '+(r.refusedCount-20)+' บรรทัด</small>':'')+'</div></div>';
}
function ptGroup(what,label,none,entries){
 const words=pt.find.toLocaleLowerCase().split(/\s+/).filter(Boolean),found=entries.filter(e=>words.every(w=>((e.name||'')+' '+e.id).toLocaleLowerCase().includes(w)));
 const rows=found.slice(0,PT_SHOWN).map(e=>'<li><div class="grow"><b>'+esc(e.name||(what==='product'?'สินค้าเลขที่ '+e.itemId:'ร้านเลขที่ '+e.shopId))+'</b><small>'+(what==='product'?'ร้าน '+esc(e.shopId)+' · สินค้า '+esc(e.itemId):'ร้านเลขที่ '+esc(e.shopId))+(e.at?' · เพิ่ม '+esc(dayTime(e.at)):'')+'</small></div>'+
  (ppShopeeUrl(e.url)?external(e.url,'ดูสินค้า'):'')+button('ppUnblock:'+what+':'+esc(e.id),icon('Trash2')+' เอาออก','bare')+'</li>').join('');
 return '<section class="block" aria-label="'+label+'"><h3>'+label+' '+entries.length.toLocaleString('th-TH')+'</h3>'+(rows?'<ul class="pt-list">'+rows+'</ul>':'<p class="product-preview-empty">'+(entries.length?'ไม่พบชื่อหรือเลขที่ค้นหา':none)+'</p>')+
  (found.length>PT_SHOWN?'<small>แสดง '+PT_SHOWN+' จาก '+found.length.toLocaleString('th-TH')+' รายการ พิมพ์ชื่อหรือเลขเพื่อค้นหา</small>':'')+'</section>';
}
function ptGroups(){
 const d=ptLists.data;
 if(ptLists.error)return ptAgain(ptLists,'ptListsAgain');
 if(!d)return skeleton(2);
 return ptGroup('product','สินค้าที่ไม่ใช้','ยังไม่มีสินค้าในบัญชีดำ กด “ไม่ใช้อีก” ที่สินค้า หรือวางลิงก์ด้านบน',d.products)+
  ptGroup('shop','ร้านที่ไม่ใช้','ยังไม่มีร้านในบัญชีดำ กด “ไม่ใช้อีก” ที่สินค้า แล้วเลือกทั้งร้าน',d.shops);
}
function ptBlockedView(){
 const any=!!ptLists.data?.text;
 return '<section class="block pt-form" aria-label="เพิ่มเข้าบัญชีดำ"><div class="stack"><p>สินค้าและร้านในบัญชีดำจะไม่ถูกเลือก ทั้งตอนค้นเองและตอนโพสต์อัตโนมัติของทุกชุด</p>'+
  '<label>ลิงก์สินค้า ลิงก์ร้าน หรือรายการที่เคยบันทึกไว้ · บรรทัดละ 1 รายการ<textarea id="pt-block" rows="4" spellcheck="false" placeholder="https://shopee.co.th/product/123/456&#10;https://shopee.co.th/shop/123" '+(pt.busy?'disabled':'')+'>'+esc(pt.block)+'</textarea></label>'+ptProblem(pt.problem)+
  '<div class="pt-tools"><label>เมื่อวางลิงก์สินค้า<select id="pt-what" '+(pt.busy?'disabled':'')+'>'+opt('product','ไม่ใช้เฉพาะสินค้านั้น',pt.what)+opt('shop','ไม่ใช้ทั้งร้านของสินค้านั้น',pt.what)+'</select></label>'+
  button('ptOpenFile',icon('Upload')+' เปิดไฟล์รายการ','',pt.busy)+
  button('ptBlock',pt.busy?'<i class="phone-spin" aria-hidden="true"></i> กำลังเพิ่ม…':icon('Ban')+' เพิ่มเข้าบัญชีดำ','hot',pt.busy)+'</div></div></section>'+ptReport(pt.report)+
  '<div class="tools pt-listtools"><label class="search">'+icon('Search')+'<input id="pt-find" type="search" aria-label="ค้นหาในบัญชีดำ" placeholder="ค้นหาในบัญชีดำ" value="'+esc(pt.find)+'"></label>'+
  button('ptCopyList',icon('Copy')+' คัดลอกรายการ','',!any)+button('ptSaveList',icon('Archive')+' บันทึกเป็นไฟล์','',!any)+'</div><div id="pt-lists" class="pt-lists">'+ptGroups()+'</div>';
}
function ptSaveList(){
 const link=document.createElement('a'),url=URL.createObjectURL(new Blob(['\ufeff'+ptLists.data.text],{type:'text/plain;charset=utf-8'}));
 link.href=url;link.download='shopee-blacklist-'+dayKey(Date.now())+'.txt';link.click();
 setTimeout(()=>URL.revokeObjectURL(url),10000);
 notify('บันทึกไฟล์ '+link.download+' แล้ว เปิดไฟล์นี้ที่เครื่องอื่นเพื่อใช้รายการเดียวกันได้');
}
/** The chooser is not part of the page, so a redraw while it is open does not lose the choice. */
function ptOpenFile(){
 const input=Object.assign(document.createElement('input'),{type:'file',accept:'.txt,text/plain'});
 input.onchange=()=>{if(input.files[0])ptReadFile(input.files[0]).catch(()=>notify('อ่านไฟล์นี้ไม่ได้ ใช้ไฟล์รายการที่บันทึกจากหน้านี้',true))};
 input.click();
}
async function ptReadFile(file){
 if(file.size>2*1024*1024)return notify('ไฟล์ใหญ่เกินไป ใช้ไฟล์รายการที่บันทึกจากหน้านี้',true);
 pt.block=(await file.text()).replace('\ufeff','');pt.problem='';pt.report=null;
 document.activeElement?.blur();draw();
 notify(pt.block.trim()?'อ่านไฟล์แล้ว ตรวจรายการแล้วกด “เพิ่มเข้าบัญชีดำ”':'ไฟล์นี้ไม่มีรายการ',!pt.block.trim());
}
ppPanels.blocked={view:ptBlockedView,
 watch(){
  if(ppListsStamp()===pt.listsStamp)return;
  pt.listsStamp=ppListsStamp();ptLists.load('/api/product-lists');
 },
 async click(action){
  if(action==='ptListsAgain'){await ptLists.load('/api/product-lists');return true}
  if(action==='ptOpenFile'){ptOpenFile();return true}
  if(action==='ptBlock'){await ptAdd();return true}
  if(action==='ptCopyList'){await ppCopy(ptLists.data.text,'คัดลอกบัญชีดำแล้ว วางเก็บไว้หรือวางกลับในช่องด้านบนได้');return true}
  if(action==='ptSaveList'){ptSaveList();return true}
  return false;
 }};

// ----- which product was used, where and with what result -----
const ptUsedUrl=before=>'/api/product-history?'+new URLSearchParams({row:pt.row,q:pt.q,...(before?{before}:{})});
function ptPlace(p){
 const url=p.result==='posted'?safePost(p.kind,p.url):'';
 return '<li>'+destIcon(p.kind)+'<span class="grow"><b class="'+(ppUseTones[p.result]||'dim')+'">'+esc(p.text)+'</b><small>'+esc((destName[p.kind]||'')+' · '+p.name+(p.at?' · '+dayTime(p.at):''))+'</small></span>'+(url?external(url,'เปิดโพสต์'):'')+'</li>';
}
function ptUse(use){
 const page=ppShopeeUrl(use.url);
 return '<article class="block pt-use"><div class="pt-use-head">'+productPreviewImage(use)+'<div class="grow"><b>'+esc(use.name||'สินค้า')+'</b><small>'+esc([use.shop,dayTime(use.at),use.set].filter(Boolean).join(' · '))+'</small>'+
  (use.counts?'':'<small>ไม่นับว่าใช้สินค้าแล้ว เพราะยังไม่มีอะไรถูกส่ง</small>')+(use.blocked?'<small class="orange">'+esc(use.blocked)+'</small>':'')+'</div>'+
  '<div class="line pp-actions">'+(page?external(page,'ดูสินค้า'):'')+(use.blocked||!use.itemId?'':button('ppBlock:task:'+use.id,icon('Ban')+' ไม่ใช้อีก','bare pp-ban'))+'</div></div>'+
  (use.places.length?'<ul class="pt-places">'+use.places.map(ptPlace).join('')+'</ul>':'')+'</article>';
}
function ptRepeatNote(){
 const row=state.rows.find(r=>r.id===pt.row);
 if(!row)return '<p class="pp-note">จำนวนวันที่ห้ามใช้สินค้าซ้ำ ตั้งแยกแต่ละชุดที่ Flow อัตโนมัติ ช่องกฎสินค้า</p>';
 const rules=productRuleDefaults(row),days=n=>n?n+' วัน':'ไม่จำกัด';
 return '<p class="pp-note">ชุดนี้ห้ามใช้สินค้าซ้ำ '+days(rules.repeat)+' · ปลายทางเดิม '+days(rules.repeatDest??rules.repeat)+' '+button('rules:'+row.id,'แก้กฎสินค้า','bare')+'</p>';
}
function ptUsedView(){
 const d=ptUsed.data,wrong=ptAgain(ptUsed,'ptUsedAgain');
 const none=pt.q||pt.row?'<div class="block empty"><p>ไม่พบสินค้าตามที่ค้นหา</p>'+button('ptUsedClear','ล้างตัวกรอง')+'</div>':empty('ยังไม่มีสินค้าที่ใช้แล้ว','เมื่อชุดหรือคิวเลือกสินค้าไปทำคลิป จะเห็นที่นี่ว่าใช้เมื่อไร ลงที่ไหน และได้ผลอย่างไร',button('tab:flow','ไปที่ Flow อัตโนมัติ'));
 return '<div class="tools history-tools"><label class="search">'+icon('Search')+'<input id="pt-q" type="search" maxlength="100" aria-label="ค้นหาชื่อสินค้า ร้าน หรือเลขสินค้า" placeholder="ค้นหาชื่อสินค้า ร้าน หรือเลขสินค้า" value="'+esc(pt.q)+'"></label>'+
  '<select id="pt-row" aria-label="ชุด">'+opt('','ทุกชุด',pt.row)+state.rows.map(r=>opt(r.id,name(r),pt.row)).join('')+'</select></div>'+ptRepeatNote()+wrong+
  (d?d.items.map(ptUse).join('')||(wrong?'':none):wrong?'':skeleton(3))+
  (d?.next?'<div class="center">'+button('ptUsedMore',ptUsed.loading?'กำลังโหลด…':'ดูเพิ่ม','',ptUsed.loading)+'</div>':'');
}
ppPanels.used={view:ptUsedView,find:id=>ptUsed.data?.items.find(u=>u.id===id),
 watch(){
  // Read again when work with a product changed. A long list the person is reading stays as it is.
  const stamp=JSON.stringify([ppListsStamp(),state.tasks.filter(t=>t.product).map(t=>[t.id,t.stage,Object.values(t.legs||{}).map(l=>l.state)])]);
  if(stamp===pt.usedStamp||ptUsed.loading)return;
  const lists=ppListsStamp()!==pt.usedLists;pt.usedStamp=stamp;pt.usedLists=ppListsStamp();
  if(lists||!ptUsed.data||ptUsed.data.items.length<=40)ptUsed.load(ptUsedUrl());
 },
 async click(action){
  if(action==='ptUsedAgain'){await ptUsed.load(ptUsedUrl());return true}
  if(action==='ptUsedClear'){pt.q='';pt.row='';await ptUsed.load(ptUsedUrl());return true}
  if(action==='ptUsedMore'){await ptUsed.load(ptUsedUrl(ptUsed.data.next),(old,got)=>({items:[...old.items,...got.items],next:got.next}));return true}
  return false;
 }};

document.addEventListener('input',event=>{
 const el=event.target;
 if(el.id==='pt-links')pt.links=el.value;
 else if(el.id==='pt-block')pt.block=el.value;
 else if(el.id==='pt-find'){pt.find=el.value;$('#pt-lists').innerHTML=ptGroups()}
 else if(el.id==='pt-q'){pt.q=el.value.trim();clearTimeout(pt.timer);pt.timer=setTimeout(()=>ptUsed.load(ptUsedUrl()),300)}
});
document.addEventListener('change',event=>{
 const el=event.target;
 if(el.id==='pt-what')pt.what=el.value;
 else if(el.id==='pt-row'){pt.row=el.value;ptUsed.load(ptUsedUrl())}
});
if(typeof draw==='function'&&tab==='products')draw();
