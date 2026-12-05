#!/usr/bin/env python3
"""Find fresh (past 24h) questions across ALL Trendi offerings: Jo's method, quote search
"niche" "how do I", Google tools > past 24 hours. Needs a REAL (headed) Chrome: headless gets a
captcha. Window is placed off-screen. Writes outputs/fresh-questions/<date>-<hhmm>.md and keeps
seen.json so the same thread is never offered twice. Never posts anything.
Exit codes: 0 ok, 2 blocked/captcha, 3 zero results (health failure -> cron failure notice).
Usage: fresh_questions.py [--open]   --open = just open the searches in your own browser."""
import sys, json, re, time, pathlib, datetime, urllib.parse
ROOT = pathlib.Path(__file__).resolve().parents[2]; OUT = ROOT / 'outputs/fresh-questions'; OUT.mkdir(parents=True, exist_ok=True)
SEEN = OUT / 'seen.json'
# offering -> (niche phrases, question openers). Phrases are quoted exactly, like in the video.
OFFER = {
 'Concierge (AI receptionist, missed calls, bookings)': (['AI receptionist', 'missed calls', 'answering service', 'after hours calls', 'virtual receptionist'],
     ['how do I', 'any advice', 'can anyone', "what's the best way to", 'has anyone tried', 'anyone use']),
 'SEO and AI visibility': (['not showing up on Google', 'show up in ChatGPT', 'AI search', 'local SEO', 'Google Business Profile'],
     ['how do I', 'any advice', 'can anyone help', 'has anyone']),
 'Pen testing and website security': (['penetration test', 'website hacked', 'security audit small business', 'pen test cost'],
     ['how do I', 'any advice', 'can anyone', 'has anyone']),
}
BAD = ('upwork.', 'fiverr.', 'yelp.', 'blink.new', 'amazon.', 'ebay.', 'pinterest.', 'tiktok.com/discover')
GOOD = ('reddit.com', 'facebook.com/groups', 'quora.com', 'linkedin.com', 'stackexchange.com', 'stackoverflow.com', 'news.ycombinator.com',
        'community.', 'forum', 'discourse', 'whirlpool.net.au', 'geekzone.co.nz', 'x.com', 'twitter.com', 'instagram.com')
def queries():
    for off, (niches, phr) in OFFER.items():
        for n in niches:
            for p in phr[:3]: yield off, f'"{n}" "{p}"'
def url(q): return 'https://www.google.com/search?q=' + urllib.parse.quote_plus(q) + '&tbs=qdr:d&hl=en&num=10'
if '--open' in sys.argv:
    import webbrowser
    for _, q in list(queries())[:8]: webbrowser.open_new_tab(url(q))
    sys.exit(0)
from playwright.sync_api import sync_playwright
seen = json.loads(SEEN.read_text()) if SEEN.exists() else {}
found, blocked, total = {}, 0, 0
JS = """() => [...document.querySelectorAll('a h3')].map(h => { const a = h.closest('a'); let b = a;
  for (let i = 0; i < 4 && b.parentElement; i++) b = b.parentElement;
  return {t: h.innerText, u: a.href, m: b.innerText.replace(/\\n+/g, ' | ').slice(0, 300)}; })"""
with sync_playwright() as p:
    c = p.chromium.launch_persistent_context(str(pathlib.Path.home() / '.cache/trendi-fresh-questions-profile'), channel='chrome', headless=False, locale='en-NZ',
        args=['--window-position=-2400,0', '--window-size=1200,800', '--disable-blink-features=AutomationControlled'])
    pg = c.new_page()
    for off, q in queries():
        try:
            pg.goto(url(q), timeout=30000); pg.wait_for_timeout(1200)
            if '/sorry/' in pg.url: blocked += 1; time.sleep(5); continue
            for r in pg.evaluate(JS):
                total += 1; u = r['u']
                if any(b in u for b in BAD) or not any(g in u for g in GOOD) or u in seen or u in found: continue
                age = re.search(r'(\d+)\s*(minute|hour)s?\s*ago', r['m']); com = re.search(r'(\d+)\+?\s*(comments?|replies|answers?)', r['m'])
                found[u] = dict(off=off, q=q, title=r['t'], url=u, age=age.group(0) if age else '', replies=com.group(0) if com else '', snip=r['m'][:200])
        except Exception as e: print('err', q, str(e)[:80])
        time.sleep(1.5)
    c.close()
now = datetime.datetime.now().strftime('%Y-%m-%d-%H%M')
if blocked >= 6 or total == 0:
    print(f'HEALTH FAIL: blocked={blocked} results={total}'); (OUT / 'LAST_FAILURE.txt').write_text(f'{now} blocked={blocked} results={total}\n'); sys.exit(2 if blocked else 3)
for u in found: seen[u] = now
SEEN.write_text(json.dumps(seen)); (OUT / 'LAST_FAILURE.txt').unlink(missing_ok=True)
L = [f'# Fresh questions {now} (past 24h; {len(found)} new, {total} results read, {blocked} blocked)', '']
for off in OFFER:
    rows = [r for r in found.values() if r['off'] == off]
    L += [f'## {off}', ''] + [f"- {r['age'] or 'age ?'} | {r['replies'] or 'replies ?'} | [{r['title']}]({r['url']})  \n  q: `{r['q']}`" for r in rows] + ['' if rows else '(none new)', '']
(OUT / f'{now}.md').write_text('\n'.join(L)); print('\n'.join(L)); print('->', OUT / f'{now}.md')
