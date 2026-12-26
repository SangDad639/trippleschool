// หน้าจอโพสต์ชุด 4 ภาพ — ข้อมูลจำลองทั้งหมด ไม่เริ่มงานจริง
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--no-proxy-server']});
 try{
 const page=await browser.newPage({locale:'th-TH',viewport:{width:1366,height:1000}});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const hit=a=>page.locator('[data-action="'+a+'"]').first().click();
 const pressed=a=>page.locator('[data-action="'+a+'"]').getAttribute('aria-pressed');
 const shot=name=>page.locator('dialog[open]').screenshot({path:name});
 const closed=()=>page.waitForFunction(()=>!document.querySelector('dialog').open);
 await page.goto(process.env.AFFILIATE_TEST_URL);
 await page.locator('nav [data-action="tab:flow"]').waitFor().catch(async error=>{await page.screenshot({path:'album-start.png'});throw error});
 await page.locator('nav [data-action="tab:flow"]').click();
 if(await page.locator('.flow tbody tr').count()===0)await hit('add');
 const id=(await page.locator('[data-action^="format:"]').first().getAttribute('data-action')).split(':')[1];
 const cell=()=>page.locator('[data-action="format:'+id+'"]');
 assert.match(await cell().innerText(),/^\s*1\s*$/,'Row เดิมยังเป็นภาพเดี่ยว');

 // เลือกเทมเพลตก่อน เพื่อให้มีภาพตัวอย่างจริงของเทมเพลต
 const savedRow=()=>page.evaluate(async()=>(await (await fetch('/api/state')).json()).state.rows[0]);
 // คลังจาก Server: ยังไม่มา → มาแล้ว → อ่านไม่ได้ชั่วคราว
 let center='waiting';
 await page.route('**/api/catalog',async route=>{
  const response=await route.fetch(),data=await response.json();
  if(center==='waiting'){data.templates=[];data.center={...data.center,usingFallback:true}}
  if(center==='newer')data.templates.push({...data.templates[0],id:'hub_new',name:'เทมเพลตใหม่จากคลังกลาง'});
  await route.fulfill({response,json:data});
 });
 await page.reload();await cell().waitFor();
 await hit('templates:'+id);
 assert.match(await page.locator('.picker-waiting').innerText(),/กำลังดึงเทมเพลตจาก Server/);
 assert(await page.locator('#autoTemplates').isDisabled(),'ยังไม่เคยโหลดคลังกลาง: เปิดใช้เทมเพลตใหม่อัตโนมัติไม่ได้');
 await shot('album-waiting.png');
 center='newer';                                // ซิงก์เสร็จระหว่างที่หน้าต่างเปิดอยู่
 const tiles=page.locator('.templates .tile');
 await tiles.first().waitFor();
 assert.equal(await tiles.count(),11,'Row ภาพเดี่ยวเห็นเฉพาะแบบภาพเดี่ยว');
 assert.equal(await page.locator('.templates .tile:has-text("ชุด 4 ภาพ")').count(),0);
 assert.match(await page.locator('#modalTitle').innerText(),/ภาพเดี่ยว/);
 await page.waitForFunction(()=>[...document.querySelectorAll('.templates img')].every(i=>i.complete&&i.naturalWidth));
 await shot('album-picker-single.png');
 await tiles.nth(0).click();await tiles.nth(1).click();
 await page.locator('#autoTemplates').check();
 await hit('savePicker:templates');await closed();
 let saved=await savedRow();
 assert.equal(saved.designs.length,2);assert.equal(saved.autoTemplates,true);assert.equal(saved.seenTemplates.length,11,"นับว่าเห็นแล้วเฉพาะชนิดที่แสดง");
 center='waiting';                              // อ่านคลังไม่ได้ชั่วคราว: สิ่งที่เลือกไว้ต้องไม่หาย
 await hit('templates:'+id);await page.locator('.picker-waiting').waitFor();
 center='ready';
 await tiles.first().waitFor();await hit('savePicker:templates');await closed();
 saved=await savedRow();
 assert.equal(saved.designs.length,2,'คลังหายชั่วคราวแล้วกลับมา แบบที่เลือกยังครบ');
 assert.equal(saved.autoTemplates,true);assert(saved.seenTemplates.includes('hub_new'),'แบบที่เคยเห็นแล้วไม่เลือกต้องไม่กลายเป็นแบบใหม่');

 // เลือกได้อย่างเดียว: กดอีกแบบแล้วแบบเดิมต้องดับ
 await hit('format:'+id);
 assert.equal(await pressed('formatKind:single'),'true');assert.equal(await pressed('formatKind:album'),'false');
 assert(!(await page.locator('#formatAlbum').isVisible()));
 await hit('formatKind:single');assert.equal(await pressed('formatKind:single'),'true','กดซ้ำแล้วยังเลือกอยู่');
 await hit('formatKind:album');
 assert.equal(await pressed('formatKind:single'),'false');assert.equal(await pressed('formatKind:album'),'true');
 assert.equal(await page.locator('#formatAlbum .album-cell').count(),4,'ยังไม่มีงานจริง: แสดงตัวอย่าง 4 ช่องของแบบชุด');
 assert(!(await page.locator('.format-photo').isVisible()));
 assert.match(await page.locator('#formatAlbumSource').innerText(),/ชุด 4 ภาพ/);
 await shot('album-format.png');
 await hit('saveFormat');
 await page.locator('.picker-group').waitFor();  // ยังไม่มีแบบชุด 4 ภาพ: พาไปเลือกต่อ
 assert.match(await page.locator('#modalTitle').innerText(),/ชุด 4 ภาพ/);
 assert.equal(await tiles.count(),10);assert.equal(await page.locator('.templates .tile[aria-pressed="true"]').count(),0);
 assert(await page.locator('[data-action="savePicker:templates"]').isDisabled(),'ต้องเลือกแบบชุดก่อน');
 await hit('selectAll:templates');assert.match(await page.locator('[data-picker-count="templates"]').innerText(),/10 จาก 10/);
 await page.waitForFunction(()=>[...document.querySelectorAll('.templates img')].every(i=>i.complete&&i.naturalWidth));
 await shot('album-picker.png');
 await hit('savePicker:templates');await closed();
 saved=await savedRow();
 assert.deepEqual([saved.formats,saved.designs.length],[['album'],12],'จำแบบภาพเดี่ยวไว้เผื่อเปลี่ยนกลับ');assert.equal(saved.seenTemplates.length,21);
 await page.reload();await cell().waitFor();
 assert.match(await cell().innerText(),/^\s*4\s*$/);assert.match(await cell().getAttribute('aria-label'),/ชุด 4 ภาพ/);
 assert.match(await page.locator('[data-action="templates:'+id+'"]').innerText(),/\+9/);
 await hit('format:'+id);await hit('formatKind:single');await hit('saveFormat');await closed();
 assert.match(await page.locator('[data-action="templates:'+id+'"]').innerText(),/\+1/,'เปลี่ยนกลับแล้วได้แบบเดิม');
 await hit('format:'+id);await hit('formatKind:album');await hit('saveFormat');await closed();

 // งานชุดที่เสร็จแล้ว + งานที่กำลังทำภาพที่ 3 + Row ที่เทมเพลตถูกปิด
 const done='e'.repeat(32),sources=['c0aee1000003', 'c0aee1000004', 'c0aee3000020', 'c0aee3000030'];
 const urls=['','shot-2/','shot-3/','shot-4/'].map(p=>'/media/'+done+'/'+p+'image.png');
 const fs=require('fs'),path=require('path');
 for(const [i,url] of urls.entries())await page.route('**'+url,route=>route.fulfill({contentType:'image/jpeg',
  body:fs.readFileSync(path.join(__dirname,'../../tools/template-center/library/thaimart',sources[i]+'.jpg'))}));
 let running=false,hold=false;
 await page.route('**/api/state',async route=>{
  const response=await route.fetch(),data=await response.json(),row=data.state.rows[0];
  data.state.tasks.push({id:done,row:id,stage:'done',format:'album',image:urls[0],images:urls,shotsDone:4,test:false,running:false,
   at:'2026-12-26T09:00:00+07:00',renderedAt:Date.parse('2026-12-26T08:30:00+07:00')/1000,post_url:'https://www.facebook.com/123/posts/456',
   creative:{caption:'แคปชันตัวอย่างของงานจำลอง',headline:'หัวข้อตัวอย่าง'},product:{name:'สินค้าตัวอย่าง'},affiliate:'https://app.thaimart.com/p/offline-preview',config:{linkPlacement:'comment',page:'123'}});
  if(running)data.state.tasks.push({id:'d'.repeat(32),row:id,stage:'render',format:'album',shotsDone:2,running:true,test:true,at:'2026-12-26T10:00:00+07:00',config:{}});
  if(hold)row.hold='template';
  await route.fulfill({response,json:data});
 });
 await page.reload();await cell().waitFor();
 await hit('format:'+id);
 assert.equal(await page.locator('#formatAlbum img').count(),4,'มีงานชุดจริงแล้ว: ใช้ภาพจริงทั้งสี่');
 await hit('close');
 await hit('results:'+id);assert.equal(await page.locator('.result-thumb b').innerText(),'4');await shot('album-results.png');
 await hit('task:'+done);
 assert.deepEqual(await page.locator('.album-grid img').evaluateAll(a=>a.map(i=>new URL(i.src).pathname)),urls);
 assert.equal(await page.locator('.album-grid figcaption').first().innerText(),'ปก');
 await page.waitForFunction(()=>[...document.querySelectorAll('.album-grid img')].every(i=>i.complete&&i.naturalWidth));
 await shot('album-task.png');await hit('close');
 running=true;await page.reload();await cell().waitFor();
 assert.match(await page.locator('[data-action="activity:'+id+'"]').first().innerText(),/กำลังสร้างภาพ 3\/4/);
 running=false;hold=true;await page.reload();await cell().waitFor();
 assert.match(await page.locator('[data-action="activity:'+id+'"]').first().innerText(),/เลือกเทมเพลตใหม่/);
 await hit('activity:'+id);assert(await page.locator('dialog [data-action="templates:'+id+'"]').isVisible());await hit('close');
 for(const width of [390,768]){
  await page.setViewportSize({width,height:1000});await hit('format:'+id);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'พอดีจอ '+width);
  if(width===390)await shot('album-format-mobile.png');
  await hit('close');
 }
 assert.deepEqual(errors,[]);
 console.log('PASS album format, sample, results, task photos, progress, template hold, mobile');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
