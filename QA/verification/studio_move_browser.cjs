// Live check: Studio on https://trendibizz.com/studio/ and the sign-in carry-over from the old host.
// usage: node QA/verification/studio_move_browser.cjs <link file> <second link file>  (two one-use #invite= links)
// Mint the link with: KEY=./Concierge ./scripts/vps/make-tester-logins.sh test-acme-construction
// Never prints a token.
const fs = require('node:fs');
const {createRequire} = require('node:module');
const req = createRequire('/Users/jo/concierge/vm/nav-test/');
const link = fs.readFileSync(process.argv[2], 'utf8').trim();
const link2 = fs.readFileSync(process.argv[3], 'utf8').trim();
const NEW = 'https://trendibizz.com', OLD = 'https://concierge.trendibizz.com';
const check = (label, ok) => { if (!ok) throw Error('FAIL ' + label); console.log('PASS ' + label); };
const token = (page) => page.evaluate(() => { try { return localStorage.getItem('concierge.token') || ''; } catch { return ''; } });
const settle = (page) => page.waitForFunction(() => document.querySelector('#root')?.children.length > 0, {timeout: 20000});

(async () => {
  const browser = await req('puppeteer-core').launch({executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new'});
  try {
    // 1. invitation on the new host signs in
    const a = await (await browser.createBrowserContext()).newPage();
    const errors = []; a.on('pageerror', (e) => errors.push(e.message));
    await a.goto(link, {waitUntil: 'networkidle2'});
    await a.waitForFunction(() => Boolean(localStorage.getItem('concierge.token')), {timeout: 20000});
    check('invite link signs in on ' + new URL(a.url()).host, new URL(a.url()).host === 'trendibizz.com');
    await a.waitForFunction(() => localStorage.getItem('concierge.token') === 'cookie', {timeout: 20000});
    check('storage holds only the word cookie, not the session', (await token(a)) === 'cookie');
    check('scripts cannot see the session cookie', !(await a.evaluate(() => document.cookie)).includes('concierge_session'));
    const jar = (await a.cookies()).find((c) => c.name === 'concierge_session');
    check('session cookie is HttpOnly, Secure, SameSite=Strict', Boolean(jar && jar.httpOnly && jar.secure && jar.sameSite === 'Strict'));
    const me = await a.evaluate(async () => (await fetch('/owner/me', {headers: {Authorization: 'Bearer cookie'}})).status);
    check('Studio API answers on the main site (/owner/me ' + me + ')', me === 200);
    check('no page errors on the new host', errors.length === 0);

    // 2. a browser signed in on the OLD host is carried across, still signed in, token not in the URL
    const ctx = await browser.createBrowserContext();
    const b = await ctx.newPage();
    await b.goto(OLD + '/studio/install', {waitUntil: 'domcontentloaded'});
    check('old install page redirects to the main site', b.url().startsWith(NEW + '/studio/install'));
    await b.goto(OLD + '/owner/version', {waitUntil: 'domcontentloaded'});
    // a session saved on the old host before the move: a real token in localStorage
    const session = await b.evaluate(async (t) => (await (await fetch('/owner/auth/invite', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({token: t})})).json()).token, link2.split('#invite=')[1]);
    check('old-style session minted on the old host', Boolean(session) && session !== 'cookie');
    await b.evaluate((t) => localStorage.setItem('concierge.token', t), session);
    const hops = []; b.on('framenavigated', (f) => { if (f === b.mainFrame()) hops.push(f.url()); });
    await b.goto(OLD + '/studio/', {waitUntil: 'networkidle2'});
    await b.waitForFunction(() => location.host === 'trendibizz.com' && localStorage.getItem('concierge.token') === 'cookie' && !location.hash, {timeout: 20000});
    check('old address lands on ' + b.url() + ', signed in via cookie', b.url() === NEW + '/studio/');
    check('session token never appeared in a URL', hops.every((u) => !u.includes(session)));
    await settle(b);
    check('Studio shows the workspace, not the sign-in form', !(await b.$('input[type="email"]')));

    // 3. signed out on the old host: lands on the new sign-in page
    const c = await (await browser.createBrowserContext()).newPage();
    await c.goto(OLD + '/studio/', {waitUntil: 'networkidle2'});
    await c.waitForFunction(() => location.host === 'trendibizz.com', {timeout: 20000});
    check('signed-out visitor on the old address lands on ' + c.url(), c.url().startsWith(NEW + '/studio/'));

    // 4. installed-app manifest and service worker belong to the new host
    const manifest = await a.evaluate(async () => (await fetch('/studio/manifest.webmanifest')).json());
    check('app manifest scope /studio/ on the main site', manifest.scope === '/studio/' && manifest.start_url.startsWith('/studio/'));
    const sw = await a.evaluate(async () => (await fetch('/studio/sw-v2.js')).status);
    check('service worker served on the main site', sw === 200);
  } finally { await browser.close(); }
})().catch((e) => { console.error(e.message); process.exit(1); });
