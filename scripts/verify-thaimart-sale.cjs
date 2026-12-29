const assert = require('node:assert/strict');
const { chromium } = require('playwright');

(async () => {
  const { preview } = await import('vite');
  const web = await preview({ configFile:false, preview: { host:'127.0.0.1', port: 0 } });
  const base = 'http://127.0.0.1:'+web.httpServer.address().port;
  const browser = await chromium.launch({ channel:'chrome', headless:true });
  try {
    for (const mode of ['guest', 'missing', 'buyer', 'pending', 'rejected', 'owned', 'annual']) {
      const mobile = ['guest','buyer','annual'].includes(mode);
      const page = await browser.newPage({viewport:{width:mobile?390:1280,height:850}});
      const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      page.setDefaultTimeout(7000);
      if (mode !== 'guest') await page.addInitScript(()=>localStorage.setItem('auth_token','local-test'));
      let downloads=0, submissions=0;
      const paid = ['owned','annual'].includes(mode);
      await page.route('**/*',async route=>{
        const u=new URL(route.request().url());
        if(u.origin!==base)return route.abort();
        if(!u.pathname.startsWith('/api/'))return route.continue();
        let json={};
        if (u.pathname==='/api/auth/me') json={id:42,email:'buyer@example.com',isApproved:true,isYearlyMember:mode==='annual'};
        if(u.pathname.endsWith('/affiliate-link-post/product')) json={slug:'affiliate-link-post',courseId:75,name:'Thaimart Affiliate Auto',price:990,discountPrice:null,owned:paid,isFree:false,autoApprove:true,downloadReady:mode!=='missing',enrollment:submissions?{status:'pending'}:['pending','rejected'].includes(mode)?{status:mode}:null};
        if(u.pathname.endsWith('/affiliate-link-post/download')){downloads++;json={url:base+'/mock-download'};}
        if(u.pathname.endsWith('/subscription/plans'))json={plans:[]};
        if(u.pathname==='/api/courses')json=[];
        if(u.pathname.includes('/enrollments/') && route.request().method()==='POST') {
          if(mode!=='buyer'||u.pathname!=='/api/enrollments/75/enroll'||!route.request().postDataBuffer()?.includes('name="slip"')) errors.push('unexpected enrollment');
          submissions++;
          json={status:'pending'};
        }
        return route.fulfill({json});
      });
      await page.goto(base+'/programs/affiliate-link-post#pricing');
      const area=page.locator('#pricing');
      await page.getByText(/^Windows · v\d+\.\d+\.\d+$/).waitFor();
      assert.doesNotMatch(await page.locator('main').innerText(),/coming soon|เตรียมเปิดตัว/i);
      if(mode==='missing'){
        await area.getByText(/ยังไม่เปิดรับชำระเงิน/).waitFor();
        assert.equal(await area.locator('a').count(),0);
        assert.doesNotMatch(await area.innerText(),/ซื้อขาด|สมัครรายปี/);
      } else {
        if(!paid) await area.getByText(/1,059\.30/).waitFor();
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
        if(paid){
          await area.getByRole('button',{name:'ดาวน์โหลดสำหรับ Windows'}).click();
          await page.waitForURL('**/mock-download');
        }else if(['pending','rejected'].includes(mode)){
          await area.getByRole('button',{name:'ส่งสลิปใหม่'}).waitFor();
        }else{
          await area.getByRole('button',{name:'ซื้อขาด 990 บาท'}).click();
          if(mode==='guest') await page.waitForURL('**/login?redirect=**');
          else {
            const dialog=page.getByRole('dialog');
            await dialog.getByRole('heading',{name:'ซื้อ Thaimart Affiliate Auto'}).waitFor();
            assert.match(await dialog.innerText(),/1,059\.30/);
            await dialog.locator('input[type=file]').setInputFiles('public/programs/affiliate-link-post/thaimart-icon.png');
            await dialog.getByRole('button',{name:'ยืนยัน',exact:true}).click();
            await area.getByText('ส่งสลิปแล้ว รอตรวจสอบ',{exact:true}).waitFor();
          }
        }
      }
      assert.equal(downloads,paid?1:0);
      assert.equal(submissions,mode==='buyer'?1:0);
      assert.deepEqual(errors,[]);
      console.log('PASS',mode);
      await page.close();
    }
  }finally{await browser.close();web.httpServer.close(); }
})().catch(e=>{console.error(e);process.exit(1)});
