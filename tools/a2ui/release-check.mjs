import {chromium} from 'playwright';
import assert from 'node:assert/strict';

const browser = await chromium.launch({channel:'chrome',headless:true});
try {
  const errors = [];
  for (const width of [320,390,768,1024,1366]) {
    const page = await browser.newPage({viewport:{width,height:844},colorScheme:'dark'});
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', r => new URL(r.request().url()).hostname==='127.0.0.1' ? r.continue() : r.abort());
    await page.goto('http://127.0.0.1:18650/');
    await page.evaluate(()=>document.fonts.ready);
    const layout = await page.evaluate(()=>[document.documentElement.scrollWidth,document.body.scrollHeight,document.querySelector('.sequence').getBoundingClientRect().top]);
    console.log(width,layout);
    for (const logo of ['header.site .brand img','footer.site .footer-logo']) {
      assert.equal(await page.locator(logo).evaluate(el => getComputedStyle(el).content),'normal');
    }
    assert.ok(layout[0]<=width && layout[2]<844);
    for (const index of [1,2,0]) {
      await page.locator('.sequence button').nth(index).click({timeout:3500});
      assert.equal(await page.locator('.moment:visible').count(),1);
      assert.ok(await page.locator('.moment').nth(index).isVisible());
    }
    await page.locator('#tour-link').click({timeout:3500});
    assert.ok(await page.locator('.walkthrough-launch').isVisible());
    await page.locator('.walkthrough-launch').click({timeout:3500});
    assert.equal(await page.locator(".actions a").first().getAttribute("href"),"/owner/trial");
    assert.equal(await page.locator(".actions a").first().evaluate(e=>getComputedStyle(e).backgroundColor),"rgb(25, 78, 210)");
    assert.equal(await page.locator('.actions a').nth(1).getAttribute('href'),'/concierge-start');
    await page.close();
  }
  const studio = await browser.newPage();
  studio.on('pageerror', e=>errors.push(e.message));
  await studio.goto('http://127.0.0.1:18651/studio/');
  await studio.waitForTimeout(1300);
  console.log('Login', (await studio.locator('body').innerText()).slice(0,110),errors);
  assert.match(await studio.locator('body').innerText(),/sign in|email/i);
  await studio.route('**/owner/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path.startsWith('/owner/dashboard')) return route.fulfill({status:402,json:{detail:'Check access under Billing.'}});
    const data = path === '/owner/billing/status'
      ? {licence:'trial',enabled:true,used:100,limit:100,access_until:'2030-01-01T00:00:00Z'}
      : path === '/owner/onboarding/progress' ? {launched_at:'2026-01-01',needs_setup:false,app_installed_at:"2026-01-01"}
      : path === '/owner/me' ? {role:'owner',name:'Demo'} : [];
    return route.fulfill({json:data});
  });
  await studio.evaluate(()=>localStorage.setItem('concierge.token','cookie'));
  await studio.reload();
  await studio.waitForTimeout(900);
  console.log('Studio state', (await studio.locator('body').innerText()).slice(0,230), errors);
  const settings = studio.locator('.c-nav-label[aria-expanded="false"]').last();
  if (await settings.count()) await settings.click({timeout:3000});
  const billing = studio.locator('button.c-nav-item').filter({hasText:'Billing and invoices'});
  await billing.click({timeout:5000});
  await studio.waitForTimeout(550); console.log((await studio.locator("main").innerText()).slice(0,340), errors);
  await studio.getByText(/Chat and voice starts are blocked/).waitFor({timeout:5000});
  await studio.getByText(/Upgrade with your owner email/).waitFor({timeout:5000});
  console.log('Billing cap and upgrade controls verified', errors);
  assert.deepEqual(errors,[]);
} finally { await browser.close(); }
