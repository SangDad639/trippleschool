// Start-dialog regression checks. Every API request uses disposable in-memory fixtures.
const {chromium}=require('playwright');
const {expect}=require('playwright/test');
const assert=require('node:assert/strict');

const address=process.env.AFFILIATE_TEST_URL;
assert(address,'Set AFFILIATE_TEST_URL to an isolated local test server');
const base=new URL(address);
assert(['127.0.0.1','localhost'].includes(base.hostname),'Only isolated localhost servers are supported');
assert.notEqual(base.port,'8874','The production app must never be used by this test');
const rowId='a'.repeat(32),taskId='b'.repeat(32);
const catalog={templates:[{id:'template',name:'ตัวอย่าง',prompt:'Square advertisement',preview:'assets/thaimart-icon.png'}],styles:[{name:'friendly',text:'Friendly'}]};
function fixture({active=false,pending=false,scheduled=false,mode='running'}={}){
 const row={id:rowId,name:'เพจทดสอบปุ่ม',photo:'',tm:'1'.repeat(32),fb:'2'.repeat(32),ai:'3'.repeat(32),page:'123',
  schedule:{times:['14:00'],lead:60,jitter:0},rule:'',productRules:{terms:'ครัว'},commission:0,repeat:7,
  designs:['template'],styles:['friendly'],custom:'',linkPlacement:'comment',active,waitingForRun:true,events:[]};
 const task={id:taskId,row:rowId,name:row.name,at:'2026-12-18T14:00:00+07:00',stage:'publish',test:!scheduled,publish:true,
  config:structuredClone(row),retryAt:0,running:false};
 return {runtimeMode:mode,revision:0,rows:[row],tasks:pending?[task]:[],accounts:[
  {id:row.tm,service:'tm',name:'Thaimart ทดสอบ',connected:true,pages:[]},
  {id:row.fb,service:'fb',name:'Facebook ทดสอบ',connected:true,pages:[{id:'123',name:row.name}]},
  {id:row.ai,service:'ai',name:'Meta AI ทดสอบ',connected:true,pages:[]},
  {id:'4'.repeat(32),service:'ai',name:'Meta AI สำรอง',connected:true,pages:[]}],presets:[],settings:{template_url:'',thread:''}};
}
function freshCommand(actual,action,publish){
 assert.deepEqual({...actual,requestId:'request-id'},{action,id:rowId,publish,fresh:true,requestId:'request-id'});
 assert.match(actual.requestId,/^[a-f0-9-]{36}$/i);
}

async function withPage(browser,options,body){
 const context=await browser.newContext({viewport:{width:1200,height:850}});
 const page=await context.newPage();
 page.setDefaultTimeout(5000);
 const errors=[],calls=[],state=fixture(options);
 let action=async route=>route.fulfill({status:400,json:{error:'Unexpected test action'}});
 let stateError=false;
 page.on('pageerror',error=>errors.push(error.message));
 await context.route('**/*',async route=>{
  const url=new URL(route.request().url());
  if(url.origin!==base.origin)return route.abort();
  if(url.pathname==='/api/account')return route.fulfill({json:{allowed:true,loggedIn:true,email:'preview@example.com',token:'isolated-test-token'}});
  if(url.pathname==='/api/state')return stateError?route.abort('connectionreset'):route.fulfill({json:{state,token:'isolated-test-token'}});
  if(url.pathname==='/api/catalog')return route.fulfill({json:catalog});
  if(url.pathname==='/api/update'&&route.request().method()==='GET')return route.fulfill({json:{enabled:false,busy:false}});
  if(url.pathname==='/api/product-preview'&&options.rulePreview){
   assert.equal(url.searchParams.get('row'),rowId);
   assert.equal(url.searchParams.get('task'),taskId);
   return route.fulfill({json:options.rulePreview});
  }
  if(url.pathname==='/api/feedback')return route.fulfill({json:{scope:'isolated',messages:[],aiOnline:false,handled:true}});
  if(url.pathname==='/api/action'){
   calls.push(route.request().postDataJSON());
   return action(route,calls.at(-1));
  }
  // No unknown API endpoint may reach the server, even when a new app feature is added.
  if(url.pathname.startsWith('/api/'))throw Error('Unexpected API request '+url.pathname);
  return route.continue();
 });
 try{
  await page.goto(new URL('/#flow',base).href);
  await page.locator('[data-action="play:'+rowId+'"]').click();
  await expect(page.getByRole('heading',{name:'เริ่มงาน · '+state.rows[0].name,exact:true})).toBeVisible();
  await body({page,state,calls,setAction:handler=>{action=handler},failState:()=>{stateError=true},restoreState:()=>{stateError=false}});
  assert.deepEqual(errors,[],'Starting work must not cause unhandled page errors');
 }finally{await context.close()}
}

