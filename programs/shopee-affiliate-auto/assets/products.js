// หน้าสินค้า Shopee (phase 4). Search with one Shopee account and a set of rules, then make the
// link for one product at a time. The screen sends back only ids the server issued; every name,
// link and reason comes from the server (features/products.py) and goes through esc().
Object.assign(icons,{
 ShoppingBag:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 2 3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4Z"/><path d="M3 6h18"/><path d="M16 10a4 4 0 0 1-8 0"/></svg>',
 Copy:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>'
});
const ppOrders=[['payout','ค่าคอมสูงสุด (฿)'],['rate','ค่าคอมสูงสุด (%)'],['sold','ขายดี'],['low','ราคาต่ำไปสูง'],['high','ราคาสูงไปต่ำ']];
const ppBlank={terms:'',avoid:'',min:null,max:null,rate:0,payout:0,order:'payout',pick:'first',repeat:7,extra:false};
const pp={account:'',rules:{...ppBlank},filter:'pass',preview:null,sig:'',loading:false};
const ppMoney=v=>typeof v==='number'&&Number.isFinite(v)?'฿'+v.toLocaleString('th-TH',{minimumFractionDigits:2,maximumFractionDigits:2}):'—';
const ppAccounts=()=>state.accounts.filter(a=>a.service==='sp');
const ppJob=()=>state.productPage?.jobs?.[pp.account];
const ppRunning=()=>ppJob()?.status==='running';
const ppShopeeUrl=u=>/^https:\/\/shopee\.co\.th\/product\/\d+\/\d+$/.test(u||'')?u:'';
const ppShort=u=>/^https:\/\/s\.shopee\.co\.th\/[A-Za-z0-9_-]+$/.test(u||'')?u:'';
const ppHasClips=()=>featureTabs.some(t=>t.key==='clips');

