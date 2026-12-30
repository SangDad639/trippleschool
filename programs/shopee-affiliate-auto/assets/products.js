// หน้าสินค้า Shopee (phase 4). Search with one Shopee account and a set of rules, then make the
// link for one product at a time. The screen sends back only ids the server issued; every name,
// link and reason comes from the server (features/products.py) and goes through esc().
// First part: the product rules, shared with the rules popup of a set (rulesView in app.js).
// The other tabs of the page (pasted links, blacklist, history) are in product-tools.js, loaded at the end.
Object.assign(icons,{
 Ban:lucide('ban','<circle cx="12" cy="12" r="10"/><path d="m4.9 4.9 14.2 14.2"/>'),
 ShoppingBag:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 2 3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4Z"/><path d="M3 6h18"/><path d="M16 10a4 4 0 0 1-8 0"/></svg>',
 Copy:'<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>'
});
const ppOrders=[['payout','ค่าคอมสูงสุด (฿)'],['rate','ค่าคอมสูงสุด (%)'],['sold','ขายดี'],['rating','คะแนนรีวิวสูงสุด'],['balanced','สมดุล (คะแนนรวม)'],['low','ราคาต่ำไปสูง'],['high','ราคาสูงไปต่ำ']];
// Rules added later (LATER in product_rules.py). Not set means no filter, so older saved rules work as before.
const ppLater={soldMin:0,ratingMin:0,inStock:false,categories:[],repeatDest:null};
const ppBlank={terms:'',avoid:'',min:null,max:null,rate:0,payout:0,order:'payout',pick:'first',repeat:7,extra:false,...ppLater};
const pp={account:'',rules:{...ppBlank},section:'find',filter:'pass',rule:'',preview:null,sig:'',loading:false,error:'',turn:0,loads:0,ask:null};
const ppPanels={};

