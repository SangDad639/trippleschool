// หน้าคลังเทมเพลต: แนวจาก Triple School และเทมเพลตของลูกค้าเอง (features/templates.py, personal_templates.py)
// The form is built from the server's field list, so a field, its limit and its rules live in one place. What is
// being edited is kept in `tc.edit`, not in the page: the page is drawn again every few seconds.
document.head.insertAdjacentHTML('beforeend','<link rel="stylesheet" href="'+document.currentScript.src.replace('templates.js','templates.css')+'">');
icons.LayoutTemplate='<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="18" height="7" x="3" y="3" rx="1"/><rect width="9" height="7" x="3" y="14" rx="1"/><rect width="5" height="7" x="16" y="14" rx="1"/></svg>';
const tcGroups={main:'',picture:'ภาพและวิดีโอ',script:'บทพูด',caption:'แคปชันและข้อห้าม'};
const tcFilters=[['all','ทั้งหมด'],['server','ของ Triple School'],['mine','ของฉัน']];
const tc={data:null,error:'',loading:false,sig:'',catalogSig:'',filter:'all',query:'',done:'',edit:null,product:'',focus:'',pop:'',timer:0,asked:0};
const tcMine=t=>!!t.mine;
const tcRowName=r=>r.name||page(r)?.name||'ชุดที่ '+(state.rows.indexOf(r)+1);
const tcUsers=id=>state.rows.filter(r=>r.designs.includes(id));
const tcDate=s=>new Date(s).toLocaleDateString('th-TH',{day:'numeric',month:'short',year:'2-digit',timeZone:'Asia/Bangkok'});
const tcFind=id=>tc.data?.templates.find(t=>t.id===id);
const tcSame=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const tcDirty=()=>!!tc.edit&&!tcSame(tcFields(),tc.edit.base);
const tcPhoto=src=>/^(data:image\/svg\+xml,|https:\/\/|\/?assets\/|\/api\/template-preview\?)/.test(src||'')?src:'';

// ----- the form's values -----
// Words and hashtags are typed as one text and become lists only when they are sent.
const tcSplit={words:v=>v.split(/[,\n]/),tags:v=>v.split(/[\s,]+/)};
const tcText=(field,value)=>tcSplit[field.kind]?value.join(field.kind==='tags'?' ':', '):value;
function tcDraft(fields){return Object.fromEntries(tc.data.form.map(f=>[f.key,tcText(f,structuredClone(fields[f.key]))]))}
function tcFields(){
 return Object.fromEntries(tc.data.form.map(f=>{
  const value=tc.edit.draft[f.key];
  return [f.key,tcSplit[f.kind]?tcSplit[f.kind](value).map(w=>w.trim()).filter(Boolean):value];
 }));
}
function tcOpen(item,fields=item.fields){
 tc.edit={id:item?.id||'',version:item?.version,name:item?.fields.name||'',draft:tcDraft(fields),errors:{},touched:new Set(),history:item?.history||[],preview:null,saving:false};
 tc.edit.base=tcFields();
 tc.done='';tc.focus='tc-name';draw();scrollTo({top:0});tcAskPreview(0);
}
function tcClose(done='',focus=''){clearTimeout(tc.timer);tc.edit=null;tc.done=done;tc.focus=focus;draw()}

