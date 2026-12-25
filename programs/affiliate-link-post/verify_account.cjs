const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const base = new URL(process.env.AFFILIATE_TEST_URL);
assert(base.hostname === '127.0.0.1' && base.port !== '8874');
(async () => {
  const browser = await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1100,height:720}});
    page.setDefaultTimeout(6000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.goto(base.href);
    await page.locator('#loginEmail').waitFor();
    assert.equal((await page.request.get(base+'api/state')).status(),401);
    await page.screenshot({path:'login.png'});
    await page.locator('#loginEmail').fill('preview@example.com');
    await page.locator('#loginPass').fill('example');
    await page.locator('#loginBtn').click();
    await page.getByText('บัญชีนี้ยังไม่มีสิทธิ์ใช้ Thaimart Affiliate Auto').waitFor();
    assert.equal((await page.request.get(base+'api/state')).status(),401);
    await page.locator('#recheck').click();
    await page.locator('#schoolAccount').waitFor();
    assert.equal((await page.request.get(base+'api/state')).status(),200);
    await page.locator('#schoolAccount').click();
    await page.locator('#logout').click();
    await page.locator('#loginEmail').waitFor();
    assert.equal((await page.request.get(base+'api/state')).status(),401);
    await page.setViewportSize({width:360,height:640});
    await page.screenshot({path:'login-mobile.png'});
    await page.locator('#loginEmail').fill('preview@example.com');
    await page.locator('#loginPass').fill('example');
    await page.locator('#loginBtn').click();
    await page.locator('#schoolAccount').waitFor();
    assert.deepEqual(errors, []);
    console.log('PASS login, entitlement recheck, logout and mobile login');
  } finally {
    await browser.close();
  }
})().catch(e => {console.error(e);process.exitCode=1});
