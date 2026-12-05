// Real click-path check of the Studio CRM screens (connect, field mapping, auto-detect, matrix).
// Runs a real local API (test Postgres 127.0.0.1:55433) + the Vite dev server for web/portal, drives Chrome.
// No vendor is contacted: the API process gets a dead HTTPS proxy, and the HubSpot "authorize" click is
// intercepted in the browser before it leaves. usage: scripts/dev/test-db.sh && node QA/verification/studio_crm_screens_browser.cjs
const {spawn, execFileSync} = require('node:child_process');
const fs = require('node:fs'), path = require('node:path'), os = require('node:os');
const {createRequire} = require('node:module');
const req = createRequire('/Users/jo/concierge/vm/nav-test/');
const ROOT = path.resolve(__dirname, '..', '..');
const PY = '/Users/jo/work-staging/venv-concierge/bin/python';
const DSN = 'postgresql://postgres:pw@127.0.0.1:55433/postgres';
const API = 'http://127.0.0.1:18090', UI = 'http://127.0.0.1:15199';
const ENV = {...process.env, PYTHONPATH: ROOT + '/QA/verification/shims',DATABASE_URL: DSN, ADMIN_TOKEN: 'crm-ui-test', HUBSPOT_CLIENT_ID: 'x', HUBSPOT_CLIENT_SECRET: 'y',
  HTTPS_PROXY: 'http://127.0.0.1:9', HTTP_PROXY: 'http://127.0.0.1:9', ALL_PROXY: 'http://127.0.0.1:9', NO_PROXY: '127.0.0.1,localhost'};
const check = (l, ok) => { if (!ok) throw Error('FAIL ' + l); console.log('PASS ' + l); };
const kids = []; let PAGE = null;
const H = {'X-Admin-Token': 'crm-ui-test', 'Content-Type': 'application/json'};
const post = async (p, b, h = H) => { const r = await fetch(API + p, {method: 'POST', headers: h, body: JSON.stringify(b)}); if (!r.ok) throw Error(p + ' ' + r.status + ' ' + await r.text()); return r.json(); };
async function until(fn, ms = 30000) { const t = Date.now(); for (;;) { try { if (await fn()) return; } catch {} if (Date.now() - t > ms) throw Error('timeout'); await new Promise((r) => setTimeout(r, 300)); } }