function ppPickAccount(){
 const list=ppAccounts();
 if(!list.some(a=>a.id===pp.account))pp.account=(list.find(a=>a.connected)||list[0])?.id||'';
}
function ppRulesForm(){
 const r=pp.rules,n=v=>v===null||v===undefined||v===0?'':v;
 const rows=state.rows.filter(row=>row.productRules);
 return '<div class="product-rule-fields product-rule-terms">'+
  field('คำค้น · หลายคำคั่นด้วยจุลภาค','pp-terms',r.terms,'text','maxlength="2000" placeholder="เว้นว่างเพื่อค้นทุกสินค้า"')+
  field('คำที่ไม่ต้องการ','pp-avoid',r.avoid,'text','maxlength="2000" placeholder="เช่น อะไหล่, เครื่องสำอาง"')+'</div>'+
  '<div class="product-rule-fields product-rule-numbers">'+field('ราคาต่ำสุด (฿)','pp-min',n(r.min),'number','min="0" step=".01" placeholder="ไม่จำกัด"')+field('ราคาสูงสุด (฿)','pp-max',n(r.max),'number','min="0" step=".01" placeholder="ไม่จำกัด"')+
  field('คอมขั้นต่ำ (%)','pp-rate',n(r.rate),'number','min="0" max="100" step=".01" placeholder="ไม่จำกัด"')+field('คอมขั้นต่ำ (฿)','pp-payout',n(r.payout),'number','min="0" step=".01" placeholder="ไม่จำกัด"')+'</div>'+
  '<div class="product-rule-fields pp-options"><label>เรียงสินค้าที่ผ่านกฎ<select id="pp-order">'+ppOrders.map(([v,l])=>opt(v,l,r.order)).join('')+'</select></label>'+
  (rows.length?'<label>ใช้กฎจากชุดใน Flow<select id="pp-from">'+opt('','เลือกชุด…','')+rows.map(row=>opt(row.id,name(row),'')).join('')+'</select></label>':'')+'</div>'+
  '<label class="rule-check"><input type="checkbox" id="pp-extra" '+(r.extra?'checked':'')+'> เฉพาะสินค้าค่าคอมพิเศษของ Shopee</label>';
}
function ppReadRules(){
 const num=id=>$(id).value===''?null:Number($(id).value);
 pp.rules={...pp.rules,terms:$('#pp-terms').value.trim(),avoid:$('#pp-avoid').value.trim(),min:num('#pp-min'),max:num('#pp-max'),
  rate:num('#pp-rate')||0,payout:num('#pp-payout')||0,order:$('#pp-order').value,extra:$('#pp-extra').checked};
}
function ppStatus(){
 const job=ppJob();
 if(!job)return '';
 const tone={running:'',done:'',wait:'is-wait',hold:'is-error',error:'is-error'}[job.status]||'';
 const mark=job.status==='running'?'<i class="phone-spin" aria-hidden="true"></i>':icon(job.status==='done'?'CircleCheck':'TriangleAlert');
 return '<div class="phone-scanline pp-status '+tone+'" role="'+(tone==='is-error'?'alert':'status')+'">'+mark+'<div><b>'+esc(job.message||'')+'</b>'+
  (job.status==='hold'?'<small>'+button('tab:input',icon('Plug')+' ไปหน้าเชื่อมต่อบัญชี','bare')+'</small>':'')+'</div></div>';
}
function ppSelected(){
 const s=state.selectedProduct;
 if(!s)return '';
 const link=ppShort(s.affiliate);
 return '<section class="block pp-selected" aria-label="สินค้าที่เลือกไว้ทำคลิป"><div class="pp-selected-body">'+productPreviewImage(s.simulated?{...s,image:''}:s)+
  '<div class="grow"><small>สินค้าที่เลือกไว้ทำคลิป'+(s.simulated?' · <span class="purple">จำลอง</span>':'')+'</small><b>'+esc(s.name)+'</b>'+
  '<small class="'+(s.ready?'green':'orange')+'">'+(s.ready?'มีลิงก์ Affiliate แล้ว · '+esc(link):esc(s.note))+'</small></div>'+
  '<div class="line pp-actions">'+(ppHasClips()?button('tab:clips',icon('Video')+' ไปหน้าทดลองสร้างคลิป','hot'):'')+button('ppClear',icon('X')+' ยกเลิกการเลือก','bare')+'</div></div></section>';
}
function ppItem(item,preview){
 const job=ppJob(),making=job?.status==='running'&&job.kind==='link'&&job.resultId===item.id;
 const sim=preview.simulated,link=ppShort(item.link?.link),page=ppShopeeUrl(item.url);
 const chosen=state.selectedProduct?.resultId===item.id;
 const facts=[item.shop,item.sold?'ขายแล้ว '+Number(item.sold).toLocaleString('th-TH'):'',item.rating?'★ '+item.rating:''].filter(Boolean).map(esc).join(' · ');
 let action='';
 if(!item.reason){
  if(link)action='<div class="pp-link"><code>'+esc(link)+'</code>'+button('ppCopy:'+item.id,icon('Copy')+' คัดลอก','bare')+'</div><small class="'+(item.link.checked==='same'?'green':'orange')+'">'+(item.link.checked==='same'?'เปิดตรงร้านและสินค้านี้แล้ว':'ยังไม่ได้ตรวจปลายทาง · กดสร้างลิงก์อีกครั้งเพื่อตรวจ')+(sim?' · ลิงก์จำลอง':'')+'</small>';
  else if(item.pausedFor>0)action='<small class="red">Shopee ไม่ออกลิงก์ให้สินค้านี้ · พักไว้ 1 วัน</small>';
  action+='<div class="line pp-actions">'+((!link||item.link.checked!=='same')&&!(item.pausedFor>0)?button('ppLink:'+item.id,making?'<i class="phone-spin" aria-hidden="true"></i> กำลังสร้างลิงก์…':icon('Link2')+(link?' ตรวจลิงก์อีกครั้ง':' สร้างลิงก์'),link?'':'hot',ppRunning()||!cap('makeLink').on):'')+
   button('ppSelect:'+item.id,icon(chosen?'CircleCheck':'Video')+(chosen?' เลือกแล้ว':' ใช้ทำคลิป'),chosen?'bare green':'bare',chosen)+'</div>';
 }else action='<small class="product-preview-reason">'+esc(item.reason)+'</small>';
 return '<article class="pp-item'+(item.reason?' is-out':'')+'"><div class="product-preview-name">'+productPreviewImage(sim?{...item,image:''}:item)+
  '<span><b>'+esc(item.name||'สินค้า')+'</b>'+(item.extra?'<small class="orange">ค่าคอมพิเศษ</small>':'')+(facts?'<small>'+facts+'</small>':'')+
  (page?'<a class="pp-open" href="'+esc(page)+'" target="_blank" rel="noopener noreferrer">'+icon('ExternalLink')+' ดูหน้าสินค้า</a>':'')+'</span></div>'+
  '<span class="pp-num">'+ppMoney(item.price)+'</span><span class="pp-num">'+(typeof item.rate==='number'?esc(item.rate)+'%':'—')+'</span><span class="pp-num green">'+ppMoney(item.payout)+'</span>'+
  '<div class="pp-act">'+action+'</div></article>';
}
function ppResults(){
 const p=pp.preview;
 if(pp.loading&&!p)return '<p class="product-preview-empty">กำลังอ่านผลค้นหา…</p>';
 if(!p)return '<p class="product-preview-empty">ยังไม่มีผลค้นหาของบัญชีนี้ ตั้งกฎแล้วกด “ค้นหาสินค้า”</p>';
 const pass=p.items.filter(i=>!i.reason),out=p.items.filter(i=>i.reason),shown=pp.filter==='pass'?pass:out;
 const used=[p.rules.terms?'คำค้น “'+p.rules.terms+'”':'ทุกสินค้า',p.rules.extra?'เฉพาะค่าคอมพิเศษ':''].filter(Boolean).join(' · ');
 const tabs=[['pass','ผ่านกฎ',pass.length],['out','ไม่ผ่าน',out.length]].map(([k,l,c])=>'<button type="button" data-action="ppFilter:'+k+'" aria-pressed="'+(pp.filter===k)+'">'+l+' '+c+'</button>').join('');
 return '<div class="pair product-results-head"><div><h3>ผลค้นหา'+(p.simulated?' <span class="badge purple">จำลอง</span>':'')+'</h3><small>'+esc(used)+' · '+at(p.updatedAt)+' น. · ดูผลไม่นับว่าใช้สินค้าแล้ว</small></div><div class="product-result-tabs">'+tabs+'</div></div>'+
  (shown.length?'<div class="pp-item product-preview-head"><span>สินค้า</span><span>ราคา</span><span>คอม</span><span>รับต่อชิ้น</span><span></span></div>'+shown.map(i=>ppItem(i,p)).join(''):
   '<p class="product-preview-empty">'+(pp.filter==='pass'?'ยังไม่มีสินค้าผ่านกฎ ดูเหตุผลที่แท็บ “ไม่ผ่าน”':'ไม่มีสินค้าที่ถูกตัดออก')+'</p>');
}
function productsView(){
 ppPickAccount();
 const list=ppAccounts(),acc=list.find(a=>a.id===pp.account);
 const blocked=!cap('search').on||!acc?.connected||ppRunning();
 const choose=list.length?'<label>บัญชี Shopee<select id="pp-account">'+list.map(a=>opt(a.id,a.name+(a.email?' · '+a.email:'')+(a.connected?'':' (ยังไม่เชื่อม)'),pp.account)).join('')+'</select></label>':
  '<p class="phone-fix">'+icon('TriangleAlert')+'<span>ยังไม่มีบัญชี Shopee เพิ่มและเข้าสู่ระบบที่หน้าเชื่อมต่อบัญชีก่อน</span></p>'+button('tab:input',icon('Plug')+' ไปหน้าเชื่อมต่อบัญชี','hot');
 return '<div id="productsPage"><div class="pair account-heading"><div><h2>สินค้า Shopee</h2><small>ค้นด้วยบัญชี Shopee และกฎสินค้าแบบเดียวกับ Flow แล้วสร้างลิงก์ Affiliate ทีละสินค้า</small></div></div>'+
  capNote('search')+capNote('makeLink')+ppSelected()+
  '<section class="block pp-form" aria-label="บัญชีและกฎสินค้า"><div class="stack">'+choose+(acc&&!acc.connected?'<small class="orange">บัญชีนี้ยังไม่ได้เชื่อม กดเข้าสู่ระบบที่หน้าเชื่อมต่อบัญชี</small>':'')+ppRulesForm()+
  '<div class="pair pp-run"><small>ค้นไม่เกิน 10 หน้า · เว้น 2 นาทีต่อบัญชี · ใช้ผลเดิมได้ 1 ชั่วโมง · มีคำค้นจะให้ AI ตรวจ 50 รายการแรก</small>'+button('ppSearch',icon('Search')+' ค้นหาสินค้า','hot',blocked)+'</div></div></section>'+
  ppStatus()+'<section class="block product-results pp-results" id="ppResults" aria-live="polite">'+ppResults()+'</section></div>';
}
function ppRedrawResults(){const box=$('#ppResults');if(box)box.innerHTML=ppResults()}
async function ppLoad(){
 const account=pp.account;
 pp.loading=true;
 try{
  const res=await fetch('/api/products?account='+encodeURIComponent(account)),data=await res.json();
  if(!res.ok)throw Error(data.error||'อ่านผลค้นหาไม่ได้');
  if(account===pp.account)pp.preview=data.preview;
 }catch(error){notify(error.message,true)}
 finally{pp.loading=false;if(tab==='products')ppRedrawResults()}
}
function ppWatch(){
 if(tab!=='products')return;
 ppPickAccount();
 const latest=state.productPage?.previews?.find(p=>p.account===pp.account),job=ppJob();
 const sig=[pp.account,latest?.key,latest?.updatedAt,job?.status,job?.at].join('|');
 if(sig!==pp.sig){pp.sig=sig;ppLoad()}
}
async function ppCopy(text){
 try{await navigator.clipboard.writeText(text);notify('คัดลอกลิงก์แล้ว')}
 catch{notify('คัดลอกไม่ได้ เลือกข้อความลิงก์แล้วกด Ctrl+C',true)}
}
async function ppClick(action,key){
 if(action==='ppFilter'){pp.filter=key;ppRedrawResults();return true}
 if(action==='ppSearch'){ppReadRules();await request({action:'productPreview',account:pp.account,rules:pp.rules});await refresh();notify('เริ่มค้นหาแล้ว ผลจะขึ้นด้านล่าง');return true}
 if(action==='ppLink'){await request({action:'createLink',resultId:key});await refresh();notify('กำลังสร้างลิงก์ รอสักครู่');return true}
 if(action==='ppCopy'){const item=pp.preview?.items.find(i=>i.id===key),link=ppShort(item?.link?.link);if(link)await ppCopy(link);return true}
 if(action==='ppSelect'){await request({action:'selectProduct',resultId:key});await refresh();notify(ppHasClips()?'เลือกสินค้าแล้ว ไปหน้าทดลองสร้างคลิปได้เลย':'เลือกสินค้าแล้ว');return true}
 if(action==='ppClear'){await request({action:'clearProduct'});await refresh();return true}
 return false;
}
document.addEventListener('input',event=>{if(event.target.closest?.('#productsPage .pp-form')&&event.target.id!=='pp-account'&&event.target.id!=='pp-from')ppReadRules()});
document.addEventListener('change',event=>{
 const el=event.target;
 if(el.id==='pp-account'){pp.account=el.value;pp.preview=null;pp.sig='';draw();return}
 if(el.id==='pp-from'){const row=state.rows.find(r=>r.id===el.value);if(row){pp.rules={...ppBlank,...row.productRules};draw()}return}
 if(el.closest?.('#productsPage .pp-form'))ppReadRules();
});
featureTabs.push({key:'products',order:3,icon:'ShoppingBag',label:'สินค้า Shopee',view:productsView,click:ppClick,watch:ppWatch});
