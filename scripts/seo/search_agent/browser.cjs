const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
 const local=process.argv.includes('--local');
 const base=local?'https://local.test':'https://trendibizz.com';
 for(const width of [390,1440]){
 const p=await browser.newPage({viewport:{width,height:900}});
 p.setDefaultTimeout(10000);
 await p.route('**/*',route=>{
   const u=new URL(route.request().url());
   if(route.request().method()!=='GET'||u.origin!==base)return route.abort();
   if(!local)return route.continue();
   if(u.pathname.startsWith('/api/onboarding/catalog/'))return route.fulfill({json:require('../../../api/app/data/addons.json')[0]});
   const f='website'+u.pathname;
   for(const ext of ['.html','','/index.html'])if(fs.existsSync(f+ext)&&fs.statSync(f+ext).isFile())return route.fulfill({path:f+ext});
   return route.abort();
 });
 await p.goto(base+'/ai-office-cost#plan-compare');
 const result=p.locator('#plan-compare output');
 assert.match(await result.innerText(),/70\.00.*199\.00/);
 await p.locator('#plan-compare input').first().fill('10');
 assert.match(await result.innerText(),/30\.00/);
 await p.locator('#plan-compare input').first().fill('-1');
 assert.match(await result.innerText(),/valid/);
 await p.goto(base+'/seo#search-workbench');
 const report=p.locator('#report-totals');
 await p.locator('#report-example').click();
 assert.match(await report.innerText(),/Position improved by 6/);
 assert.match(await report.innerText(),/CTR 3%/);
 const download=p.waitForEvent('download',{timeout:5000});
 await p.locator('#report-export').click();
 assert.match((await download).suggestedFilename(),/search-performance/);
 await p.locator('#report-fields input').nth(11).fill('1001');
 assert(await p.locator('#report-export').isDisabled());
 await p.locator('#report-clear').click();
 assert.match(await report.innerText(),/unknown/);
 assert.equal(await p.locator('#research-centre details').count(),19);
 const tools=p.locator('#search-workbench details');
 assert.equal(await tools.count(),8);
 for(let i=0;i<8;i++){
   const tool=tools.nth(i);
   await tool.locator('summary').click();
   const inputs=tool.locator('input,textarea');
   if(i===2){
     await inputs.nth(0).fill('Trendi');
     await inputs.nth(1).fill('trendibizz.com');
     await inputs.nth(2).fill('Trendi https://example.org\nhttps://trendibizz.com/seo');
     assert.match(await tool.locator('output').innerText(),/Answers checked: 2. Brand text: 1. Links to the domain: 1/);
   }else if(i>=3&&i<=5){
     await inputs.first().check();
     assert.match(await tool.locator('output').innerText(),/^1 of/);
   }else if(i===6){
     for(const [ix,val] of ['2.5','200','0.1'].entries())await inputs.nth(ix).fill(val);
     assert.equal((await tool.locator('output').innerText()).split('good').length,4);
   }else if(i===7){
     await inputs.first().fill('booking');
     await tool.locator('select').selectOption('Concern');
     assert.match(await tool.locator('output').innerText(),/issue with booking/);
   }else assert.match(await tool.locator('output').innerText(),i===0?/2.5 potential/:/15.0 clicks/);
 }
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await p.goto(base+'/concierge/add-ons');
 const box=p.locator('[data-addon-id="executive_kpi_dashboard"]');
 await box.check();
 assert.equal(await p.locator('.kpi-grid article').count(),5);
 await box.uncheck();
 await box.check();
 await box.uncheck();
 assert.equal(await p.evaluate(()=>window.dataLayer.filter(x=>x[1]==='addon_selected').length),1);
 await p.goto(base+'/concierge-start');
 assert.equal(await p.evaluate(()=>window.trendiEntry().entry_landing),'/ai-office-cost');
 console.log(base,width,'comparison, dashboard, attribution passed');
 await p.close();
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