(async () => {
  execFileSync(PY, ['-c', `import asyncio,asyncpg,pathlib
async def m():
    c=await asyncpg.connect('${DSN}')
    await c.execute('DROP SCHEMA public CASCADE; CREATE SCHEMA public; CREATE EXTENSION IF NOT EXISTS vector')
    await c.execute(pathlib.Path('${ROOT}/api/app/schema.sql').read_text().replace('__DIM__','1536'))
asyncio.run(m())`]);
  kids.push(spawn(PY, ['-m', 'uvicorn', 'app.main:app', '--port', '18090', '--host', '127.0.0.1'], {cwd: ROOT + '/api', env: ENV, stdio: 'ignore'}));
  const cfg = path.join(os.tmpdir(), 'crm-ui-vite.config.mjs');
  fs.writeFileSync(cfg, `import react from '${ROOT}/web/portal/node_modules/@vitejs/plugin-react/dist/index.js';
export default {root:'${ROOT}/web/portal',base:'/studio/',plugins:[react()],server:{port:15199,host:'127.0.0.1',proxy:{'/owner':{target:'${API}',changeOrigin:true,headers:{origin:'${API}'}}}}};`);
  kids.push(spawn(ROOT + '/web/portal/node_modules/.bin/vite', ['--config', cfg], {cwd: ROOT + '/web/portal', stdio: 'ignore'}));
  await until(async () => (await fetch(API + '/owner/version')).status < 500);
  await until(async () => (await fetch(UI + '/studio/')).ok);

  await post('/admin/tenants', {slug: 'crm-ui', name: 'CRM UI', site_url: 'https://crm-ui.example', allowed_origins: []});
  const inv = await post('/admin/tenants/crm-ui/owner-invitations', {email: 'o@crm-ui.example', role: 'owner'});
  const sess = await post('/owner/auth/invite', {token: inv.invitation_token}, {'Content-Type': 'application/json'});
  const token = sess.access_token; check('owner session minted', Boolean(token));
  // seed one connected HubSpot (tokens encrypted by the real vault); nothing leaves this machine
  execFileSync(PY, ['-c', `import asyncio,asyncpg
from app import db,integrations
async def m():
    db._pool=await asyncpg.create_pool('${DSN}')
    t=await db.pool().fetchval("select id from tenants where slug='crm-ui'")
    await integrations._save(t,'hubspot',{'access_token':'a','refresh_token':'r','expires_at':1},account='Test portal 1')
asyncio.run(m())`], {cwd: ROOT + '/api', env: ENV});

  const browser = await req('puppeteer-core').launch({executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new', args: ['--no-sandbox']});
  try {
    const page = await browser.newPage(); PAGE = page; await page.setViewport({width: 1800, height: 1000});
    const errors = []; page.on('pageerror', (e) => errors.push(String(e)));
    await page.setRequestInterception(true);
    const blocked = [];
    page.on('request', (r) => { const u = r.url(); if (!u.startsWith(UI) && !u.startsWith(API) && !u.startsWith('data:') && !u.startsWith('blob:')) { blocked.push(u); r.abort(); } else r.continue(); });
    await page.evaluateOnNewDocument((t) => { try { localStorage.setItem('concierge.token', t); sessionStorage.setItem('concierge.phoneStep', 'skipped'); } catch {} }, token);
    await page.goto(UI + '/studio/', {waitUntil: 'domcontentloaded'});
    const clickText = async (text, tag = 'button') => {
      const h = await page.waitForFunction((t, tg) => [...document.querySelectorAll(tg)].find((b) => b.textContent.trim() === t && !b.disabled), {timeout: 15000}, text, tag);
      await page.evaluate((t2, tg2) => [...document.querySelectorAll(tg2)].find((b) => b.textContent.trim() === t2 && !b.disabled).click(), text, tag);
    };
    // real nav: expand SETTINGS in the sidebar, click Integrations & API
    const nav = async (t) => { const h = await page.waitForFunction((x) => [...document.querySelectorAll('button,[role=tab],a')].find((e) => e.textContent.trim().replace(/[▸▾]/g, '').trim() === x && e.getBoundingClientRect().width > 0), {timeout: 15000}, t).catch(async (e) => { console.error('NAV FAIL', t, JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('*')].filter((e) => /SETTINGS|Integrations/i.test(e.textContent) && e.textContent.length < 40).map((e) => e.tagName + ':' + e.textContent.trim() + ':' + e.children.length + ':' + Math.round(e.getBoundingClientRect().width))))); throw e; }); const box = await page.evaluate((x) => { const e = [...document.querySelectorAll('button,[role=tab],a')].find((e) => e.textContent.trim().replace(/[▸▾]/g, '').trim() === x && e.getBoundingClientRect().width > 0); e.scrollIntoView({block: 'center', inline: 'center'}); const r = e.getBoundingClientRect(); return {x: r.x + r.width / 2, y: r.y + r.height / 2}; }, t); await page.mouse.click(box.x, box.y); await new Promise((r) => setTimeout(r, 400)); };
        await nav('Settings');
    await nav('Integrations & API');
    await page.waitForFunction(() => /Connect your CRM/.test(document.body.innerText), {timeout: 20000}).catch(async (e) => { console.error('PAGE TEXT:', (await page.evaluate(() => location.href + ' ' + document.body.innerText)).replace(/\n+/g, ' | ').slice(700, 2200)); throw e; });
    check('Connect your CRM section renders', true);
    page.on('response', (r) => { if (r.url().includes('/mapping') || r.url().includes('sync-now')) console.log('NET', r.request().method(), r.status(), r.url().slice(-40)); });
    const _wf = page.waitForFunction.bind(page);
    page.waitForFunction = (...a) => _wf(...a).catch(async (e) => { console.error('WAIT FAIL; args:', String(a[0]).slice(0, 90), a.slice(2), 'hits:', JSON.stringify(await page.evaluate(() => (document.body.innerText.match(/.{0,60}(Could not|Request failed|must be|Unknown|saved).{0,80}/g) || []))), 'api:', JSON.stringify(await fetch(API + '/owner/integrations/hubspot/mapping', {headers: {Authorization: 'Bearer ' + token}}).then((r) => r.text()))); throw e; });
    const text = () => page.evaluate(() => document.body.innerText);

    let t = await text();
    for (const n of ['HubSpot', 'Pipedrive', 'Zoho CRM', 'Salesforce', 'Jobber']) check('card for ' + n, t.includes(n));
    check('HubSpot (credentials set) shows Connected + Disconnect', t.includes('Connected') && t.includes('Disconnect HubSpot'));
    check('Pipedrive (no credentials) has NO connect button', !t.includes('Connect Pipedrive') && t.includes('switched off until Trendi adds the Pipedrive'));
    check('Jobber card has no Field mapping button (not connected, and fixed fields)', (await page.$$eval('button', (bs) => bs.filter((b) => b.textContent.trim() === 'Field mapping').length)) === 1);
    check('CRMs are not duplicated in the generic list', (t.match(/Connect Xero|Connect Microsoft/g) || []).length <= 2);

    // field mapping click path
    await clickText('Field mapping');
    await page.waitForSelector('[aria-label="HubSpot field mapping"]', {timeout: 15000});
    const inputs = await page.$$('[aria-label="HubSpot field mapping"] input');
    check('mapping shows 5 fields', inputs.length === 5);
    const phone = await page.waitForSelector('[aria-label="HubSpot field mapping"] input[placeholder="phone"]').catch(() => null);
    const target = phone || inputs[1];
    await target.click({clickCount: 3}); await target.type('mobilephone');
    await clickText('Save mapping');
    await page.waitForFunction(() => /Field mapping saved/.test(document.body.innerText), {timeout: 15000});
    check('mapping save confirmed in UI', true);
    const saved = await (await fetch(API + '/owner/integrations/hubspot/mapping', {headers: {Authorization: 'Bearer ' + token}})).json();
    check('server holds the new mapping (phone -> mobilephone)', saved.mapping.phone === 'mobilephone');
    await clickText('Hide field mapping');

    // sync now (vendor unreachable by design): the click must surface a clear message, not hang
    await clickText('Sync now');
    await page.waitForFunction(() => /Could not sync HubSpot|Synced HubSpot/.test(document.body.innerText), {timeout: 30000});
    check('Sync now click answers in the UI', true);

    // auto-detect
    await clickText('Find my CRM');
    await page.waitForFunction(() => /It is HubSpot|No clear sign/.test(document.body.innerText), {timeout: 30000});
    t = await text();
    check('auto-detect lists HubSpot from the connected integration', t.includes('It is HubSpot'));
    await clickText('It is HubSpot');
    await page.waitForFunction(() => /Your choice/.test(document.body.innerText), {timeout: 15000});
    check('confirming a guess shows Your choice', true);

    // honest matrix
    await clickText('What each CRM really does');
    await page.waitForFunction(() => /Not built or not verified/.test(document.body.innerText), {timeout: 15000});
    t = await text();
    check('matrix shows honest limits (fake only)', /fake/i.test(t) && /Into Concierge/.test(t));

    // disconnect, then Connect (intercepted at the vendor redirect)
    await clickText('Disconnect HubSpot');
    await page.waitForFunction(() => /Disconnected HubSpot/.test(document.body.innerText), {timeout: 15000});
    check('disconnect click confirmed', true);
    await page.waitForFunction(() => [...document.querySelectorAll('button')].some((b) => b.textContent.trim() === 'Connect HubSpot'), {timeout: 15000});
    await clickText('Connect HubSpot');
    await until(async () => blocked.some((u) => u.includes('hubspot.com')), 15000);
    const u = new URL(blocked.find((x) => x.includes('hubspot.com')));
    check('Connect HubSpot sends the browser to HubSpot authorize with a state', u.searchParams.get('client_id') === 'x' && Boolean(u.searchParams.get('state')));
    check('no page errors', errors.length === 0);
    console.log('ALL PASS');
  } finally { await browser.close(); }
})().catch(async (e) => { console.error(e); if (PAGE) { try { console.error('PAGE TEXT:', (await PAGE.evaluate(() => document.body.innerText)).slice(0, 600)); } catch {} } process.exitCode = 1; }).finally(() => kids.forEach((k) => k.kill()));