// ----- the rules: fields, checks, and the same judgement as product_judge.py -----
const ppNumber=v=>typeof v==='number'&&Number.isFinite(v);
const ppSeen={};        // category number -> {name, count, example}, from every result looked at so far
function ppLearn(items){
 const fresh={};
 for(const i of items||[])if(/^[1-9]\d{0,11}$/.test(i.categoryId||'')){
  const c=fresh[i.categoryId]||={name:i.categoryName||'',count:0,example:i.name||''};c.count++;
 }
 Object.assign(ppSeen,fresh);
}
const ppCategoryName=id=>state.productPage?.categoryNames?.[id]||ppSeen[id]?.name||'หมวด '+id;
/** The categories to choose from. Shopee gives only a number with each product, so a nameless one shows an example. */
function ppCategoryChips(chosen){
 const names=state.productPage?.categoryNames||{},ids=[...new Set([...Object.keys(names),...chosen,...Object.keys(ppSeen).sort((a,b)=>ppSeen[b].count-ppSeen[a].count||a-b)])];
 return ids.map(id=>'<label class="pp-cat"><input type="checkbox" data-category="'+esc(id)+'" '+(chosen.includes(id)?'checked':'')+'><span>'+esc(ppCategoryName(id))+
  (!names[id]&&ppSeen[id]?.example?'<small>เช่น '+esc(ppSeen[id].example.slice(0,40))+'</small>':'')+'</span></label>').join('');
}
/** The rules added later. ids start with ``p``; ``more`` adds fields to the number row, ``note`` explains them. */
function ppMoreFields(p,r,more='',note=''){
 const n=v=>v||'';
 return '<div class="product-rule-fields product-rule-numbers">'+field('ขายแล้วขั้นต่ำ (ชิ้น)',p+'sold',n(r.soldMin),'number','min="0" step="1" placeholder="ไม่จำกัด"')+
  field('คะแนนรีวิวขั้นต่ำ (0–5)',p+'rating',n(r.ratingMin),'number','min="0" max="5" step=".1" placeholder="ไม่จำกัด"')+more+'</div>'+note+
  '<fieldset class="pp-cats"><legend>หมวดสินค้า · ไม่เลือกคือทุกหมวด</legend><div id="'+p+'cats">'+ppCategoryChips(r.categories||[])+'</div><small>Shopee บอกหมวดเป็นตัวเลขมากับสินค้า หมวดอื่นจะขึ้นให้เลือกหลังค้นหา</small></fieldset>';
}
const ppStockField=(p,r)=>'<label class="rule-check"><input type="checkbox" id="'+p+'stock" '+(r.inStock?'checked':'')+'><span>ต้องยืนยันได้ว่ามีสต็อก<small>สินค้าหมดถูกตัดออกเสมอ เลือกข้อนี้เพื่อตัดสินค้าที่ Shopee ไม่บอกสต็อกด้วย</small></span></label>';
const ppOrderNotes={
 rating:'คะแนนรีวิวเท่ากัน ดูค่าคอมเป็นบาทก่อน · สินค้าที่ยังไม่มีรีวิวอยู่ท้ายสุด',
 balanced:'คะแนนเต็ม 100 = ค่าคอมเป็นบาท 40 + ยอดขาย 30 + คะแนนรีวิว 20 + ค่าคอมเป็น % 10 · แต่ละส่วนคิดจากว่าชนะสินค้าอื่นที่ผ่านกฎกี่เปอร์เซ็นต์ (เท่ากันนับครึ่ง) ค้นได้รายการเดิมก็ได้ลำดับเดิม'
};
const ppOrderNote=order=>ppOrderNotes[order]||'';
function ppReadMore(p){
 return {soldMin:Number($(p+'sold').value)||0,ratingMin:Number($(p+'rating').value)||0,inStock:$(p+'stock').checked,
  categories:$$(p+'cats [data-category]:checked').map(el=>el.dataset.category).sort()};
}
/** What is wrong with one field, in words a person can act on. */
function ppInvalid(el){
 const v=el.validity,label=el.closest('label')?.firstChild?.textContent.trim()||'ช่องนี้';
 if(v.valid)return '';
 if(v.customError)return el.validationMessage;
 return label+' '+(v.badInput?'ใส่เป็นตัวเลขเท่านั้น':v.valueMissing?'ต้องใส่ตัวเลข':v.rangeUnderflow?'ต้องไม่น้อยกว่า '+el.min:v.rangeOverflow?'ต้องไม่เกิน '+el.max:
  v.stepMismatch?(el.step==='1'?'ต้องเป็นจำนวนเต็ม':'ใส่ทศนิยมได้ไม่เกิน '+(el.step.length-1)+' ตำแหน่ง'):'ไม่ถูกต้อง');
}
/** Marks the fields that do not fit together, then ``{el, text}`` of the first one that is wrong, or null. */
function ppFormProblem(form,p){
 const terms=$(p+'terms'),min=$(p+'min'),max=$(p+'max'),words=[...new Set(ppWords(terms.value))];
 terms.setCustomValidity(words.length>8||words.some(w=>Array.from(w).length>160)?'ใส่คำค้นได้ไม่เกิน 8 คำ คำละไม่เกิน 160 ตัวอักษร':'');
 max.setCustomValidity(min.value!==''&&max.value!==''&&Number(min.value)>Number(max.value)?'ราคาสูงสุดต้องไม่น้อยกว่าราคาต่ำสุด':'');
 const cats=$$(p+'cats [data-category]'),over=cats.filter(el=>el.checked).length>10;
 cats.forEach(el=>el.setCustomValidity(over&&el.checked?'เลือกหมวดสินค้าได้ไม่เกิน 10 หมวด':''));
 const el=$$(form+' input,'+form+' select').find(x=>!x.validity.valid);
 return el?{el,text:ppInvalid(el)}:null;
}
const ppWords=text=>text.replaceAll('，',',').split(',').map(w=>w.trim()).filter(Boolean);
function ppTooSoon(item,rules){
 const days=[['repeatSet','ชุดนี้',item.daysInSet,rules.repeat],['repeatDest','ปลายทางเดียวกัน',item.daysThere,rules.repeatDest??rules.repeat]];
 const old=!('daysInSet' in item)&&!('daysThere' in item);      // saved before the two were told apart
 for(const [code,place,used,limit] of old?[['repeatSet','ชุดนี้',item.daysSinceLastUse,rules.repeat]]:days)
  if(ppNumber(used)&&used<limit)return [code,place+'ใช้ไปแล้ว'+(used>=1?'เมื่อ '+Math.floor(used)+' วันก่อน':'วันนี้')+' · ห้ามซ้ำ '+limit+' วัน'];
 return old&&!ppNumber(item.daysSinceLastUse)&&rules.repeat>0&&/ซ้ำ|เคยใช้|recent|repeat|duplicate/i.test(String(item.reason||''))?['repeatSet',item.reason]:null;
}
function ppByCommission(item,rules){
 const rate=item.rate,payout=item.payoutMin??item.payout_min??item.payout;
 if(!ppNumber(rate)||rate<=0)return ['notAffiliate',ppNumber(rate)?'ค่าคอม 0% ไม่ใช่สินค้า Affiliate':'ไม่มีข้อมูลค่าคอม'];
 if(rules.extra&&!item.extra)return ['extra','ไม่ใช่สินค้าค่าคอมพิเศษ'];
 if(rate<rules.rate)return ['rate','ค่าคอมต่ำกว่า '+rules.rate+'%'];
 if(!ppNumber(payout))return ['notAffiliate','ยังยืนยันค่าคอมเป็นบาทไม่ได้'];
 return payout<rules.payout?['payout','รับเพียง '+ppMoney(payout)]:null;
}
function ppByPopularity(item,rules){
 const sold=item.sold||0,cats=rules.categories||[];
 if(rules.soldMin&&sold<rules.soldMin)return ['sold','ขายแล้ว '+sold.toLocaleString('th-TH')+' ชิ้น ต่ำกว่าที่กำหนด'];
 if(rules.ratingMin&&!(item.rating>=rules.ratingMin))return ['rating',item.rating?'คะแนนรีวิว '+item.rating+' ต่ำกว่าที่กำหนด':'ยังไม่มีคะแนนรีวิว'];
 if(cats.length&&!cats.includes(item.categoryId))return ['category',item.categoryId?'อยู่นอกหมวดที่เลือก':'Shopee ไม่บอกหมวดของสินค้านี้'];
 if(item.stock===0)return ['stock','สินค้าหมด'];
 return rules.inStock&&!(item.stock>0)?['stock','Shopee ไม่บอกจำนวนสต็อก']:null;
}
function ppByTerms(item,rules){
 const topics=ppWords(rules.terms),audit=item.relevance,same=v=>JSON.stringify([...new Set(v)].sort());
 if(!topics.length)return null;
 if(!audit||!Array.isArray(audit.terms))return ['unchecked','ยังไม่ได้ตรวจว่าสินค้าตรงกับคำค้น'];
 if(same(audit.terms)!==same(topics))return ['unchecked','รอตรวจความเกี่ยวข้องตามคำค้นใหม่'];
 return audit.matched===true?null:['terms','ไม่ตรงคำค้น · '+(audit.reason||'ยังยืนยันความเกี่ยวข้องไม่ได้')];
}
function ppByProduct(item,rules){
 const low=item.priceMin??item.price_min??item.price,high=item.priceMax??item.price_max??item.price,title=String(item.name||'').toLocaleLowerCase();
 if(ppWords(rules.avoid.toLocaleLowerCase()).some(w=>title.includes(w)))return ['avoid','มีคำที่ไม่ต้องการ'];
 if(!ppNumber(low)||!ppNumber(high))return ['noPrice','ยังยืนยันราคาสินค้าไม่ได้'];
 if(rules.min!==null&&low<rules.min)return ['min','ราคาต่ำกว่าที่กำหนด'];
 return rules.max!==null&&high>rules.max?['max','ราคาสูงกว่าที่กำหนด']:null;
}
/** ``[rule, why]`` for a saved result under the rules being edited; ``['','']`` passes. The queue decides again itself
    (product_judge.py); this only shows beforehand what the new rules would do. */