(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--no-proxy-server','--disable-background-networking']});
 try{
  const rulePreview={items:[{name:'ชั้นวางครัว',price:199,priceMax:199,rate:15,payout:29.85,reason:'ราคาต่ำกว่าที่กำหนด'}]};
  await withPage(browser,{pending:true,rulePreview},async({page,state,calls,setAction})=>{
   const row=state.rows[0],task=state.tasks[0],ruleHold={taskId,token:'test-hold'};
   row.productRules={terms:'ครัว',min:200,rate:15};
   task.stage='search';task.config=structuredClone(row);
   Object.assign(row,{hold:'rules',ruleHold});
   await page.reload();
   await expect(page.locator('#ruleSummary')).toContainText('199 บาท');
   await page.getByRole('button',{name:'ไว้ทีหลัง'}).click();
   await page.locator('.rule-banner button').click();
   await page.locator('dialog footer button.hot').click();
   await expect(page.locator('.product-source')).toContainText('โพสต์จริง');
   await page.locator('[data-action="tryRule:min:199"]').click();
   await expect(page.locator('[data-action="productPreview:pass"]')).toContainText('ผ่านเบื้องต้น 1');
   assert.equal(calls.length,0);
   setAction((route,body)=>{
    assert.equal(body.action,'retryRules');
    assert.deepEqual(body.ruleHold,ruleHold);
    assert.equal(body.productRules.min,199);
    assert.equal(body.productRules.rate,15);
    delete row.hold;delete row.ruleHold;
    return route.fulfill({json:{ok:true,taskId}});
   });
   await page.locator('[data-action="saveRules"]').click();
   await expect(page.locator('dialog')).not.toBeVisible();
   assert.equal(calls.length,1);
  });
  for(const postUrl of ['', 'https://www.facebook.com/123/posts/456', 'javascript:alert(1)', 'https://facebook.com.evil.example/posts/456', 'https://[invalid']){
   await withPage(browser,{pending:true},async({page,state,calls})=>{
    state.rows[0].page='999';
    Object.assign(state.tasks[0],{post_url:postUrl,error:'ยังสลับตัวตนเป็นเพจที่เลือกไม่ได้'});
    if(postUrl.includes('/123/posts/'))Object.assign(state.tasks[0],{stage:'done',error:''});
    await page.reload();
    await page.locator('[data-action="results:'+rowId+'"]').click();
    await expect(page.locator('[data-action="task:'+taskId+'"] small')).toContainText('18 ธ.ค. 2569 · 14:00 น.');
    await page.locator('[data-action="task:'+taskId+'"]').click();
    await expect(page.locator('.task-timing')).toContainText('18 ธ.ค. 2569 · 14:00 น. · เวลาไทย');
    const pageLink=page.getByRole('link',{name:'เปิดหน้าเพจ Facebook'});
    await expect(pageLink).toHaveAttribute('href','https://www.facebook.com/profile.php?id=123');
    await expect(pageLink).toHaveAttribute('target','_blank');
    await expect(pageLink).toHaveAttribute('rel','noopener noreferrer');
    const postLink=page.getByRole('link',{name:'เปิดโพสต์จริง'});
    if(state.tasks[0].stage==='done'){
     await expect(postLink).toHaveAttribute('href',postUrl);
     await expect(page.locator('[data-action="cancelTask:'+taskId+'"]')).toHaveCount(0);
    }else{
     await expect(postLink).toHaveCount(0);
     await expect(page.getByRole('alert')).toHaveText(state.tasks[0].error);
     await expect(page.locator('[data-action="cancelTask:'+taskId+'"]')).toBeVisible();
    }
    await page.setViewportSize({width:390,height:844});
    await expect(pageLink).toBeVisible();
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
    await page.getByRole('button',{name:'ย้อนกลับ',exact:true}).click();
    await expect(page.getByRole('heading',{name:'ผลลัพธ์ · '+state.rows[0].name,exact:true})).toBeVisible();
    await expect(page.locator('[data-action="task:'+taskId+'"]')).toBeVisible();
    assert.equal(calls.length,0,'Viewing publication links must not submit actions');
   });
  }
  console.log('PASS task page links, confirmed post links, publication errors, saved page identity, invalid URLs and mobile layout');
  await withPage(browser,{mode:'settings'},async({page,calls,setAction})=>{
   const text='ขณะนี้เปิดเฉพาะหน้าตั้งค่า คิวงานยังไม่เริ่มทำงาน';
   setAction(route=>route.fulfill({status:400,json:{error:text}}));
   await page.locator('[data-action="test"]').click();
   const notice=page.locator('dialog #modalNotice[role="alert"]');
   await expect(notice).toHaveText(text);
   await expect(notice).toBeVisible();
   assert(await notice.evaluate(el=>{
    const b=el.getBoundingClientRect();
    return el.closest('dialog').open&&el.contains(document.elementFromPoint(b.left+b.width/2,b.top+b.height/2));
   }),'An error is rendered in the modal top layer');
   await expect(page.locator('[data-action="test"]')).toBeEnabled();
   assert.equal(calls.length,1);
   freshCommand(calls[0],'test',false);
  });

  await withPage(browser,{},async({page,state,calls,setAction})=>{
   let release;
   const deferred=new Promise(resolve=>{release=resolve});
   setAction(async route=>{
    await deferred;
    state.rows[0].waitingForRun=false;
    state.rows[0].events=[{at:new Date().toISOString(),text:'เริ่มทดสอบ 1 ครั้ง'}];
    state.tasks=[{id:taskId,row:rowId,test:true,publish:false,stage:'search',running:true,retryAt:0}];
    await route.fulfill({json:{ok:true,taskId,reused:false}});
   });
   await page.locator('[data-action="test"]').click();
   await expect(page.locator('dialog')).toHaveAttribute('aria-busy','true');
   const controls=page.locator('#modal button,#modal select');
   assert((await controls.evaluateAll(elements=>elements.map(el=>el.disabled))).every(Boolean));
   await expect(page.locator('#modalNotice')).toHaveText('กำลังรับคำสั่งเริ่มงาน…');
   await page.locator('[data-action="test"]').evaluate(button=>{button.click();button.click()});
   await page.keyboard.press('Escape');
   await expect(page.locator('dialog')).toBeVisible();
   assert.equal(calls.length,1,'A repeated click while starting cannot enqueue twice');
   release();
   await expect(page.getByRole('heading',{name:'กำลังทำอะไรอยู่',exact:true})).toBeVisible();
   await expect(page.locator('#modalNotice')).toHaveText('เริ่ม Flow ใหม่แล้ว กำลังติดตามงาน');
   await expect(page.locator('.activity-task')).toContainText('ค้นหาสินค้า');
   await expect(page.locator('dialog')).not.toHaveAttribute('aria-busy','true');
   assert.equal(calls.length,1);
  });

  await withPage(browser,{pending:true},async({page,state,calls,setAction})=>{
   setAction(route=>{
    state.rows[0].waitingForRun=false;
    return route.fulfill({json:{ok:true,taskId,reused:true}});
   });
   await expect(page.locator('dialog')).toContainText('มีคิวเดิม');
   await page.locator('[data-action="resume"]').click();
   await expect(page.getByRole('heading',{name:'กำลังทำอะไรอยู่',exact:true})).toBeVisible();
   await expect(page.locator('#modalNotice')).toHaveText('ทำงานเดิมต่อแล้ว');
   assert.deepEqual(calls,[{action:'test',id:rowId,publish:true}]);
   assert.equal(state.tasks.length,1);
   assert.equal(state.tasks[0].id,taskId);
  });

  await withPage(browser,{pending:true,scheduled:true},async({page,state,calls,setAction})=>{
   setAction(route=>{
    state.rows[0].active=true;state.rows[0].waitingForRun=false;
    return route.fulfill({json:{ok:true}});
   });
   await page.locator('[data-action="resume"]').click();
   await expect(page.getByRole('heading',{name:'กำลังทำอะไรอยู่',exact:true})).toBeVisible();
   assert.deepEqual(calls,[{action:'run',id:rowId,publish:false}]);
  });

  await withPage(browser,{pending:true},async({page,state,calls,setAction})=>{
   const replacement='c'.repeat(32);
   setAction(route=>{
    state.tasks[0].stage='cancelled';
    state.tasks.push({id:replacement,row:rowId,test:true,publish:true,stage:'search',running:true,retryAt:0});
    state.rows[0].waitingForRun=false;
    return route.fulfill({json:{ok:true,taskId:replacement,reused:false,fresh:true,cancelledCount:1}});
   });
   await page.locator('[data-action="testPublish"]').click();
   await expect(page.getByRole('heading',{name:'กำลังทำอะไรอยู่',exact:true})).toBeVisible();
   freshCommand(calls[0],'test',true);
   assert.equal(state.tasks[0].stage,'cancelled');
   assert.equal(state.tasks[1].id,replacement);
   await expect(page.locator('.activity-task')).toContainText('ค้นหาสินค้า');
  });

  await withPage(browser,{pending:true},async({page,state,calls,setAction})=>{
   setAction((route,body)=>{
    assert.deepEqual(body,{action:'cancelTask',id:rowId,taskId});
    state.tasks[0].stage='cancelled';state.rows[0].active=false;
    return route.fulfill({json:{ok:true,taskId,stage:'cancelled'}});
   });
   await page.locator('[data-action="close"]').click();
   await page.locator('[data-action="results:'+rowId+'"]').click();
   await page.locator('[data-action="task:'+taskId+'"]').click();
   await page.locator('[data-action="cancelTask:'+taskId+'"]').click();
   await expect(page.locator('dialog')).toContainText('หยุดงานแล้ว');
   assert.equal(calls.length,1);
   await page.locator('[data-action="task:'+taskId+'"]').click();
   assert.equal(await page.locator('[data-action="cancelTask:'+taskId+'"]').count(),0);
  });

  await withPage(browser,{active:true},async({page,state,calls,setAction})=>{
   setAction(route=>{
    state.rows[0].waitingForRun=false;
    return route.fulfill({json:{ok:true}});
   });
   await page.locator('[data-action="run"]').click();
   await expect(page.getByRole('heading',{name:'กำลังทำอะไรอยู่',exact:true})).toBeVisible();
   assert.equal(calls.length,1);
   freshCommand(calls[0],'run',false);
  });

  await withPage(browser,{},async({page,calls,setAction})=>{
   setAction(route=>route.abort('connectionreset'));
   await page.locator('[data-action="test"]').click();
   await expect(page.locator('dialog #modalNotice[role="alert"]')).toContainText('สถานะคิว');
   await expect(page.locator('[data-action="test"]')).toBeEnabled();
   assert.equal(calls.length,1,'A network error cannot automatically repeat a start action');
  });

  await withPage(browser,{},async({page,calls,setAction})=>{
   let release;
   const deferred=new Promise(resolve=>{release=resolve});
   setAction(async route=>{
    await deferred;
    await route.fulfill({json:{ok:true}}).catch(()=>{});
   });
   await page.locator('[data-action="test"]').click();
   await expect(page.locator('dialog #modalNotice[role="alert"]')).toContainText('สถานะคิว',{timeout:15000});
   await expect(page.locator('[data-action="test"]')).toBeEnabled();
   assert.equal(calls.length,1,'A timed-out start is never repeated automatically');
   release();
  });

  await withPage(browser,{},async({page,calls,setAction,failState,restoreState})=>{
   setAction(route=>{
    failState();
    return route.fulfill({json:{ok:true,taskId,reused:false}});
   });
   await page.locator('[data-action="test"]').click();
   await expect(page.locator('dialog #modalNotice[role="alert"]')).toContainText('รับคำสั่งแล้ว');
   await expect(page.locator('dialog #modalNotice')).toContainText('ยังโหลดสถานะล่าสุดไม่ได้');
   assert.equal(calls.length,1,'A refresh failure after acceptance cannot repeat a start');
   const requestId=calls[0].requestId;
   restoreState();
   setAction(route=>route.fulfill({json:{ok:true,taskId,reused:true}}));
   await page.locator('[data-action="test"]').click();
   await expect(page.getByRole('heading',{name:'กำลังทำอะไรอยู่',exact:true})).toBeVisible();
   assert.equal(calls.length,2);
   assert.equal(calls[1].requestId,requestId,'Retrying after a lost state response retains the accepted fresh launch identity');
  });
  await withPage(browser,{},async({page,state,calls,setAction,failState,restoreState})=>{
   await page.locator('#ai').selectOption('4'.repeat(32));
   setAction((route,body)=>{
    if(body.action==='row'){
     state.rows[0].ai=body.value.ai;
     return route.fulfill({json:{ok:true}});
    }
    assert.equal(body.action,'run');state.rows[0].active=true;
    failState();
    return route.fulfill({json:{ok:true,fresh:true}});
   });
   await page.locator('[data-action="run"]').click();
   await expect(page.locator('dialog #modalNotice[role="alert"]')).toContainText('รับคำสั่งแล้ว');
   assert.equal(calls.length,2);
   const requestId=calls[1].requestId;
   restoreState();
   setAction((route,body)=>{
    assert.equal(body.action,'run','A retry must not save the account again on the active Row');
    return route.fulfill({json:{ok:true,fresh:true}});
   });
   await page.locator('[data-action="run"]').click();
   await expect(page.getByRole('heading',{name:'กำลังทำอะไรอยู่',exact:true})).toBeVisible();
   assert.equal(calls.length,3);
   assert.equal(calls[2].requestId,requestId);
  });
  console.log('PASS start modal errors, pending controls, duplicate clicks, accepted task status, reused task, waiting startup, network reset, timeout, accepted action with refresh failure');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
