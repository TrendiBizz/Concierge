const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const live = process.argv.includes('--live');
let base = 'https://trendibizz.com';
// Chromium downloads bypass page routing. Serve only the two local worksheets.
const server = require('node:http').createServer((req,res)=>{
  if (!/^\/downloads\/(customer-enquiry|after-hours-call-plan)\.csv$/.test(req.url)) {
    res.writeHead(404).end();
    return;
  }
  res.writeHead(200,{'Content-Type':'text/csv'});
  res.end(fs.readFileSync('website'+req.url));
});

async function exercise(browser, width) {
  const page = await browser.newPage({viewport:{width,height:844}, reducedMotion:'reduce'});
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== base || route.request().method() !== 'GET') return route.abort();
    if (live || url.pathname.startsWith('/downloads/')) return route.continue();
    const file = 'website' + url.pathname;
    for (const ext of ['.html','','/index.html']) {
      if (fs.statSync(file + ext,{throwIfNoEntry:false})?.isFile()) return route.fulfill({path:file+ext});
    }
    return route.abort();
  });
  async function visit(slug) {
    const response = await page.goto(base + '/' + slug);
    assert.equal(response.status(),200);
  }
  async function save(control, name) {
    await control.scrollIntoViewIfNeeded();
    assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1),name+' overflow');
    if(process.env.DOWNLOAD_SHOTS) await page.screenshot({path:path.join(process.env.DOWNLOAD_SHOTS,name+width+'.png')});
    const [download] = await Promise.all([page.waitForEvent('download'),control.click()]);
    assert.equal(download.suggestedFilename(),name+'.csv');
    const content = fs.readFileSync(await download.path(),'utf8');
    assert(content.startsWith('\uFEFF'),name);
    const events = await page.evaluate(()=>window.dataLayer.filter(x=>x[1]==='csv_download_click').map(x=>x[2]));
    assert.deepEqual(events,[{page_location:page.url().split(/[?#]/)[0]}]);
    console.log(width,name,content.length);
    return content;
  }
  for (const [slug,name,example] of [
    ['after-hours-answering','after-hours-call-plan','Estimator'],
    ['ai-answering-service','customer-enquiry','Deck replacement']
  ]) {
    await visit(slug);
    const csv = await save(page.locator('a[download]'),name);
    assert(csv.includes(example));
    assert.equal(csv,fs.readFileSync('website/downloads/'+name+'.csv','utf8'));
    assert.equal(await page.locator('[data-updated]').getAttribute('data-updated'),'2026-12-31');
  }
  await visit('tools/ai-receptionist-roi-calculator');
  await page.locator('#analyse button').click();
  const report = page.locator('#analysis button');
  const roi = await save(report,'receptionist-roi');
  assert(roi.includes('"Weekly calls","40"') && roi.includes('"Annual net","4372"'),roi);
  await page.locator('#analyse input').first().fill('0');
  assert.equal(await report.count(),0);
  await visit('tools/missed-call-cost-calculator');
  await page.locator('#mc-missed').fill('5');
  await page.locator('#mc-value').fill('200');
  await page.locator('#mc-close').fill('25');
  const lost = await save(page.locator('#mc-report button'),'missed-call-estimate');
  assert(lost.includes('"Annual potential loss","13000"'),lost);
  await page.locator('#mc-value').fill('');
  assert.equal(await page.locator('#mc-report button').count(),0);
  await visit('tools/competitor-comparison');
  const boxes = page.locator('#analyse textarea');
  await boxes.first().fill('<title>=2+2</title><h1>One, "quoted"</h1><a href="/">Home</a>');
  await boxes.last().fill('<title>Page B</title><h2>Two</h2><script type="application/ld+json">{"@type":"Service"}</script>');
  await page.locator('#analyse button').click();
  const comparison = await save(report,'page-comparison');
  assert(comparison.includes('"Title","\'=2+2","Page B"') && comparison.includes('One, ""quoted""') && comparison.includes('Service × 1'),comparison);
  await visit('tools/robots-ai-check');
  await page.locator('.paste-option summary').click();
  const rules = page.locator('#robots-form textarea');
  await rules.fill('User-agent: Googlebot\nDisallow: /\nAllow: /help\nUser-agent: Bingbot\nAllow: /');
  await page.locator('#robots-form button').click();
  const audit = await save(page.locator('#robots-out button'),'crawler-audit');
  assert(audit.includes('"disallow: /","Blocked","partial"') && audit.includes('"allow: /","Allowed"') && audit.includes('"Unknown","unknown"'),audit);
  assert.equal(audit.trim().split('\n').length,17);
  await rules.fill('User-agent: *\nAllow: /');
  assert.equal(await page.locator('#robots-out button').count(),0);
  assert.deepEqual(errors,[]);
  await page.close();
}

(async()=>{
  const browser = await chromium.launch({channel:'chrome',headless:true});
  if (!live) {
    await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
    base = 'http://127.0.0.1:'+server.address().port;
  }
  try { for(const width of [390,1440]) await exercise(browser,width); }
  finally { if (!live) server.close(); await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
