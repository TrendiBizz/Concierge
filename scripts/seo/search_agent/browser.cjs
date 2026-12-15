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
 await p.goto(base+'/concierge/add-ons');
 const box=p.locator('[data-addon-id="executive_kpi_dashboard"]');
 await box.check();
 assert.equal(await p.locator('.kpi-grid article').count(),5);
 await box.uncheck();
 await p.goto(base+'/concierge-start');
 assert.equal(await p.evaluate(()=>window.trendiEntry().entry_landing),'/ai-office-cost');
 console.log(base,width,'comparison, dashboard, attribution passed');
 await p.close();
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