// ----- reading -----
async function tcLoad(){
 tc.loading=true;
 try{tc.data=await fetchJSON('/api/my-templates');tc.error=''}
 catch(error){tc.error=error.message}
 finally{tc.loading=false}
 if(tab==='templates'&&!modal.open&&!document.activeElement?.matches('input,select,textarea'))draw();
}
/** Own templates changed (here or in another window), or the server's list did: read both lists again. */
async function tcReload(){
 await refresh(false);
 try{await loadCatalog()}catch(error){notify(error.message,true)}
 tc.sig=tcSig();tc.catalogSig=tc.sig;
 await tcLoad();
}
const tcSig=()=>(state.myTemplates?.revision??'')+'|'+(state.templateCenter?.releaseId??'');
function tcWatch(){
 const sig=tcSig();
 if(tc.catalogSig!==sig&&!modal.open){
  tc.catalogSig=sig;
  if(state.myTemplates&&catalog.mine&&state.myTemplates.revision!==catalog.mine.revision)loadCatalog().then(changed=>{if(changed&&!modal.open&&!document.activeElement?.matches('input,select,textarea'))draw()}).catch(()=>{});
 }
 if(tab!=='templates')return;
 if(tc.sig!==sig){tc.sig=sig;tcLoad()}
 if($('.tc-side'))$('.tc-side').scrollTop=tc.scroll||0;
 if(!tc.focus)return;
 const el=document.getElementById(tc.focus)||$$('#templatesPage [data-action]').find(b=>b.dataset.action===tc.focus);
 tc.focus='';el?.focus({preventScroll:true});
}