function ppVerdict(item,rules,blocked=()=>null){
 const fixed=item.immutableReason&&!item.immutableReason.startsWith('ไม่ตรงคำค้น')?[item.immutableRule||item.rule||'other',item.immutableReason]:null;
 const when=codes=>fixed&&codes.includes(fixed[0])?fixed:null;
 return blocked(item)||(['blockedProduct','blockedShop'].includes(item.rule)?['recheck','เอาออกจากบัญชีดำแล้ว รอค้นหาใหม่']:null)||
  when(['held','link'])||ppTooSoon(item,rules)||when(['incomplete'])||ppByProduct(item,rules)||ppByCommission(item,rules)||ppByPopularity(item,rules)||fixed||ppByTerms(item,rules)||['',''];
}
/** ``check(item)`` over the lists of GET /api/product-lists, like Blacklist.checker(). */
function ppBlockedBy(lists){
 const products=new Set(lists.products.map(p=>p.id)),shops=new Set(lists.shops.map(s=>s.id));
 return item=>products.has(item.shopId+'/'+item.itemId)?['blockedProduct','สินค้านี้อยู่ในบัญชีดำ']:shops.has(String(item.shopId))?['blockedShop','ร้านนี้อยู่ในบัญชีดำ']:null;
}
/** Points for "balanced", the same sum as product_judge.scores. */
function ppScores(items){
 const beaten=key=>{const all=items.map(i=>i[key]||0);return all.map(v=>all.length>1?50*(2*all.filter(o=>o<v).length+all.filter(o=>o===v).length-1)/(all.length-1):100)};
 const parts=[['payout',40],['sold',30],['rating',20],['rate',10]].map(([key,weight])=>[beaten(key),weight]);
 return items.map((_,n)=>Math.floor(parts.reduce((sum,[share,weight])=>sum+share[n]*weight/100,0)*10+.5)/10);
}
/** Best first, in the order the queue takes them. "balanced" adds ``score``. */
function ppRank(items,order){
 const key={payout:'payout',rate:'rate',sold:'sold',rating:'rating',low:'price',high:'price'}[order],up=order==='low'?1:-1;
 const last=(a,b)=>(b.payout||0)-(a.payout||0)||(a.url<b.url?-1:a.url>b.url?1:0);
 if(!key){const points=ppScores(items);return items.map((item,n)=>({...item,score:points[n]})).sort((a,b)=>b.score-a.score||last(a,b))}
 return [...items].sort((a,b)=>Number(a[key]==null)-Number(b[key]==null)||((a[key]||0)-(b[key]||0))*up||last(a,b));
}
const ppRuleLabel=code=>state.productPage?.ruleLabels?.[code]||{unchecked:'รอ AI ตรวจคำค้นในรอบถัดไป'}[code]||'เหตุผลอื่น';
/** How many products each rule left out, the most first (product_judge.removed). */
function ppRemoved(items,codeOf){
 const place=Object.keys(state.productPage?.ruleLabels||{}),counts={};
 for(const code of items.map(codeOf).filter(Boolean))counts[code]=(counts[code]||0)+1;
 return Object.entries(counts).map(([code,count])=>({code,count,label:ppRuleLabel(code)})).sort((a,b)=>b.count-a.count||place.indexOf(a.code)-place.indexOf(b.code));
}
/** The rules a saved result was found with, in one line. */
function ppRuleText(r){
 const price=r.min!==null&&r.max!==null?'ราคา ฿'+r.min+'–'+r.max:r.min!==null?'ราคา ฿'+r.min+' ขึ้นไป':r.max!==null?'ราคาไม่เกิน ฿'+r.max:'';
 return [r.terms?'คำค้น “'+r.terms+'”':'ทุกสินค้า',r.avoid?'ไม่เอา “'+r.avoid+'”':'',price,r.rate?'คอม '+r.rate+'% ขึ้นไป':'',r.payout?'รับ ฿'+r.payout+' ขึ้นไป':'',
  r.soldMin?'ขายแล้ว '+r.soldMin.toLocaleString('th-TH')+' ชิ้นขึ้นไป':'',r.ratingMin?'★ '+r.ratingMin+' ขึ้นไป':'',(r.categories||[]).map(ppCategoryName).join(' / '),
  r.inStock?'ยืนยันสต็อก':'',r.extra?'เฉพาะค่าคอมพิเศษ':'','เรียงตาม'+(ppOrders.find(o=>o[0]===r.order)?.[1]||'')].filter(Boolean).join(' · ');
}

