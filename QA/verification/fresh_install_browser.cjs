// Live check: every invitation is a brand-new install; app_installed_at is the server's answer.
// usage: node QA/verification/fresh_install_browser.cjs <link file> <second link file> <shots dir>
// Mint links: KEY=./Concierge ./scripts/vps/make-tester-logins.sh test-acme-construction. Never prints a token.
const fs = require('node:fs');
const {createRequire} = require('node:module');
const req = createRequire('/Users/jo/concierge/vm/nav-test/');
const [link, link2, shots] = [process.argv[2], process.argv[3], process.argv[4]].map((v, i) => i < 2 ? fs.readFileSync(v, 'utf8').trim() : v);
const check = (label, ok) => { if (!ok) throw Error('FAIL ' + label); console.log('PASS ' + label); };
const progress = (p) => p.evaluate(async () => (await (await fetch('/owner/onboarding/progress', {headers: {Authorization: 'Bearer cookie'}})).json()));
const text = (p) => p.evaluate(() => document.body.innerText);
(async () => {
  const browser = await req('puppeteer-core').launch({executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new'});
  try {
    // A: clean browser
    const a = await (await browser.createBrowserContext()).newPage();
    await a.setViewport({width: 1280, height: 900});
    await a.goto(link, {waitUntil: 'networkidle2'});
    await a.waitForFunction(() => document.body.innerText.includes('Start by putting Concierge on your phone'), {timeout: 25000});
    check('A: first screen is the phone step', true);
    await a.screenshot({path: shots + '/1-phone-first-clean-browser.png'});
    const pa = await progress(a);
    check('A: server app_installed_at is null', pa.app_installed_at === null);
    await a.evaluate(() => [...document.querySelectorAll('button')].find((b) => /Next/.test(b.innerText)).click());
    await a.waitForFunction(() => /Quick Setup/i.test(document.body.innerText) && !document.body.innerText.includes('Start by putting'), {timeout: 20000});
    check('A: Next goes to Quick Setup', true);
    await a.screenshot({path: shots + '/2-quick-setup-after-next.png'});

    // B: browser with leftovers from an earlier invite on the same origin
    const b = await (await browser.createBrowserContext()).newPage();
    await b.setViewport({width: 1280, height: 900});
    await b.goto('https://trendibizz.com/404.html', {waitUntil: 'domcontentloaded'});
    await b.evaluate(() => { localStorage.setItem('concierge.tour', 'done'); sessionStorage.setItem('concierge.phoneStep', 'skipped'); });
    check('B: leftovers planted', await b.evaluate(() => localStorage.getItem('concierge.tour') === 'done' && sessionStorage.getItem('concierge.phoneStep') === 'skipped'));
    await b.goto(link2, {waitUntil: 'networkidle2'});
    await b.waitForFunction(() => document.body.innerText.includes('Start by putting Concierge on your phone'), {timeout: 25000});
    check('B: leftover browser memory still starts fresh at the phone step', true);
    await b.screenshot({path: shots + '/3-phone-first-dirty-browser.png'});
    const pb = await progress(b);
    check('B: app_installed_at still null (no standalone app reported in)', pb.app_installed_at === null);
    // ACME is seeded with a name, website and knowledge, so needs_setup is false by design (api needs_setup()); the phone step is gated by app_installed_at, not by needs_setup.
    console.log('INFO B: needs_setup=' + pb.needs_setup + ' identity=' + pb.auto_checks.identity + ' knowledge_docs=' + pb.auto_checks.knowledge_docs);
    await b.reload({waitUntil: 'networkidle2'});
    await b.waitForFunction(() => document.querySelector('#root')?.children.length > 0);
    await b.screenshot({path: shots + '/4-after-reload-same-tab.png'});
    console.log('after reload, phone step shown: ' + (await text(b)).includes('Start by putting'));
  } finally { await browser.close(); }
})().catch((e) => { console.error(e.message.replace(/invite=[A-Za-z0-9_-]+/g, 'invite=...')); process.exit(1); });
