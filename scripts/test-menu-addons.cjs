const {chromium}=require('playwright');
const fs=require('node:fs'), assert=require('node:assert/strict');
const cats=require('../api/app/data/addons.json');
(async()=>{
const browser=await chromium.launch({channel:'chrome',headless:true});
try {
const page=await browser.newPage();
page.setDefaultTimeout(3500);
await page.route('**/*',route=>{
 const u=new URL(route.request().url());
 if(u.host!=='local.test') return route.abort();
 const path=u.pathname;
 if(path.startsWith('/api/onboarding/catalog/'))return route.fulfill({json:cats.find(c=>c.catalog_id===path.split('/').pop()+'_addons')});
 const file='website'+(path==='/'?'/index':path);
 for(const ext of ['.html','','/index.html'])if(fs.existsSync(file+ext)&&fs.statSync(file+ext).isFile())return route.fulfill({path:file+ext});
 return route.abort();
});
for(const width of [390,1200,1440]){
 await page.setViewportSize({width,height:900});
 for(const p of ['/','/seo','/concierge']){
 await page.goto('https://local.test'+p);
 if(await page.locator('#menu-btn').isVisible())await page.locator('#menu-btn').click();
 const link=page.locator('nav.main:visible a[href$="#whats-new"]');
 await link.waitFor({state:"visible"});
 const right=await page.locator('nav.main:visible').evaluate(n=>n.getBoundingClientRect().right);
 console.log(p,width,'nav right',right);
 assert(right<=width+1);
 await link.click();
 await page.waitForURL('https://local.test'+(p==='/seo'?'/seo':'/concierge')+'#whats-new');
 assert(await page.locator('#whats-new').isVisible());
 }
}
for(const product of ['concierge','seo']){
 await page.goto('https://local.test/'+product+'/add-ons');
 await page.waitForSelector('[data-addon-id]');
 const total=product==='seo'?15:22;
 const n=await page.locator('[data-addon-id]').evaluateAll(nodes=>{nodes.forEach(n=>n.click());return nodes.length});
 assert.equal(n,total);
 if(product==='concierge'){
 const first=page.locator('.kpi-grid article').first();
 await first.getByLabel('Actual').fill('60');
 await first.getByLabel('Target',{exact:true}).fill('50');
 assert.match(await first.innerText(),/120%/);
 assert(!await page.evaluate(()=>sessionStorage.getItem('trendi_selected_concierge_addons').includes('60')));
 }
 await page.locator('[data-addons] a.btn').click();
 await page.waitForSelector('[data-addon-id]:checked');
 assert.equal(await page.locator('[data-addon-id]:checked').count(),total);
 assert.equal(await page.evaluate(()=>document.querySelector('[data-addons]').closest('form').addonSelection.selected_addons.length),total);
 if(product==='concierge'){
 const box=page.locator('[data-addon-id="executive_kpi_dashboard"]');
 await box.uncheck();
 assert.equal(await page.locator('.kpi-grid').count(),0);
 await box.check();
 assert.equal(await page.locator('.kpi-grid article').count(),5);
 }
 console.log(product,total,'carried to setup');
}
await page.goto('https://local.test/concierge-start?plan=yearly#setup-plan');
assert.equal(await page.locator('#setup-plan').inputValue(),'yearly');
console.log('PASS');
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
