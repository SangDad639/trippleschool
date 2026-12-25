const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--no-proxy-server']});
 try{
 const page=await browser.newPage({locale:'en-US',viewport:{width:1536,height:1000}});
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 const hit=a=>page.locator('[data-action="'+a+'"]').first().click();
 await page.goto(process.env.AFFILIATE_TEST_URL||'http://127.0.0.1:8876/');
 await page.getByRole('heading',{name:'ทำโพสต์ Affiliate ด้วย AI ดูแลหลายเพจในที่เดียว'}).waitFor();
 await page.locator('nav [data-action="tab:input"]').click();
 await page.getByRole('heading',{name:'เชื่อมต่อบัญชี'}).waitFor();
 assert.equal(await page.locator('.connection-card').count(),3);
 assert.equal(await page.locator('.connected-pages').count(),0);
 assert.equal(await page.getByText('วิธีเชื่อมบัญชี Thaimart',{exact:true}).count(),0);
 await page.evaluate(()=>document.fonts.ready);
 await page.screenshot({path:'preview-accounts.png',fullPage:true});
 await hit('tab:flow');
 if(await page.locator('.flow tbody tr').count()===0)await hit('add');
 const id=(await page.locator('[data-action^="schedule:"]').first().getAttribute('data-action')).split(':')[1];
 await hit('profile:'+id);
 await page.locator('#name').fill('เพจทดสอบสินค้าและของใช้ในบ้าน ชื่อเพจยาวเพื่อทดสอบการแสดงผล');
 await hit('saveProfile');
 await page.waitForFunction(()=>!document.querySelector('dialog').open);
 await hit('schedule:'+id);
 await page.locator('#preset').selectOption({label:'มาตรฐาน · 5 โพสต์'});
 const timeInputs=()=>page.locator('#times .slot input[type="text"][data-time]');
 const timeValues=()=>timeInputs().evaluateAll(inputs=>inputs.map(input=>input.value));
 assert.equal(await page.locator('#times .slot').count(),5);
 for(let index=0;index<5;index++){
  const input=page.locator('#times .slot').nth(index).locator('input:visible');
  assert.equal(await input.count(),1);
  assert.equal(await input.getAttribute('type'),'text');
  assert.equal(await input.getAttribute('data-time'),String(index));
 }
 assert.deepEqual(await timeValues(),['07:00','10:00','13:00','17:00','20:00']);
 await page.locator('dialog').screenshot({path:'preview-schedule.png'});
 await hit('clock');
 const picker=page.locator('#timePicker');
 const hours=picker.getByLabel('ชั่วโมง'),minutes=picker.getByLabel('นาที');
 assert.equal(await hours.locator('option').count(),24);
 assert.equal(await minutes.locator('option').count(),60);
 assert.equal(await hours.inputValue(),'07');
 await hours.selectOption('00');
 await minutes.selectOption('05');
 assert.equal(await timeInputs().first().inputValue(),'00:05');
 assert.equal(await page.locator('#times output').first().innerText(),'23:05 · วันก่อน');
 await hit('closeClock');
 assert.equal(await picker.count(),0);
 for(const invalid of ['24:00','12:60']){
  await timeInputs().first().fill(invalid);
  if(!(await page.locator('[data-action="saveSchedule"]').isDisabled()))await hit('saveSchedule');
  assert(await page.locator('dialog').isVisible(),'Invalid time cannot close and save the schedule');
  assert.equal(await timeInputs().first().evaluate(input=>input.checkValidity()),false);
 }
 await timeInputs().first().fill('1');
 assert.doesNotMatch(await page.locator('#times').innerText(),/NaN/);
 await timeInputs().first().fill('');
 await timeInputs().first().pressSequentially('2359');
 await timeInputs().first().press('Tab');
 assert.equal(await timeInputs().first().inputValue(),'23:59');
 await page.locator('#qty').fill('3');
 await timeInputs().first().fill('00:15');
 await page.locator('#lead').fill('60');
 assert.match(await page.locator('#times output').first().innerText(),/วันก่อน/);
 await hit('newPreset');
 const presetName='UI test '+Date.now();
 await page.locator('#presetName').fill(presetName);
 await timeInputs().first().fill('24:00');
 await hit('commitPreset:newPreset');
 assert.equal(await page.locator('#presetName').inputValue(),presetName);
 assert.equal(await timeInputs().first().inputValue(),'24:00');
 assert.equal(await page.locator('#preset option').filter({hasText:presetName}).count(),0);
 await timeInputs().first().fill('00:15');
 await hit('commitPreset:newPreset');
 await page.locator('#preset').selectOption({label:'มาตรฐาน · 5 โพสต์'});
 await page.locator('#preset').selectOption({label:presetName+' · 3 โพสต์'});
 assert.deepEqual(await timeValues(),['00:15','10:00','13:00']);
 assert.equal(await page.locator('#lead').inputValue(),'60');
 await hit('saveSchedule');
 await page.waitForFunction(()=>!document.querySelector('dialog').open);
 await page.reload();
 await page.locator('[data-action="schedule:'+id+'"]').waitFor();
 assert.equal(await page.locator('[data-action="schedule:'+id+'"]').innerText(),'3');
 await hit('schedule:'+id);
 assert.deepEqual(await timeValues(),['00:15','10:00','13:00']);
 assert.equal(await page.locator('#lead').inputValue(),'60');
 assert.match(await page.locator('#times output').first().innerText(),/วันก่อน/);
 await hit('close');
 await hit('templates:'+id);
 const templates=page.locator('.templates .tile');
 const templateTotal=await templates.count();
 assert(templateTotal>1,'Several templates are available to randomize');
 const selectedTemplates=()=>page.locator('.templates .tile[aria-pressed="true"]').count();
 const templateCount=page.locator('[data-picker-count="templates"]');
 const originalTemplateCount=await selectedTemplates();
 await hit('selectAll:templates');
 assert.equal(await selectedTemplates(),templateTotal);
 assert.equal(await templateCount.innerText(),'เลือกแล้ว '+templateTotal+' จาก '+templateTotal+' แบบ');
 assert(await page.locator('[data-action="selectAll:templates"]').isDisabled());
 await templates.first().click();
 assert.equal(await selectedTemplates(),templateTotal-1);
 assert.equal(await templateCount.innerText(),'เลือกแล้ว '+(templateTotal-1)+' จาก '+templateTotal+' แบบ');
 assert(!(await page.locator('[data-action="selectAll:templates"]').isDisabled()));
 await hit('clearSelection:templates');
 assert.equal(await selectedTemplates(),0);
 const saveTemplates=page.locator('[data-action="savePicker:templates"]');
 assert(await page.locator('[data-action="clearSelection:templates"]').isDisabled());
 assert(await saveTemplates.isDisabled(),'A template selection is required before confirming');
 assert(await page.locator('dialog').isVisible(),'A template selection is required');
 await hit('selectAll:templates');
 await hit('close');
 await hit('templates:'+id);
 assert.equal(await selectedTemplates(),originalTemplateCount,'Cancel discards the draft selection');
 await hit('selectAll:templates');
 await hit('savePicker:templates');
 await page.waitForFunction(()=>!document.querySelector('dialog').open);
 assert.match(await page.locator('[data-action="templates:'+id+'"]').innerText(),/\+\d+/);
 await page.reload();
 await page.locator('[data-action="templates:'+id+'"]').waitFor();
 await hit('templates:'+id);
 assert.equal(await selectedTemplates(),templateTotal,'All selected templates survive save and reload');
 await hit('close');
 await hit('styles:'+id);
 const styleTotal=await page.locator('.styles .tile').count();
 const customStyle='เขียนให้อ่านง่าย เน้นประโยชน์ของสินค้า';
 await page.locator('#custom').fill(customStyle);
 await hit('selectAll:styles');
 assert.equal(await page.locator('.styles .tile[aria-pressed="true"]').count(),styleTotal);
 assert.equal(await page.locator('[data-picker-count="styles"]').innerText(),'เลือกแล้ว '+styleTotal+' จาก '+styleTotal+' แบบ');
 assert(await page.locator('[data-action="selectAll:styles"]').isDisabled());
 assert.equal(await page.locator('#custom').inputValue(),customStyle,'Select all preserves custom text');
 await hit('clearSelection:styles');
 assert(await page.locator('[data-action="clearSelection:styles"]').isDisabled());
 assert.equal(await page.locator('#custom').inputValue(),customStyle,'Clear preserves custom text');
 assert(!(await page.locator('[data-action="savePicker:styles"]').isDisabled()),'Custom text permits confirming without preset styles');
 await page.locator('#custom').fill('');
 assert(await page.locator('[data-action="savePicker:styles"]').isDisabled(),'A style or custom text is required');
 await hit('selectAll:styles');
 assert(!(await page.locator('[data-action="savePicker:styles"]').isDisabled()));
 await hit('savePicker:styles');
 await page.waitForFunction(()=>!document.querySelector('dialog').open);
 await hit('styles:'+id);
 assert.equal(await page.locator('.styles .tile[aria-pressed="true"]').count(),styleTotal,'All selected styles survive save');
 await hit('close');
 const legacyRule='ของใช้ในบ้าน ราคาไม่เกิน 500 บาท';
 const apiState=await (await page.request.get(new URL('/api/state',page.url()).href)).json();
 const legacySave=await page.request.post(new URL('/api/action',page.url()).href,{headers:{'X-App-Token':apiState.token},data:{action:'row',id,value:{rule:legacyRule}}});
 assert(legacySave.ok(),'Set an isolated legacy row fixture');
 await page.reload();
 await page.locator('[data-action="rules:'+id+'"]').waitFor();
 await hit('rules:'+id);
 assert.equal(await page.locator('.product-legacy').count(),0,'Legacy rules are no longer shown');
 assert.equal(await page.getByText('กฎเดิม',{exact:true}).count(),0);
 const savedLegacyState=await (await page.request.get(new URL('/api/state',page.url()).href)).json();
 assert.equal(savedLegacyState.state.rows.find(row=>row.id===id).rule,legacyRule,'Removing legacy UI preserves stored data');
 await page.getByText('ผลคัดสินค้าจะปรากฏเมื่อระบบค้นหาครั้งแรก',{exact:true}).waitFor();
 assert.equal(await page.getByText('Extra Comm',{exact:true}).count(),0);
 assert.equal(await page.getByText('Flash Sale',{exact:true}).count(),0);
 await page.locator('#product-terms').fill('a,b,c,d,e,f,g,h,i');
 assert(await page.locator('[data-action="saveRules"]').isDisabled(),'Too many keywords cannot be saved');
 assert.match(await page.locator('#productRuleError').innerText(),/8 คำ/);
 await page.locator('#product-terms').fill('ก'.repeat(161));
 assert.match(await page.locator('#productRuleError').innerText(),/160 ตัวอักษร/);
 await page.locator('#product-terms').fill('อุปกรณ์ครัว, ของใช้ในบ้าน');
 await page.locator('#product-avoid').fill('กระเป๋า');
 await page.locator('#product-min').fill('199');
 await page.locator('#product-max').fill('100');
 assert(await page.locator('[data-action="saveRules"]').isDisabled(),'Invalid price range cannot be saved');
 await page.locator('#product-max').fill('1490');
 await page.locator('#commission').fill('10');
 await page.locator('#product-payout').fill('50');
 await page.locator('#product-order').selectOption('payout');
 await page.locator('#product-pick').selectOption('top');
 await page.locator('#repeat').fill('7');
 await hit('saveRules');
 await page.waitForFunction(()=>!document.querySelector('dialog').open);
 await hit('rules:'+id);
 assert.equal(await page.locator('#product-terms').inputValue(),'อุปกรณ์ครัว, ของใช้ในบ้าน');
 assert.equal(await page.locator('#product-min').inputValue(),'199');
 assert.equal(await page.locator('#product-max').inputValue(),'1490');
 assert.equal(await page.locator('#commission').inputValue(),'10');
 assert.equal(await page.locator('#product-payout').inputValue(),'50');
 assert.equal(await page.locator('#product-pick').inputValue(),'top');
 await page.locator('dialog').screenshot({path:'preview-product-rules.png'});
 await page.locator('#product-pick').selectOption('all');
 await hit('close');
 const previewRoute='**/api/product-preview?row='+id;
 const thumbnailUrl='https://img-cdn.thaimart.com/ui-thumbnail.png';
 const brokenThumbnailUrl='https://img-cdn.thaimart.com/ui-broken.png';
 const thumbnailPng=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=','base64');
 const relevantItems=items=>items.map(item=>({...item,relevance:item.relevance||{
  version:1,terms:['อุปกรณ์ครัว','ของใช้ในบ้าน'],matched:true,matchedTerms:['อุปกรณ์ครัว'],evidence:item.name
 }}));
 await page.route(thumbnailUrl,route=>route.fulfill({contentType:'image/png',body:thumbnailPng}));
 await page.route(brokenThumbnailUrl,route=>route.abort());
 await page.route(previewRoute,route=>route.fulfill({contentType:'application/json',body:JSON.stringify({
  items:relevantItems([
   {name:'ชั้นวางเครื่องปรุง',image:thumbnailUrl,price:590,rate:15,payout:88.50,sold:80,reason:''},
   {name:'ที่เก็บมีดติดผนัง',image:brokenThumbnailUrl,price:299,rate:10,payout:29.90,sold:20,reason:''},
   {name:'กระเป๋าจัดระเบียบ',image:'https://untrusted.example/product.png',price:1290,rate:20,payout:258,sold:15,reason:''},
   {name:'ชั้นเก็บของ',price:790,rate:null,payout:null,sold:20,reason:'ไม่มีข้อมูลค่าคอม'},
   {name:'ไดร์เป่าลมแรงสูงสำหรับรถ',price:590,rate:50,payout:295,reason:'',relevance:{
    version:1,terms:['อุปกรณ์ครัว','ของใช้ในบ้าน'],matched:false,matchedTerms:[],reason:'ไม่ใช่อุปกรณ์ครัวที่ต้องการ'}}
  ]),updatedAt:'2026-12-18T13:00:00+07:00'
 })}));
 await hit('rules:'+id);
 await page.locator('[data-action="productPreview:pass"]').filter({hasText:'ผ่านกฎ 1'}).waitFor();
 const thumbnail=page.locator('img[data-product-thumbnail]').first();
 await page.waitForFunction(()=>{const image=document.querySelector('img[data-product-thumbnail]');return image?.complete&&image.naturalWidth>0});
 assert.equal(await thumbnail.getAttribute('src'),thumbnailUrl);
 assert.equal(await thumbnail.getAttribute('referrerpolicy'),'no-referrer');
 await page.locator('#product-payout').fill('75');
 await hit('productImage');
 await page.locator('#productImageDialog').waitFor();
 assert.equal(await page.locator('#productImageDialog img').getAttribute('src'),thumbnailUrl);
 await hit('closeProductImage');
 assert.equal(await page.locator('dialog').count(),1,'Closing a large product image restores the original settings dialog');
 assert.equal(await page.locator('#product-payout').inputValue(),'75','Viewing an image preserves the unsaved settings draft');
 assert.equal(await page.locator('#product-pick').inputValue(),'top','Cancel preserves saved product selection method');
 await hit('productPreview:reject');
 await page.getByText('รูปสินค้าไม่พร้อม',{exact:true}).first().waitFor();
 assert.equal(await page.locator('img[src^="https://untrusted.example"]').count(),0,'Unexpected image hosts cannot load');
 assert.match(await page.locator('#productPreviewItems').innerText(),/29.90/);
 assert.match(await page.locator('#productPreviewItems').innerText(),/มีคำที่ไม่ต้องการ/);
 assert.match(await page.locator('#productPreviewItems').innerText(),/ไม่ใช่อุปกรณ์ครัว/);
 await page.locator('#product-payout').fill('');
 await hit('productPreview:pass');
 assert.match(await page.locator('[data-action="productPreview:pass"]').innerText(),/ผ่านกฎ 2/);
 await page.locator('#product-terms').fill('เครื่องสำอาง');
 assert.match(await page.locator('[data-action="productPreview:pass"]').innerText(),/ผ่านกฎ 0/);
 await hit('productPreview:reject');
 assert.match(await page.locator('#productPreviewItems').innerText(),/คำค้นใหม่/);
 await hit('close');
 await page.unroute(previewRoute);
 await page.route(previewRoute,route=>route.fulfill({contentType:'application/json',body:JSON.stringify({
  items:relevantItems([
   {name:'อันดับรับ 50',url:'https://thaimart.com/affiliate/products/b',price:500,rate:10,payout:50,sold:0,reason:''},
   {name:'อันดับรับ 100 URL c',url:'https://thaimart.com/affiliate/products/c',price:1000,rate:10,payout:100,sold:100,reason:''},
   {name:'อันดับรับ 100 URL a',url:'https://thaimart.com/affiliate/products/a',price:1000,rate:10,payout:100,sold:100,reason:''},
   {name:'อันดับรับ 90 ไม่ทราบยอดขาย',url:'https://thaimart.com/affiliate/products/d',price:900,rate:10,payout:90,sold:null,reason:''}
  ]),updatedAt:'2026-12-18T13:00:00+07:00'
 })}));
 await hit('rules:'+id);
 await page.locator('[data-action="productPreview:pass"]').filter({hasText:'ผ่านกฎ 4'}).waitFor();
 const previewNames=()=>page.locator('.product-preview-name>span').evaluateAll(els=>els.map(el=>el.firstChild.textContent));
 await page.locator('#product-order').selectOption('rate');
 assert.deepEqual(await previewNames(),['อันดับรับ 100 URL a','อันดับรับ 100 URL c','อันดับรับ 90 ไม่ทราบยอดขาย','อันดับรับ 50'],'Equal rates rank by payout, then URL');
 assert.equal(await page.locator('.product-preview-name small.orange').count(),3,'Top-three markers match the backend ranking');
 await page.locator('#product-order').selectOption('sold');
 assert.deepEqual(await previewNames(),['อันดับรับ 100 URL a','อันดับรับ 100 URL c','อันดับรับ 50','อันดับรับ 90 ไม่ทราบยอดขาย'],'Unknown sales sort after known zero sales');
 await page.locator('#product-order').selectOption('low');
 assert.deepEqual(await previewNames(),['อันดับรับ 50','อันดับรับ 90 ไม่ทราบยอดขาย','อันดับรับ 100 URL a','อันดับรับ 100 URL c'],'Ascending prices use payout and URL tie-breakers');
 await hit('close');
 await page.unroute(previewRoute);
 await hit('format:'+id);
 assert.match(await page.locator('#formatPreviewSource').innerText(),/ภาพตัวอย่างเทมเพลต/);
 await page.waitForFunction(()=>{const image=document.querySelector('.format-photo-image');return image?.complete&&image.naturalWidth>0});
 assert.equal(await page.locator('[data-action="linkPlacement:comment"]').getAttribute('aria-pressed'),'true');
 assert(await page.locator('#formatCommentLink').isVisible());
 assert(!(await page.locator('#formatCaptionLink').isVisible()));
 await hit('linkPlacement:caption');
 assert(await page.locator('#formatCaptionLink').isVisible());
 assert(!(await page.locator('#formatCommentLink').isVisible()));
 await hit('close');
 await hit('format:'+id);
 assert.equal(await page.locator('[data-action="linkPlacement:comment"]').getAttribute('aria-pressed'),'true','Cancel preserves link placement');
 await hit('linkPlacement:caption');
 await hit('saveFormat');
 await page.waitForFunction(()=>!document.querySelector('dialog').open);
 await page.reload();
 await page.locator('[data-action="format:'+id+'"]').waitFor();
 assert.match(await page.locator('[data-action="format:'+id+'"]').getAttribute('aria-label'),/ท้ายแคปชัน/);
 await hit('format:'+id);
 assert.equal(await page.locator('[data-action="linkPlacement:caption"]').getAttribute('aria-pressed'),'true','Caption placement survives reload');
 await page.locator('dialog').screenshot({path:'preview-post-format.png'});
 await hit('linkPlacement:comment');
 await hit('saveFormat');
 await page.waitForFunction(()=>!document.querySelector('dialog').open);
 await hit('rules:'+id);
 assert.equal(await page.locator('#product-payout').inputValue(),'50','Preview experiments do not change saved rules');
 for(const width of [390,768]){
  await page.setViewportSize({width,height:1000});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'Product settings fit at '+width+'px');
 }
 await hit('close');
 await hit('format:'+id);
 assert.equal(await page.locator('[data-action="linkPlacement:comment"]').getAttribute('aria-pressed'),'true');
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'Post settings fit at mobile width');
 await hit('close');
 const renderedId='f'.repeat(32),renderedImage='/media/'+renderedId+'/image.png';
 const olderRenderedId='d'.repeat(32),olderRenderedImage='/media/'+olderRenderedId+'/image.png';
 const legacyRenderedId='c'.repeat(32),legacyRenderedImage='/media/'+legacyRenderedId+'/image.png';
 await page.route('**'+renderedImage,route=>route.fulfill({contentType:'image/png',body:thumbnailPng}));
 await page.route('**'+olderRenderedImage,route=>route.fulfill({contentType:'image/png',body:thumbnailPng}));
 await page.route('**'+legacyRenderedImage,route=>route.fulfill({contentType:'image/png',body:thumbnailPng}));
 await page.route('**/api/state',async route=>{
  const response=await route.fetch(),data=await response.json();
  data.state.tasks.push({id:renderedId,row:id,stage:'review',image:renderedImage,test:true,running:false,
   at:'2026-12-18T08:00:00+07:00',renderedAt:Date.parse('2026-12-18T13:30:00+07:00')/1000,
   creative:{caption:'แคปชันจากภาพที่ผลิตแล้ว\nทดสอบแสดงข้อความจริง',headline:'ครัวเล็กเก็บได้มากขึ้น'},
   product:{name:'ชั้นวาง',image:thumbnailUrl},affiliate:'https://app.thaimart.com/p/offline-preview',config:{linkPlacement:'comment'}});
  data.state.tasks.push({id:olderRenderedId,row:id,stage:'review',image:olderRenderedImage,test:true,running:false,
   at:'2026-12-18T15:00:00+07:00',renderedAt:'2026-12-18T13:00:00+07:00',
   creative:{caption:'งานที่เข้าคิวทีหลังแต่ผลิตเสร็จก่อน',headline:'ไม่ใช่ผลงานล่าสุด'},config:{linkPlacement:'comment'}});
  data.state.tasks.push({id:legacyRenderedId,row:id,stage:'review',image:legacyRenderedImage,test:true,running:false,
   at:'2099-12-18T15:00:00+07:00',creative:{caption:'งานเก่าไม่ทราบวันผลิตแต่มีวันกำหนดโพสต์ในอนาคต'},config:{linkPlacement:'comment'}});
  await route.fulfill({response,json:data});
 });
 await page.reload();
 await page.locator('[data-action="format:'+id+'"]').waitFor();
 await hit('format:'+id);
 assert.equal(await page.locator('#formatPreviewSource').innerText(),'ผลงานล่าสุดของเพจ');
 assert.match(await page.locator('.format-caption').innerText(),/แคปชันจากภาพที่ผลิตแล้ว/);
 assert.equal(await page.locator('.format-headline').innerText(),'ครัวเล็กเก็บได้มากขึ้น');
 assert.equal(await page.locator('.format-photo-image').getAttribute('src'),renderedImage,'Preview uses render time, not task enqueue order');
 await page.waitForFunction(()=>{const image=document.querySelector('.format-photo-image');return image?.complete&&image.naturalWidth>0});
 assert.match(await page.locator('#formatCommentLink').innerText(),/offline-preview/);
 await hit('close');
 await page.unroute('**'+renderedImage);
 let missingOutputRequests=0;
 await page.route('**'+renderedImage,route=>{
  missingOutputRequests++;
  return route.fulfill({status:404,body:'Missing output'});
 });
 // Reload clears the prior document's decoded image, so the 404 fixture is exercised.
 await page.reload();
 await page.locator('[data-action="format:'+id+'"]').waitFor();
 await hit('format:'+id);
 await page.waitForFunction(()=>document.querySelector('#formatPreviewSource')?.textContent.startsWith('ภาพตัวอย่างเทมเพลต'));
 assert(missingOutputRequests>0,'The output 404 route must be requested, rather than using a decoded success image');
 await page.waitForFunction(()=>{const image=document.querySelector('.format-photo-image');return image?.complete&&image.naturalWidth>0});
 const fallbackTemplateUrl=await page.locator('.format-photo-image').getAttribute('src');
 assert.notEqual(fallbackTemplateUrl,renderedImage,'A missing output image falls back to the selected template');
 await hit('close');
 let missingTemplateRequests=0;
 await page.route(fallbackTemplateUrl,route=>{
  missingTemplateRequests++;
  return route.fulfill({status:404,body:'Missing template'});
 });
 await page.reload();
 await page.locator('[data-action="format:'+id+'"]').waitFor();
 await hit('format:'+id);
 await page.waitForFunction(()=>document.querySelector('#formatPreviewSource')?.textContent.startsWith('ภาพสินค้าต้นฉบับ'));
 await page.waitForFunction(()=>{const image=document.querySelector('.format-photo-image');return image?.complete&&image.naturalWidth>0});
 assert.equal(await page.locator('.format-photo-image').getAttribute('src'),thumbnailUrl,'A missing template falls back to the original product with a clear label');
 assert(missingTemplateRequests>0,'The template 404 route must be exercised');
 await hit('close');
 await page.unroute(thumbnailUrl);
 let missingProductRequests=0;
 await page.route(thumbnailUrl,route=>{
  missingProductRequests++;
  return route.fulfill({status:404,body:'Missing product'});
 });
 await page.reload();
 await page.locator('[data-action="format:'+id+'"]').waitFor();
 await hit('format:'+id);
 await page.getByText('รูปตัวอย่างไม่พร้อม',{exact:true}).first().waitFor();
 assert.equal(await page.locator('.format-photo-image').count(),0,'Exhausted image fallbacks stop at text');
 assert.equal(await page.locator('.format-photo').getAttribute('data-fallbacks'),'[]','Image fallbacks cannot repeat indefinitely');
 assert(missingProductRequests>0,'The product 404 route must be exercised before the final text fallback');
 await hit('close');
 await page.unroute(fallbackTemplateUrl);
 await page.unroute(thumbnailUrl);
 await page.unroute('**/api/state');
 await page.unroute('**'+renderedImage);
 await page.unroute('**'+olderRenderedImage);
 await page.unroute('**'+legacyRenderedImage);
 await page.reload();
 await page.locator('[data-action="format:'+id+'"]').waitFor();
 const columnLabels=['#','โปรไฟล์','Thaimart','Facebook','เพจ','โพสต์/วัน','สินค้า','รูปแบบ','เทมเพลต','สไตล์','ผลลัพธ์','กำลังทำอะไรอยู่','Play','ลบ'];
 const columnFields=['order','profile','tm','fb','page','schedule','rules','format','templates','styles','results','activity','play','delete'];
 for(const width of [360,390,768,1024,1200,1366,1920]){
  await page.setViewportSize({width,height:1000});
  const layout=await page.evaluate(()=>{
   const container=document.querySelector('.flow-scroll');
   if(!container)return {missingContainer:true};
   const bounds=container.getBoundingClientRect();
   const rows=[...container.querySelectorAll('tbody tr')];
   const headers=[...container.querySelectorAll('thead th')];
   const buttons=rows.flatMap(row=>[...row.querySelectorAll('button')]);
   const hidden=element=>{
    const rect=element.getBoundingClientRect(),style=getComputedStyle(element);
    return !rect.width||!rect.height||style.display==='none'||style.visibility==='hidden'||style.opacity==='0';
   };
   const centerSpread=elements=>{
    if(!elements.length)return null;
    const centers=elements.map(element=>{const rect=element.getBoundingClientRect();return rect.top+rect.height/2});
    return Math.max(...centers)-Math.min(...centers);
   };
   const reversed=elements=>elements.some((element,index)=>index&&element.getBoundingClientRect().left<elements[index-1].getBoundingClientRect().right-1);
   return {
    documentOverflow:document.documentElement.scrollWidth>innerWidth+1,
    containerOverflow:container.scrollWidth>container.clientWidth+1,
    cells:rows.map(row=>row.querySelectorAll('td').length),
    headerLabels:headers.map(header=>header.getAttribute('aria-label')||header.innerText.trim()),
    hiddenHeaders:headers.filter(header=>hidden(header)||![...header.children].some(label=>
     !hidden(label)&&(label.textContent.trim()||label.querySelector('svg'))
    )).map(header=>header.getAttribute('aria-label')),
    headerCenterSpread:centerSpread(headers),
    headerOutOfOrder:reversed(headers),
    cellFields:rows.map(row=>[...row.querySelectorAll('td')].map(cell=>cell.dataset.field)),
    rowActions:rows.map(row=>[...row.querySelectorAll('button')].map(button=>button.dataset.action.split(':')[0])),
    hiddenCells:rows.flatMap(row=>[...row.querySelectorAll('td')].filter(hidden).map(cell=>cell.dataset.field)),
    cellCenterSpreads:rows.map(row=>centerSpread([...row.querySelectorAll('td')])),
    cellsOutOfOrder:rows.some(row=>reversed([...row.querySelectorAll('td')])),
    hiddenButtons:buttons.filter(button=>hidden(button)||![...button.children].some(child=>!hidden(child))).map(button=>button.dataset.action),
    clippedButtons:buttons.filter(button=>{
     const rect=button.getBoundingClientRect();
     return rect.left<bounds.left-1||rect.right>bounds.right+1;
    }).map(button=>button.dataset.action),
    buttonsOutsideCells:buttons.filter(button=>{
     const rect=button.getBoundingClientRect(),cell=button.closest('td').getBoundingClientRect();
     return rect.left<cell.left-1||rect.right>cell.right+1;
    }).map(button=>button.dataset.action),
    overlappingButtons:rows.flatMap(row=>{
     const controls=[...row.querySelectorAll('button')];
     const overlaps=[];
     for(let index=0;index<controls.length;index++){
      const first=controls[index].getBoundingClientRect();
      for(let next=index+1;next<controls.length;next++){
       const second=controls[next].getBoundingClientRect();
       if(Math.min(first.right,second.right)-Math.max(first.left,second.left)>1&&
          Math.min(first.bottom,second.bottom)-Math.max(first.top,second.top)>1){
        overlaps.push([controls[index].dataset.action,controls[next].dataset.action]);
       }
      }
     }
     return overlaps;
    })
   };
  });
  assert.equal(layout.missingContainer,undefined,'Flow container is present at '+width+'px');
  assert.equal(layout.documentOverflow,false,'No horizontal document scrolling at '+width+'px');
  assert.equal(layout.containerOverflow,false,'No horizontal Flow scrolling at '+width+'px');
  assert(layout.cells.length>0&&layout.cells.every(count=>count===14),'All 14 Row fields remain at '+width+'px');
  assert.deepEqual(layout.headerLabels,columnLabels,'All 14 column headings remain in order at '+width+'px');
  assert.deepEqual(layout.hiddenHeaders,[],'All column headings are visible at '+width+'px');
  assert(layout.headerCenterSpread!==null&&layout.headerCenterSpread<=1,'Column headings occupy one line at '+width+'px');
  assert.equal(layout.headerOutOfOrder,false,'Column headings remain left to right at '+width+'px');
  assert(layout.cellFields.every(fields=>JSON.stringify(fields)===JSON.stringify(columnFields)),'Row fields preserve their order at '+width+'px');
  for(const actions of layout.rowActions)assert.deepEqual(actions,columnFields.slice(1),'All 13 actions remain available at '+width+'px');
  assert.deepEqual(layout.hiddenCells,[],'All 14 Row cells are visible at '+width+'px');
  assert(layout.cellCenterSpreads.every(spread=>spread!==null&&spread<=1),'All 14 Row cells share one vertical center at '+width+'px');
  assert.equal(layout.cellsOutOfOrder,false,'Row cells remain left to right at '+width+'px');
  assert.deepEqual(layout.hiddenButtons,[],'All Row controls remain visible at '+width+'px');
  assert.deepEqual(layout.clippedButtons,[],'All Row controls fit horizontally at '+width+'px');
  assert.deepEqual(layout.buttonsOutsideCells,[],'Every Row control fits inside its cell at '+width+'px');
  assert.deepEqual(layout.overlappingButtons,[],'Row controls never overlap at '+width+'px');
  if(width===1200)await page.screenshot({path:'preview-flow-minimal.png',fullPage:true});
  if(width===390||width===768)await page.locator('.flow-scroll').screenshot({path:'.test-data/flow-'+width+'.png',animations:'disabled'});
 }
 await page.setViewportSize({width:1536,height:1000});
 await hit('play:'+id);
 await hit('test');
 await page.locator('dialog [role="alert"]').filter({hasText:'เชื่อมบัญชี'}).waitFor();
 await hit('close');
 await page.screenshot({path:'preview-flow.png',fullPage:true});
 await hit('delete:'+id);
 const confirm=page.locator('[data-action="deleteConfirm"]');
 assert(await confirm.isDisabled());
 await page.locator('#code').fill('0000');
 assert(await confirm.isDisabled());
 await page.locator('#code').fill(await page.locator('#code').getAttribute('data-code'));
 assert(!(await confirm.isDisabled()));
 await hit('deleteConfirm');
 await page.waitForFunction(()=>!document.querySelector('dialog').open);
 await hit('tab:dashboard');
 await page.getByRole('heading',{name:'ภาพรวมวันนี้'}).waitFor();
 await page.setViewportSize({width:390,height:844});
 await page.screenshot({path:'preview-mobile.png',fullPage:true});
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 assert.deepEqual(errors,[]);
 console.log('PASS UI navigation, 24-hour fields and picker, validation, presets, overnight lead time, reload persistence, template and style select all, cancelled selection, rules, responsive Flow without horizontal scrolling, required accounts, deletion code, dashboard, mobile');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});

