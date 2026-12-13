import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {readdir} from 'node:fs/promises';
const browser = await chromium.launch({channel:'chrome',headless:true});
try {
 const base='http://127.0.0.1:18653/';
 const industries=(await readdir('website')).filter(n=>n.startsWith('ai-receptionist-for-'));
 assert.equal(industries.length,6);
 for(const width of [360,1280]){
  const page=await browser.newPage({viewport:{width,height:850}});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',r=>r.request().url().startsWith(base)?r.continue():r.abort());
  for(const file of ['ai-office-cost.html','tools/site-check.html',...industries]){
   await page.goto(base+file,{referer:'https://www.google.com/'});
   await page.evaluate(()=>document.fonts.ready);
   if(file==='ai-office-cost.html'){
    await page.click('#return-check button',{timeout:3000});
    assert.match(await page.innerText('#return-check output'),/71.00.*31.0%.*3/);
    assert.equal(await page.evaluate(()=>JSON.parse(sessionStorage.getItem('trendi.entry.v1')).source),'search');
   } else if(file.startsWith('tools/')){
    const fields=page.locator('#page-review textarea');
    await fields.first().fill('<title>Demo</title><h1>Offer</h1><script type="application/ld+json">{"@type":"Service"}</script>');
    await fields.last().fill('<meta name="robots" content="noindex"><script type="application/ld+json">{</script>');
    await page.click('#page-review button',{timeout:3000});
    const result=await page.innerText('#review-results');
    for(const t of ['Demo','Service','Indexing warning','Invalid JSON syntax']) assert.ok(result.includes(t),t);
   } else assert.ok(await page.locator('main a[href="/owner/trial"]').count());
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),file+' overflow '+width);
  }
  assert.deepEqual(errors,[]);
  console.log('PASS',width);
 }
} finally {await browser.close();}
