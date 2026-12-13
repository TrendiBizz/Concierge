import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {TOOL_SEO_DATA} from '../../seo/toolSeoData.js';
const browser=await chromium.launch({channel:'chrome',headless:true});
const base=process.env.BASE_URL||'http://127.0.0.1:18675';
try {
 for(const width of [360,1280]){
  const page=await browser.newPage({viewport:{width,height:820}});
  await page.route('**/*',r=>r.request().url().startsWith(base+'/') ? r.continue():r.abort());
  page.setDefaultTimeout(5000);
  for(const [key,config] of Object.entries(TOOL_SEO_DATA)){
   await page.goto(base+config.slug,{waitUntil:'domcontentloaded'});
   await page.evaluate(()=>document.fonts.ready);
   const faq=page.locator('.tool-seo-wrapper');
   assert.equal(await faq.locator('dt').count(),4);
   for(const tag of ['dt','dd']) {
    const items=faq.locator(tag);
    for(let i=0;i<4;i++){
     assert.ok(await items.nth(i).isVisible(),key);
     assert.equal(await items.nth(i).innerText(),config.faqs[i][tag==='dt'?'question':'answer']);
    }
   }
   if(await page.locator('#analyse').count()){
    const fields=page.locator('#analyse textarea');
    if(key==='competitor-comparison'){
     await fields.first().fill('<title>First page</title><h1>Offer</h1>');
     await fields.last().fill('<title>Second page</title><a href="/">Home</a>');
    }else if(key==='structured-data-check')await fields.first().fill('{"@type":"Organization","name":"Demo"}');
    await page.click('#analyse button');
    const output=await page.innerText('#analysis');
    console.log(width,key,output.slice(0,105));
    if(key==='structured-data-check'){
     assert.match(output,/review missing url/);
     await fields.first().fill('{');
     await page.click('#analyse button');
     assert.match(await page.innerText('#analysis'),/Invalid JSON syntax/);
    }else if(key==='competitor-comparison')assert.match(output,/First page[\s\S]*Second page[\s\S]*Links · 1/);
    else assert.match(output,/Monthly net 364.33 · Annual net 4372.00/);
   }
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),key+' overflow '+width);
  }
  await page.close();
 }
}finally{await browser.close()}