// ----- the list -----
function tcCenter(){
 const c=state.templateCenter;
 if(!c)return '';
 const good=c.state==='ready',off=!cap('syncCatalog').on;
 return '<section class="tc-center '+(good?'':'is-wait')+'" aria-label="คลังของ Triple School">'+icon(good?'CircleCheck':'TriangleAlert')+
  '<div class="grow"><p role="status">'+esc(c.text)+'</p>'+tcNews()+capNote('syncCatalog')+'</div>'+
  button('tcSync',icon('RefreshCw')+' ดึงแนวใหม่','',off||tc.syncing)+'</section>';
}
/** Sets that chose before some server styles existed and do not take new ones by themselves. */
function tcNews(){
 const styles=catalog.templates.filter(t=>t.source==='template-center');
 const waiting=state.rows.filter(r=>!r.autoTemplates&&(r.seenTemplates||[]).length).map(r=>[r,styles.filter(t=>!r.designs.includes(t.id)&&!r.seenTemplates.includes(t.id)).length]).filter(([,n])=>n);
 return waiting.length?'<p class="tc-news">'+waiting.slice(0,3).map(([r,n])=>'ชุด '+esc(tcRowName(r))+' มีแนวใหม่ '+n+' แนวที่ยังไม่ได้ดู').join(' · ')+' '+button('tab:flow','เลือกใน Flow','bare')+'</p>':'';
}
const tcMatches=t=>{
 const words=tc.query.trim().toLowerCase().split(/\s+/).filter(Boolean),text=[t.name,t.scene,t.presenter,t.hook].join(' ').toLowerCase();
 return words.every(w=>text.includes(w));
};
function tcCard(t){
 const mine=tcMine(t),used=tcUsers(t.id),own=mine&&tcFind(t.id),src=tcPhoto(t.preview);
 const tool=(action,name,label,cls='')=>'<button type="button" data-action="'+action+':'+esc(t.id)+'" class="'+cls+'" aria-label="'+esc(label+' · '+t.name)+'" title="'+label+'">'+icon(name)+(cls.includes('tc-icon')?'':' '+label)+'</button>';
 return '<article class="tc-card'+(mine?' is-mine':'')+'"><div class="tc-card-body">'+(src?'<img src="'+esc(src)+'" alt="" width="84" height="84" loading="lazy">':'')+
  '<div class="grow"><span class="tc-badge">'+(mine?'ของฉัน':t.source==='bundled'?'มากับโปรแกรม':'Triple School')+'</span><h4>'+esc(t.name)+'</h4><p>'+esc(t.scene||'')+'</p></div></div>'+
  '<small class="tc-facts">'+(t.lengths?'ใช้กับคลิป '+esc(t.lengths.join(', '))+' วินาที · ':'')+(used.length?'ใช้อยู่ใน '+esc(used.map(tcRowName).join(', ')):'ยังไม่มีชุดไหนใช้')+(own?' · แก้ล่าสุด '+esc(tcDate(own.updatedAt)):'')+'</small>'+
  '<div class="tc-actions">'+(mine?tool('tcEdit','Pencil','แก้ไข')+tool('tcView','Eye','ดูตัวอย่าง')+tool('tcCopy','Copy','คัดลอก','bare tc-icon')+tool('tcExport','Download','ส่งออก','bare tc-icon')+tool('tcDelete','Trash2','ลบ','bare tc-icon red'):
   tool('tcView','Eye','ดูตัวอย่าง')+tool('tcCopy','Copy','คัดลอกเป็นของฉัน'))+'</div></article>';
}
function tcGroup(key,label,list,blank){
 return '<section class="tc-group" aria-label="'+label+'"><h3>'+label+' <small>'+list.length+'</small></h3>'+(list.length?'<div class="tc-grid">'+list.map(tcCard).join('')+'</div>':blank)+'</section>';
}
function tcNoOwn(){
 const problem=tc.data?.error||state.myTemplates?.error;
 if(problem)return '<div class="tc-empty is-error" role="alert"><b>'+esc(problem)+'</b><small>แนวของ Triple School ยังใช้ได้ตามปกติ</small>'+button('tcRetry',icon('RefreshCw')+' ลองอ่านใหม่')+'</div>';
 return '<div class="tc-empty"><b>ยังไม่มีแนวของคุณเอง</b><small>กำหนดฉาก ผู้นำเสนอ คำพูดเปิดคลิป และคำที่ห้ามใช้เองได้ หรือเริ่มจากการคัดลอกแนวของ Triple School</small>'+button('tcNew',icon('Plus')+' สร้างแนวแรก','hot')+'</div>';
}
function tcResults(){
 const found=catalog.templates.filter(tcMatches),mine=found.filter(tcMine),server=found.filter(t=>!tcMine(t));
 const total=catalog.templates.some(tcMine),none='<p class="tc-none">ไม่พบแนวที่ตรงกับคำค้น</p>';
 return (tc.filter!=='server'?tcGroup('mine','ของฉัน',mine,total?none:tcNoOwn()):'')+(tc.filter!=='mine'?tcGroup('server','ของ Triple School',server,none):'');
}
function tcTabs(){
 const count={all:catalog.templates.length,mine:catalog.templates.filter(tcMine).length};
 count.server=count.all-count.mine;
 return tcFilters.map(([k,l])=>'<button type="button" data-action="tcFilter:'+k+'" aria-pressed="'+(tc.filter===k)+'">'+l+' '+count[k]+'</button>').join('');
}
function tcListView(){
 const d=tc.data,ready=!!d&&!d.error;
 const notes=[d?.restored&&'ไฟล์เทมเพลตของคุณเสีย โปรแกรมจึงใช้ชุดสำรองก่อนการแก้ครั้งล่าสุด ตรวจแนวของคุณอีกครั้ง',d?.damaged&&'มี '+d.damaged+' แนวในไฟล์ที่อ่านไม่ได้ จึงไม่แสดง ข้อมูลเดิมยังอยู่ในเครื่อง'].filter(Boolean);
 return '<div class="pair heading account-heading"><div><h1>คลังเทมเพลต</h1><small>แนวคลิปที่ Flow ใช้เขียนบทและสร้างภาพ เลือกใช้ได้ในช่อง “แนวคลิป” ของแต่ละชุด</small></div><div class="line tc-head">'+
   button('tcImport',icon('Upload')+' นำเข้าไฟล์','',!ready)+button('tcExport',icon('Download')+' ส่งออกของฉัน','',!ready||!d.templates.length)+button('tcNew',icon('Plus')+' สร้างแนวใหม่','hot',!ready)+'</div></div>'+
  (tc.done?'<p class="tc-done" role="status">'+icon('CircleCheck')+' '+esc(tc.done)+'</p>':'')+tcCenter()+notes.map(n=>'<p class="phone-fix">'+icon('TriangleAlert')+'<span>'+n+'</span></p>').join('')+
  '<div class="pair flow-tools tc-tools"><label class="search">'+icon('Search')+'<input id="tc-query" type="search" aria-label="ค้นหาแนวคลิป" placeholder="ค้นหาชื่อ ฉาก หรือผู้นำเสนอ" value="'+esc(tc.query)+'"></label><div class="product-result-tabs" role="group" aria-label="กรองแนวคลิป">'+tcTabs()+'</div></div>'+
  (tc.error?'<div class="tc-empty is-error" role="alert"><b>อ่านคลังเทมเพลตไม่ได้</b><small>'+esc(tc.error)+'</small>'+button('tcRetry',icon('RefreshCw')+' ลองใหม่')+'</div>':
   !d?skeleton(3):'<div id="tcResults">'+tcResults()+'</div>');
}