// ----- the page -----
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
  ppMoreFields('pp-',r,'<label>เรียงสินค้าที่ผ่านกฎ<select id="pp-order">'+ppOrders.map(([v,l])=>opt(v,l,r.order)).join('')+'</select></label>'+
   (rows.length?'<label>ใช้กฎจากชุดใน Flow<select id="pp-from">'+opt('','เลือกชุด…','')+rows.map(row=>opt(row.id,name(row),'')).join('')+'</select></label>':''),
   '<small id="pp-orderNote" class="pp-note" '+(ppOrderNote(r.order)?'':'hidden')+'>'+ppOrderNote(r.order)+'</small>')+
  '<div class="pp-checks"><label class="rule-check"><input type="checkbox" id="pp-extra" '+(r.extra?'checked':'')+'> เฉพาะสินค้าค่าคอมพิเศษของ Shopee</label>'+ppStockField('pp-',r)+'</div>'+
  '<small id="pp-problem" role="alert" class="red" hidden></small>';
}
function ppReadRules(){
 const num=id=>$(id).value===''?null:Number($(id).value);
 pp.rules={...pp.rules,terms:$('#pp-terms').value.trim(),avoid:$('#pp-avoid').value.trim(),min:num('#pp-min'),max:num('#pp-max'),
  rate:num('#pp-rate')||0,payout:num('#pp-payout')||0,order:$('#pp-order').value,extra:$('#pp-extra').checked,...ppReadMore('#pp-')};
}
/** Say what is wrong with the rules typed so far. True when they can be used. */
function ppCheckRules(focus=false){
 const wrong=ppFormProblem('.pp-form','#pp-'),line=$('#pp-problem'),note=$('#pp-orderNote'),order=$('#pp-order').value;
 line.textContent=wrong?.text||'';line.hidden=!wrong;
 note.textContent=ppOrderNote(order);note.hidden=!note.textContent;
 if(wrong&&focus)wrong.el.focus();
 return !wrong;
}
function ppStatus(kinds){
 const job=ppJob();
 if(!job||(job.status!=='running'&&!kinds.includes(job.kind)))return '';
 // A completed job's static wait message can outlive the restriction. The account shows the live time.
 const sp=acct(pp.account)?.spStatus;
 if(sp&&((job.status==='hold'&&!sp.hold)||(job.status==='wait'&&(!job.retryAt||job.retryAt<=Date.now()/1000||sp.remaining>0))))return '';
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
const ppUseTones={posted:'green',draft:'dim',unclear:'orange',failed:'red',missed:'orange',stopped:'orange',cancelled:'dim',waiting:'dim'};
/** Where a product went last. "posted" only ever comes with the service's own receipt. */
function ppLastUse(use){
 if(!use)return '';
 return '<small class="pp-used">ใช้ล่าสุด '+esc(dayTime(use.at))+' · '+esc(use.set)+use.places.map(p=>' · <span class="'+(ppUseTones[p.result]||'dim')+'">'+esc((destName[p.kind]||'')+' '+p.text)+'</span>').join('')+'</small>';
}
function ppLinkState(item,sim){
 const link=ppShort(item.link?.link),same=item.link?.checked==='same';
 if(link)return '<div class="pp-link"><code>'+esc(link)+'</code>'+button('ppCopy:'+item.id,icon('Copy')+' คัดลอก','bare')+'</div><small class="'+(same?'green':'orange')+'">'+(same?'เปิดตรงร้านและสินค้านี้แล้ว':'ยังไม่ได้ตรวจปลายทาง · กดสร้างลิงก์อีกครั้งเพื่อตรวจ')+(sim?' · ลิงก์จำลอง':'')+'</small>';
 return item.pausedFor>0?'<small class="red">Shopee ไม่ออกลิงก์ให้สินค้านี้ · พักไว้ 1 วัน</small>':'';
}
function ppActions(item,sim){
 const block=button('ppBlock:result:'+item.id,icon('Ban')+' ไม่ใช้อีก','bare pp-ban');
 const listed={blockedProduct:'product:'+item.shopId+'/'+item.itemId,blockedShop:'shop:'+item.shopId}[item.rule];
 if(listed)return '<small class="product-preview-reason">'+esc(item.reason)+'</small><div class="line pp-actions">'+button('ppUnblock:'+listed,'เอาออกจากบัญชีดำ','bare')+'</div>';
 if(item.reason)return '<small class="product-preview-reason">'+esc(item.reason)+'</small><div class="line pp-actions">'+block+'</div>';
 const job=ppJob(),making=job?.status==='running'&&job.kind==='link'&&job.resultId===item.id;
 const link=ppShort(item.link?.link),chosen=state.selectedProduct?.resultId===item.id;
 return ppLinkState(item,sim)+'<div class="line pp-actions">'+((!link||item.link.checked!=='same')&&!(item.pausedFor>0)?button('ppLink:'+item.id,making?'<i class="phone-spin" aria-hidden="true"></i> กำลังสร้างลิงก์…':icon('Link2')+(link?' ตรวจลิงก์อีกครั้ง':' สร้างลิงก์'),link?'':'hot',ppRunning()||!cap('makeLink').on||spBlocked(acct(pp.account))):'')+
  button('ppSelect:'+item.id,icon(chosen?'CircleCheck':'Video')+(chosen?' เลือกแล้ว':' ใช้ทำคลิป'),chosen?'bare green':'bare',chosen)+block+'</div>';
}
function ppItem(item,preview){
 const sim=preview.simulated,page=ppShopeeUrl(item.url);
 const facts=[item.shop,item.sold?'ขายแล้ว '+Number(item.sold).toLocaleString('th-TH'):'',item.rating?'★ '+Number(item.rating).toFixed(1):'',item.categoryId?ppCategoryName(item.categoryId):''].filter(Boolean).map(esc).join(' · ');
 return '<article class="pp-item'+(item.reason?' is-out':'')+'"><div class="product-preview-name">'+productPreviewImage(sim?{...item,image:''}:item)+
  '<span><b>'+esc(item.name||'สินค้า')+'</b>'+(item.extra?'<small class="orange">ค่าคอมพิเศษ</small>':'')+(facts?'<small>'+facts+'</small>':'')+
  (!item.reason&&ppNumber(item.score)?'<small class="orange">คะแนนรวม '+item.score.toFixed(1)+' / 100</small>':'')+ppLastUse(item.lastUse)+
  (page?'<a class="pp-open" href="'+esc(page)+'" target="_blank" rel="noopener noreferrer">'+icon('ExternalLink')+' ดูหน้าสินค้า</a>':'')+'</span></div>'+
  '<span class="pp-num">'+ppMoney(item.price)+'</span><span class="pp-num">'+(typeof item.rate==='number'?esc(item.rate)+'%':'—')+'</span><span class="pp-num green">'+ppMoney(item.payout)+'</span>'+
  '<div class="pp-act">'+ppActions(item,sim)+'</div></article>';
}
const ppRowsHead='<div class="pp-item product-preview-head"><span>สินค้า</span><span>ราคา</span><span>คอม</span><span>รับต่อชิ้น</span><span></span></div>';
/** Which rules left products out, and how many. With ``action`` each one opens its products. */
function ppRemovedHtml(removed,total,action='',chosen=''){
 const count=removed.reduce((sum,r)=>sum+r.count,0);
 if(!count)return '';
 return '<div class="pp-removed" role="group" aria-label="สินค้าที่ถูกตัดออก แยกตามเหตุผล"><small>ตัดออก '+count+' จาก '+total+' รายการ เพราะ</small>'+
  removed.map(r=>action?'<button type="button" data-action="'+action+':'+esc(r.code)+'" aria-pressed="'+(chosen===r.code)+'">'+esc(r.label)+' <b>'+r.count+'</b></button>':'<span>'+esc(r.label)+' <b>'+r.count+'</b></span>').join('')+'</div>';
}
function ppResults(){
 const p=pp.preview;
 if(pp.error)return '<p class="product-preview-empty" role="alert"><span class="red">'+esc(pp.error)+'</span> '+button('ppAgain','ลองใหม่')+'</p>';
 if(pp.loading&&!p)return '<p class="product-preview-empty">กำลังอ่านผลค้นหา…</p>';
 if(!p)return '<p class="product-preview-empty">ยังไม่มีผลค้นหาของบัญชีนี้ ตั้งกฎแล้วกด “ค้นหาสินค้า”</p>';
 const pass=p.items.filter(i=>!i.reason),out=p.items.filter(i=>i.reason),picked=p.removed.some(r=>r.code===pp.rule)?pp.rule:'';
 const shown=pp.filter==='pass'?pass:out.filter(i=>!picked||i.rule===picked);
 const tabs=[['pass','ผ่านกฎ',pass.length],['out','ไม่ผ่าน',out.length]].map(([k,l,c])=>'<button type="button" data-action="ppFilter:'+k+'" aria-pressed="'+(pp.filter===k)+'">'+l+' '+c+'</button>').join('');
 return '<div class="pair product-results-head"><div><h3>ผลค้นหา'+(p.simulated?' <span class="badge purple">จำลอง</span>':'')+'</h3><small>'+esc(ppRuleText({...ppBlank,...p.rules}))+' · '+esc(dayTime(p.updatedAt))+' · ดูผลไม่นับว่าใช้สินค้าแล้ว</small></div><div class="product-result-tabs">'+tabs+'</div></div>'+
  ppRemovedHtml(p.removed,p.items.length,'ppRule',pp.filter==='out'?picked:'')+
  (shown.length?ppRowsHead+shown.map(i=>ppItem(i,p)).join(''):
   '<p class="product-preview-empty">'+(!p.items.length?'Shopee ไม่ส่งสินค้ากลับมาจากคำค้นนี้ ลองคำค้นที่กว้างขึ้น':pp.filter==='pass'?'ยังไม่มีสินค้าผ่านกฎ กดเหตุผลด้านบนเพื่อดูสินค้าที่ถูกตัด แล้วผ่อนกฎข้อนั้น':'ไม่มีสินค้าที่ถูกตัดออก')+'</p>');
}
function ppAccountPicker(){
 const list=ppAccounts(),acc=list.find(a=>a.id===pp.account);
 return (list.length?'<label>บัญชี Shopee<select id="pp-account">'+list.map(a=>opt(a.id,a.name+(a.email?' · '+a.email:'')+(a.connected?'':' (ยังไม่เชื่อม)'),pp.account)).join('')+'</select></label>':
  '<p class="phone-fix">'+icon('TriangleAlert')+'<span>ยังไม่มีบัญชี Shopee เพิ่มและเข้าสู่ระบบที่หน้าเชื่อมต่อบัญชีก่อน</span></p>'+button('tab:input',icon('Plug')+' ไปหน้าเชื่อมต่อบัญชี','hot'))+
  shopeeNotice(acc)+(acc&&!acc.connected&&!spBlocked(acc)?'<small class="orange">บัญชีนี้ยังไม่ได้เชื่อม กดเข้าสู่ระบบที่หน้าเชื่อมต่อบัญชี</small>':'');
}
const ppCannotAsk=()=>!cap('search').on||!acct(pp.account)?.connected||ppRunning()||spBlocked(acct(pp.account));
function ppFindView(){
 return capNote('search')+capNote('makeLink')+ppSelected()+
  '<section class="block pp-form" aria-label="บัญชีและกฎสินค้า"><div class="stack">'+ppAccountPicker()+ppRulesForm()+
  '<div class="pair pp-run"><small>ค้นไม่เกิน 10 หน้า · เว้น 2 นาทีต่อบัญชี · ใช้ผลเดิมได้ 1 ชั่วโมง · มีคำค้นจะให้ AI ตรวจ 50 รายการแรก</small>'+button('ppSearch',icon('Search')+' ค้นหาสินค้า','hot',ppCannotAsk())+'</div></div></section>'+
  ppStatus(['preview','link'])+'<section class="block product-results pp-results" id="ppResults" aria-live="polite">'+ppResults()+'</section>';
}
const ppSections=[['find','Search','ค้นหาสินค้า'],['links','Link2','วางลิงก์สินค้า'],['blocked','Ban','บัญชีดำ'],['used','History','ประวัติสินค้า']];
function productsView(){
 ppPickAccount();
 const lists=state.productPage?.blacklist||{},count=(lists.products||0)+(lists.shops||0),panel=pp.section==='find'?ppFindView:ppPanels[pp.section]?.view;
 return '<div id="productsPage"><div class="pair heading account-heading"><div><h1>สินค้า Shopee</h1><small>ค้นด้วยบัญชี Shopee และกฎสินค้าแบบเดียวกับ Flow แล้วสร้างลิงก์ Affiliate ทีละสินค้า</small></div></div>'+
  '<div class="pp-sections" role="group" aria-label="ส่วนของหน้าสินค้า">'+ppSections.map(([key,i,label])=>'<button type="button" data-action="ppSection:'+key+'" aria-pressed="'+(pp.section===key)+'">'+icon(i)+'<span>'+label+(key==='blocked'&&count?' '+count.toLocaleString('th-TH'):'')+'</span></button>').join('')+'</div>'+
  (lists.error?'<div class="attention is-red" role="alert">'+icon('TriangleAlert')+'<div class="grow"><b>'+esc(lists.error)+'</b><small class="blockline">ระหว่างนี้โปรแกรมจะไม่เลือกสินค้า เพราะอาจหยิบสินค้าที่ห้ามไว้</small></div></div>':'')+
  (panel?panel():ppPanels.failed?'<div class="block empty"><h2>เปิดส่วนนี้ไม่สำเร็จ</h2><p>โหลดหน้าโปรแกรมใหม่แล้วลองอีกครั้ง</p>'+button('reload','โหลดใหม่','hot')+'</div>':skeleton(3))+'</div>';
}
function ppRedrawResults(){const box=$('#ppResults');if(box)box.innerHTML=ppResults()}
async function ppLoad(){
 const account=pp.account,mine=++pp.loads,late=()=>mine!==pp.loads||account!==pp.account;
 pp.loading=true;pp.error='';
 try{
  const data=await fetchJSON('/api/products?account='+encodeURIComponent(account),{},30000);
  if(late())return;     // a newer read is on its way or already shown
  pp.preview=data.preview;ppLearn(data.preview?.items);
  const cats=$('#pp-cats');if(cats)cats.innerHTML=ppCategoryChips(pp.rules.categories);
 }catch(error){if(!late())pp.error=error.message}
 finally{if(mine===pp.loads){pp.loading=false;if(tab==='products')ppRedrawResults()}}
}
/** Changes when the blacklist does, here or from another window, so what is on the screen is read again. */
const ppListsStamp=()=>[pp.turn,state.productPage?.blacklist?.products,state.productPage?.blacklist?.shops,state.productPage?.blacklist?.error].join('|');
function ppWatch(){
 if(tab!=='products')return;
 ppPickAccount();
 if(pp.section!=='find')return ppPanels[pp.section]?.watch?.();
 ppCheckRules();
 const latest=state.productPage?.previews?.find(p=>p.account===pp.account&&p.kind!=='links'),job=ppJob();
 const sig=[pp.account,latest?.key,latest?.updatedAt,job?.status,job?.at,ppListsStamp()].join('|');
 if(sig!==pp.sig){pp.sig=sig;ppLoad()}
}
async function ppCopy(text,done='คัดลอกลิงก์แล้ว'){
 try{await navigator.clipboard.writeText(text);notify(done)}
 catch{notify('คัดลอกไม่ได้ เลือกข้อความแล้วกด Ctrl+C',true)}
}
/** Every product card on the page, from a search or from pasted links. */
const ppCards=()=>[...(pp.preview?.items||[]),...(ppPanels.links?.items()||[])];

// ----- the blacklist from a card -----
function ppAskBlock(from,item){
 if(!item)throw Error('ไม่พบสินค้านี้แล้ว เปิดหน้านี้ใหม่แล้วลองอีกครั้ง');
 pp.ask=from;
 popup('ไม่ใช้สินค้านี้อีก','<div class="stack pp-block"><div><b>'+esc(item.name||'สินค้า')+'</b>'+(item.shop?'<small class="blockline">'+esc(item.shop)+'</small>':'')+'</div>'+
  '<p>จะไม่ถูกเลือกอีก ทั้งตอนค้นเองและตอนโพสต์อัตโนมัติของทุกชุด · คลิปที่อยู่ในคิวแล้วไม่ถูกหยุด · เอาออกได้ที่แท็บบัญชีดำ</p>'+
  button('ppBlockDo:product',icon('Ban')+'<span><b>เฉพาะสินค้านี้</b><small>สินค้าอื่นของร้านยังใช้ได้</small></span>','choice')+
  button('ppBlockDo:shop',icon('Ban')+'<span><b>ทั้งร้าน</b><small>ไม่ใช้สินค้าทุกชิ้นของร้านนี้</small></span>','choice')+'</div>',button('close','ยกเลิก'));
}
const ppBlockedText=(got,what)=>(got.added?'เพิ่ม'+what+'ในบัญชีดำแล้ว':what+'นี้อยู่ในบัญชีดำอยู่แล้ว')+(got.queued?' · มี '+got.queued+' คลิปในคิวที่ใช้สินค้าในบัญชีดำ ถ้าไม่ต้องการโพสต์ ให้หยุดเองที่คิวโพสต์':'');
async function ppBlockDo(what){
 const got=await request({action:'blockProducts',what,...pp.ask});
 modal.close();pp.turn++;await refresh();
 notify(ppBlockedText(got,what==='shop'?'ร้าน':'สินค้า'));
}
async function ppClick(action,key,index,el){
 if(action==='ppSection'){pp.section=key;draw();return true}
 if(action==='ppFilter'){pp.filter=key;pp.rule='';ppRedrawResults();return true}
 if(action==='ppRule'){const again=pp.filter==='out'&&pp.rule===key;pp.filter='out';pp.rule=again?'':key;ppRedrawResults();return true}
 if(action==='ppAgain'){await ppLoad();return true}
 if(['ppSearch','ppLink','ptCheckLinks'].includes(action)&&spBlocked(acct(pp.account))){
  const sp=acct(pp.account).spStatus;
  notify(sp.remaining>0?'บัญชีนี้พักอยู่ ลองอีกครั้ง '+dayTime(sp.until):sp.reason,true);
  return true;
 }
 if(action==='ppSearch'){
  if(!ppCheckRules(true)){notify($('#pp-problem').textContent,true);return true}
  ppReadRules();await request({action:'productPreview',account:pp.account,rules:pp.rules});await refresh();notify('เริ่มค้นหาแล้ว ผลจะขึ้นด้านล่าง');return true;
 }
 if(action==='ppLink'){await request({action:'createLink',resultId:key});await refresh();notify('กำลังสร้างลิงก์ รอสักครู่');return true}
 if(action==='ppCopy'){const link=ppShort(ppCards().find(i=>i.id===key)?.link?.link);if(link)await ppCopy(link);else notify('ไม่พบลิงก์นี้แล้ว เปิดหน้านี้ใหม่',true);return true}
 if(action==='ppSelect'){await request({action:'selectProduct',resultId:key});await refresh();notify(ppHasClips()?'เลือกสินค้าแล้ว ไปหน้าทดลองสร้างคลิปได้เลย':'เลือกสินค้าแล้ว');return true}
 if(action==='ppClear'){await request({action:'clearProduct'});await refresh();return true}
 if(action==='ppBlock'){ppAskBlock(key==='task'?{taskId:index}:{resultId:index},key==='task'?ppPanels.used?.find(index):ppCards().find(i=>i.id===index));return true}
 if(action==='ppBlockDo'){await ppBlockDo(key);return true}
 if(action==='ppUnblock'){await request({action:'unblockProduct',what:key,id:index});pp.turn++;await refresh();notify('เอาออกจากบัญชีดำแล้ว');return true}
 return await ppPanels[pp.section]?.click?.(action,key,index,el)||false;
}
document.addEventListener('input',event=>{if(event.target.closest?.('#productsPage .pp-form')&&event.target.id!=='pp-account'&&event.target.id!=='pp-from'){ppReadRules();ppCheckRules()}});
document.addEventListener('change',event=>{
 const el=event.target;
 if(el.id==='pp-account'){pp.account=el.value;pp.preview=null;pp.error='';pp.sig='';draw();return}
 if(el.id==='pp-from'){const row=state.rows.find(r=>r.id===el.value);if(row){pp.rules={...ppBlank,...row.productRules};draw()}return}
 if(el.closest?.('#productsPage .pp-form')){ppReadRules();ppCheckRules()}
});
featureTabs.push({key:'products',order:3,icon:'ShoppingBag',label:'สินค้า Shopee',view:productsView,click:ppClick,watch:ppWatch});
// The rest of this page and its styles, with this version in the address like every other file of the program.
{
 const version=new URL(document.currentScript.src).search,style=document.createElement('link'),script=document.createElement('script');
 Object.assign(style,{rel:'stylesheet',href:'/assets/product-tools.css'+version});
 Object.assign(script,{src:'/assets/product-tools.js'+version,async:false,onerror(){ppPanels.failed=true}});
 document.head.append(style,script);
}