// ----- the editor -----
const tcHalf=['tone','voice','hashtags','forbidden'];
function tcCount(f){
 const v=tc.edit.draft[f.key];
 return tcSplit[f.kind]?tcFields()[f.key].length+'/'+f.limit+' คำ':v.length.toLocaleString('th-TH')+'/'+f.limit.toLocaleString('th-TH');
}
function tcInput(f){
 const id='tc-'+f.key,v=tc.edit.draft[f.key],bad=tc.edit.errors[f.key]||'';
 const attrs='id="'+id+'" data-tc="'+f.key+'" aria-describedby="'+id+'-error" aria-invalid="'+!!bad+'"'+(f.required?' aria-required="true"':'')+' placeholder="'+esc(f.hint)+'"';
 const error='<small class="tc-error" id="'+id+'-error" aria-live="polite">'+esc(bad)+'</small>';
 const head=(tag,extra)=>'<span class="tc-label"><'+tag+(tag==='label'?' for="'+id+'"':' id="'+id+'-label"')+'>'+f.label+(f.required?' <i class="tc-need">ต้องกรอก</i>':'')+'</'+tag+'>'+(extra||'')+'</span>';
 const box='<div class="tc-field'+(tcHalf.includes(f.key)?'':' is-wide')+'"';
 if(f.kind==='lengths')return box+' role="group" aria-labelledby="'+id+'-label" aria-describedby="'+id+'-error">'+head('b')+'<div class="line">'+tc.data.lengths.map((n,i)=>'<label class="rule-check"><input type="checkbox" data-tc-length="'+n+'"'+(i?'':' id="'+id+'"')+(v.includes(n)?' checked':'')+'> '+n+' วินาที</label>').join('')+'</div>'+error+'</div>';
 if(f.kind==='voice')return box+'>'+head('label')+'<select '+attrs+'>'+opt('','AI เลือกให้เข้ากับสินค้า',v)+Object.entries(tc.data.voices).map(([k,l])=>opt(k,l,v)).join('')+'</select>'+error+'</div>';
 const count='<small id="'+id+'-count" class="tc-count">'+tcCount(f)+'</small>';
 return box+'>'+head('label',count)+(f.kind==='text'?'<input type="text" '+attrs+' value="'+esc(v)+'">':'<textarea rows="2" '+attrs+'>'+esc(v)+'</textarea>')+error+'</div>';
}
function tcProducts(){
 const seen=new Set(),tasks=state.tasks.filter(t=>t.product?.name&&!seen.has(t.product.name)&&seen.add(t.product.name)).slice(-10).reverse();
 return opt('','สินค้าตัวอย่าง',tc.product)+(state.selectedProduct?.name?opt('selected','ที่เลือกไว้: '+state.selectedProduct.name,tc.product):'')+tasks.map(t=>opt(t.id,t.product.name,tc.product)).join('');
}
const tcProductPicker=()=>'<label class="tc-product">ลองกับสินค้า<select id="tc-product">'+tcProducts()+'</select></label>';
function tcPreview(p){
 if(!p)return '<p class="tc-none" role="status">กำลังเตรียมตัวอย่าง…</p>';
 if(p.wait)return '<p class="tc-none">'+esc(p.wait)+'</p>';
 const list=items=>'<dl>'+items.map(i=>'<dt>'+esc(i.label)+'</dt><dd>'+esc(i.text)+'</dd>').join('')+'</dl>';
 return p.warnings.map(w=>'<p class="phone-fix">'+icon('TriangleAlert')+'<span>'+esc(w)+'</span></p>').join('')+
  '<div class="tc-both"><section><h4>ตัวอย่างเมื่อใช้กับ '+esc(p.product.name)+'</h4>'+list(p.example)+'</section><section><h4>คำสั่งที่ส่งให้ AI</h4>'+list(p.instructions)+'</section></div>'+
  '<small>ตัวอย่างนี้จัดจากข้อความในแนวเท่านั้น ยังไม่ได้เรียก AI บทจริงจะต่างไปตามสินค้า</small>';
}
function tcHistory(){
 const list=tc.edit.history;
 return list.length?'<details class="tc-history"'+(tc.edit.old?' open':'')+'><summary>'+icon('History')+' รุ่นก่อนหน้า '+list.length+' รุ่น</summary><ul>'+list.map(h=>'<li><span>รุ่น '+h.version+' · '+esc(tcDate(h.at))+' '+at(h.at)+' น.<small class="blockline">'+esc(h.fields.scene.slice(0,90))+'</small></span>'+button('tcOld:'+h.version,'นำมาใส่ในฟอร์ม')+'</li>').join('')+'</ul></details>':'';
}
function tcEditView(){
 const e=tc.edit,used=e.id?tcUsers(e.id):[];
 const groups=Object.entries(tcGroups).map(([key,label])=>'<section class="block tc-set"'+(label?' aria-label="'+label+'"><h3>'+label+'</h3>':'>')+tc.data.form.filter(f=>f.group===key).map(tcInput).join('')+'</section>').join('');
 return '<div class="pair heading account-heading"><div>'+button('tcBack',icon('ArrowLeft')+' กลับไปคลังเทมเพลต','bare tc-back')+'<h1>'+(e.id?'แก้ไขแนว “'+esc(e.name)+'”':'สร้างแนวใหม่')+'</h1>'+
  (e.id?'<small>รุ่น '+e.version+(used.length?' · ใช้อยู่ใน '+esc(used.map(tcRowName).join(', ')):'')+' · งานที่เริ่มเขียนบทแล้วใช้รุ่นเดิมต่อจนจบ</small>':'<small>แนวนี้เก็บในเครื่องนี้เท่านั้น การอัปเดตจาก Server ไม่แก้หรือลบแนวของคุณ</small>')+'</div></div>'+
  '<div class="tc-layout"><div class="tc-form">'+groups+tcHistory()+'</div><aside class="block tc-side" aria-label="ตัวอย่างผลของแนวนี้"><h3>ดูตัวอย่าง</h3>'+tcProductPicker()+'<div id="tcPreview">'+tcPreview(e.preview)+'</div></aside></div>'+
  '<div class="tc-save"><small id="tcSaveNote" role="status">'+tcSaveNote()+'</small><div class="line">'+button('tcBack','ยกเลิก')+(e.id?button('tcSaveNew',icon('Copy')+' บันทึกเป็นแนวใหม่','',e.saving):'')+button('tcSave',e.saving?'กำลังบันทึก…':icon('Check')+' บันทึก','hot',e.saving)+'</div></div>';
}
const tcProblems=()=>Object.values(tc.edit.errors).filter(Boolean).length;
const tcSaveNote=()=>tcProblems()?'<span class="red">มี '+tcProblems()+' ช่องที่ต้องแก้ก่อนบันทึก</span>':tcDirty()?'<span class="orange">มีการแก้ไขที่ยังไม่ได้บันทึก</span>':tc.edit.id?'บันทึกล่าสุดแล้ว':'กรอกอย่างน้อย ชื่อแนว ฉาก และผู้นำเสนอ';
/** Reasons, counters and the note under the form, without drawing the fields again (the cursor stays). */
function tcMark(){
 if(!tc.edit||tab!=='templates')return;
 for(const f of tc.data.form){
  const box=$('#tc-'+f.key),error=$('#tc-'+f.key+'-error'),count=$('#tc-'+f.key+'-count'),bad=tc.edit.errors[f.key]||'';
  if(!box||!error)continue;
  box.setAttribute('aria-invalid',String(!!bad));
  if(error.textContent!==bad)error.textContent=bad;
  if(count)count.textContent=tcCount(f);
 }
 $('#tcSaveNote').innerHTML=tcSaveNote();
}
function tcAskPreview(wait=450){clearTimeout(tc.timer);tc.timer=setTimeout(tcLoadPreview,wait)}
async function tcLoadPreview(){
 const edit=tc.edit,turn=++tc.asked;
 if(!edit)return;
 let found;
 try{
  const p=await request({action:'templatePreview',fields:tcFields(),product:tc.product});
  const named=Object.keys(p.fields||{}).map(k=>tc.data.form.find(f=>f.key===k)?.label).join(', ');
  found=p.ok?p:{wait:'ตัวอย่างจะขึ้นเมื่อช่องเหล่านี้พร้อม: '+named};
  if(turn!==tc.asked||tc.edit!==edit)return;
  // only fields the person already left (or all, after a save was tried) are marked red
  for(const key of edit.touched)edit.errors[key]=p.fields?.[key]||(key==='name'&&edit.taken===edit.draft.name?edit.errors.name:'');
 }catch(error){
  if(turn!==tc.asked||tc.edit!==edit)return;
  found={wait:error.message};
 }
 edit.preview=found;
 const box=$('#tcPreview');
 if(box)box.innerHTML=tcPreview(found);
 tcMark();
}
async function tcSave(asNew){
 const e=tc.edit;
 if(e.saving)return;
 e.saving=true;draw();
 let result;
 try{result=await request({action:'templateSave',fields:tcFields(),...(e.id&&!asNew?{id:e.id,version:e.version}:{})})}
 catch(error){e.saving=false;tc.focus='tcSave';draw();throw error}
 e.saving=false;
 if(!result.ok){
  e.errors={...result.fields};e.taken=result.fields.name?e.draft.name:'';tc.data.form.forEach(f=>e.touched.add(f.key));
  tc.focus='tc-'+tc.data.form.find(f=>result.fields[f.key]).key;draw();
  document.activeElement?.scrollIntoView({block:'center'});
  return notify(result.error,true);
 }
 await tcReload();
 if(tc.filter==='server')tc.filter='mine';
 tcClose('บันทึกแนว “'+result.template.fields.name+'” แล้ว เลือกใช้ได้ในช่อง “แนวคลิป” ของ Flow','tcEdit:'+result.template.id);
}
/** Runs ``next`` now, or asks first when the form has changes that were not saved. */
function tcLeave(next){
 if(!tcDirty())return false;
 tc.next=next;
 popup('ยังไม่ได้บันทึก','<p>การแก้ไขแนวนี้ยังไม่ได้บันทึก ถ้าออกตอนนี้สิ่งที่พิมพ์ไว้จะหายไป</p>',button('tcDiscard','ออกโดยไม่บันทึก','bare red')+button('close','แก้ต่อ','hot'));
 return true;
}

// ----- windows and files -----
async function tcViewPopup(){
 const found=design(tc.pop);
 popup('ตัวอย่าง · '+esc(found?.name||''),tcProductPicker()+'<div id="tcPopup" class="tc-popup" aria-live="polite">'+tcPreview(null)+'</div>',button('close','ปิด'),true);
 await tcFillPopup();
}
async function tcFillPopup(){
 const id=tc.pop,product=tc.product;
 let p;
 try{p=await request({action:'templatePreview',id,product})}catch(error){p={wait:error.message}}
 const box=$('#tcPopup');
 if(box&&modal.open&&tc.pop===id&&tc.product===product)box.innerHTML=tcPreview(p);
}
function tcDeletePopup(id){
 const item=tcFind(id),used=tcUsers(id);
 if(!item)throw Error('ไม่พบเทมเพลตนี้แล้ว');
 const alone=used.filter(r=>r.designs.every(d=>d===id||!design(d)));
 tc.warned=used.map(r=>r.id);
 popup('ลบแนว “'+esc(item.fields.name)+'”','<div class="stack"><p>ลบแล้วกู้คืนไม่ได้ ถ้าอาจใช้อีก ส่งออกเป็นไฟล์เก็บไว้ก่อน</p>'+
  (used.length?'<div class="phone-fix">'+icon('TriangleAlert')+'<span><b>ใช้อยู่ใน '+used.length+' ชุด: '+esc(used.map(tcRowName).join(', '))+'</b><br>'+
   (alone.length?'ชุด '+esc(alone.map(tcRowName).join(', '))+' ไม่มีแนวอื่น จึงจะพักจนกว่าคุณเลือกแนวใหม่':'ชุดเหล่านี้จะใช้แนวอื่นที่เลือกไว้ต่อ')+'</span></div>':'<small>ไม่มีชุดไหนใช้แนวนี้อยู่</small>')+
  '<small>งานที่เริ่มเขียนบทด้วยแนวนี้แล้วทำต่อได้จนจบ</small></div>',button('close','ยกเลิก')+button('tcDeleteNow:'+id,icon('Trash2')+' ลบแนวนี้','danger'));
}
async function tcDownload(id){
 const res=await fetch('/api/my-templates/export'+(id?'?id='+encodeURIComponent(id):''));
 if(!res.ok)throw Error((await res.json()).error||'ส่งออกไม่สำเร็จ');
 const link=document.createElement('a'),name=id?tcFind(id)?.fields.name:'ทั้งหมด';
 link.href=URL.createObjectURL(await res.blob());
 link.download='shopee-templates-'+(name||'').replace(/[\\/:*?"<>|\s]+/g,'-')+'.json';
 link.click();setTimeout(()=>URL.revokeObjectURL(link.href),10000);
 notify('ส่งออกไฟล์แล้ว ดูในโฟลเดอร์ดาวน์โหลด');
}
/** The file field is not part of the page, which may be drawn again while the file window is open. */
function tcPickFile(){
 const input=Object.assign(document.createElement('input'),{type:'file',accept:'.json,application/json'});
 input.addEventListener('change',()=>{if(input.files[0])tcImport(input.files[0]).catch(error=>tcImportFailed(error.message))});
 input.click();
}
function tcImportFailed(reason){popup('นำเข้าไม่สำเร็จ','<div class="stack"><p role="alert">'+esc(reason)+'</p><small>ยังไม่มีอะไรเปลี่ยนแปลงในคลังของคุณ</small></div>',button('close','ปิด')+button('tcImport','เลือกไฟล์อื่น','hot'))}
async function tcImport(file){
 if(file.size>tc.data.importBytes)throw Error('ไฟล์ใหญ่เกิน '+Math.floor(tc.data.importBytes/1024)+' KB');
 const result=await fetchJSON('/api/my-templates/import',{method:'POST',headers:{'Content-Type':'application/json','X-App-Token':token},body:file},30000);
 await tcReload();
 if(tc.filter==='server')tc.filter='mine';
 tc.done='นำเข้าแล้ว '+result.names.length+' แนว: '+result.names.slice(0,5).join(', ')+(result.names.length>5?' และอีก '+(result.names.length-5)+' แนว':'');draw();
}
async function tcSync(){
 tc.syncing=true;draw();
 try{
  const result=await request({action:'syncCatalog'});
  await tcReload();
  const added=result?.added||[],failed=!result?.center?.ok&&!result?.center?.busy;
  tc.done=added.length?'มีแนวใหม่ '+added.length+' แนว: '+added.slice(0,5).join(', '):'';
  notify(failed?(result?.status?.text||'อัปเดตไม่สำเร็จ ใช้แนวเดิมต่อ'):added.length?tc.done:'แนวคลิปเป็นรุ่นล่าสุดแล้ว',failed);
 }finally{tc.syncing=false;draw()}
}

// ----- plugging into the program -----
function templatesView(){
 // The page is drawn again every few seconds: a button that had the focus gets it back in tcWatch().
 const el=document.activeElement;
 tc.scroll=$('.tc-side')?.scrollTop||0;
 if(!tc.focus&&el?.closest?.('#templatesPage'))tc.focus=el.id||el.dataset.action||'';
 return '<div id="templatesPage">'+(tc.edit?tcEditView():tcListView())+'</div>';
}
const tcActions={
 tcFilter(key){tc.filter=key;draw()},
 tcRetry(){tc.error='';tc.data=null;draw();return tcReload()},
 tcSync,
 tcNew(){tcOpen(null,tc.data.blank)},
 tcEdit(id){const item=tcFind(id);if(!item)throw Error('ไม่พบเทมเพลตนี้แล้ว');tcOpen(item)},
 async tcCopy(id){
  const result=await request({action:'templateCopy',id});
  await tcReload();
  tcOpen(tcFind(result.template.id));notify('คัดลอกเป็นแนวของคุณแล้ว แก้ไขต่อได้เลย');
 },
 tcView(id){tc.pop=id;return tcViewPopup()},
 tcExport:id=>tcDownload(id),
 tcImport(){modal.close();tcPickFile()},
 tcDelete:tcDeletePopup,
 async tcDeleteNow(id){
  const name=tcFind(id)?.fields.name||'';
  await request({action:'templateDelete',id,sets:tc.warned});
  modal.close();await tcReload();tc.done='ลบแนว “'+name+'” แล้ว';tc.focus='tcNew';draw();
 },
 tcSave:()=>tcSave(false),
 tcSaveNew:()=>tcSave(true),
 tcOld(version){
  const old=tc.edit.history.find(h=>h.version===Number(version));
  tc.edit.draft=tcDraft(old.fields);tc.edit.errors={};draw();tcAskPreview(0);notify('ใส่ข้อมูลรุ่น '+version+' ในฟอร์มแล้ว กดบันทึกเพื่อใช้');
 },
 tcBack(){const back=tc.edit?.id?'tcEdit:'+tc.edit.id:'tcNew';if(!tcLeave(()=>tcClose('',back)))tcClose('',back)},
 tcDiscard(){const next=tc.next;tc.next=null;tc.edit=null;modal.close();next?.()}
};
async function tcClick(action,key,index,el){
 const to=action==='tab'?key:action==='settings'?'settings':'';
 if(to&&to!=='templates'&&tab==='templates'){
  if(tcLeave(()=>{location.hash=to}))return true;
  tc.edit=null;tc.done='';return false;
 }
 if(!Object.hasOwn(tcActions,action))return false;
 if(el.closest('dialog')===null&&action!=='tcBack')tc.focus=el.dataset.action;
 await tcActions[action](key);
 return true;
}
function tcTyped(el,left){
 const e=tc.edit;
 if(!e)return;
 if(el.dataset.tcLength){
  const n=Number(el.dataset.tcLength),v=e.draft.lengths;
  e.draft.lengths=(el.checked?[...v,n]:v.filter(x=>x!==n)).sort((a,b)=>a-b);e.touched.add('lengths');
 }else{
  e.draft[el.dataset.tc]=el.value;
  if(left)e.touched.add(el.dataset.tc);
 }
 tcMark();tcAskPreview(left?0:450);
}
document.addEventListener('input',event=>{
 const el=event.target;
 if(el.id==='tc-query'){tc.query=el.value;$('#tcResults').innerHTML=tcResults();return}
 if(el.dataset?.tc||el.dataset?.tcLength)tcTyped(el,false);
});
document.addEventListener('change',event=>{
 const el=event.target;
 if(el.id==='tc-product'){tc.product=el.value;return modal.open?tcFillPopup():tcAskPreview(0)}
 if(el.dataset?.tc)tcTyped(el,true);
});
document.addEventListener('toggle',event=>{if(tc.edit&&event.target.matches?.('.tc-history'))tc.edit.old=event.target.open},true);
window.addEventListener('beforeunload',event=>{if(tcDirty())event.preventDefault()});
featureTabs.push({key:'templates',order:4.5,icon:'LayoutTemplate',label:'คลังเทมเพลต',view:templatesView,click:tcClick,watch:tcWatch});
