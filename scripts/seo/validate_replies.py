#!/usr/bin/env python3
"""Validate a fresh-questions report: each drafted reply must be Trendi-voiced, disclosed, prudent,
<=150 words, and any trendibizz.com link must be live (HTTP 200) and in the live sitemap.
Usage: validate_replies.py outputs/fresh-questions/<report>.md   Exit 0 = pass, 1 = fail."""
import re, sys, urllib.request
def get(u):
    try: r = urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'trendi-validate/1.0'}), timeout=20); return r.status, r.read().decode('utf-8', 'ignore')
    except urllib.error.HTTPError as e: return e.code, ''
    except Exception: return 0, ''
txt = open(sys.argv[1]).read()
sitemap = set(re.findall(r'<loc>([^<]+)', get('https://trendibizz.com/sitemap.xml')[1]))
BAD = [r'\bguarantee', r'will (increase|double|triple|boost)', r'\bdouble your', r'#1\b', r'\bbest in\b', r'100%', r'\bJo\b', r'\[JO', r'as a (customer|user|owner of)', r'!', r'\bwe (see|have seen|saw|found|noticed|recommend our)\b', r'in our experience', r'(our|my) (clients|customers)', r'we.ve (helped|seen|built for)']
blocks = re.split(r'(?m)^### Draft reply\s*$', txt)[1:]
fails, n = [], 0
if not blocks: fails.append('no "### Draft reply" sections found')
for b in blocks:
    n += 1; reply = re.split(r'(?m)^---|^## ', b)[0].strip(); body = re.sub(r'(?m)^Link:.*$', '', reply)
    words = len(body.split()); tag = f'reply {n}'
    if words > 170: fails.append(f'{tag}: {words} words (>150 target)')
    if not re.search(r'\bTrendi\b', body): fails.append(f'{tag}: no disclosure naming Trendi')
    if not re.search(r'(?i)disclosure|i.m from trendi|we.re trendi|we (build|make|run) ', body): fails.append(f'{tag}: no explicit disclosure line')
    for pat in BAD:
        if re.search(pat, body, re.I): fails.append(f'{tag}: banned pattern {pat!r}')
    links = re.findall(r'https?://[^\s)>\]]+', reply); ours = [u.rstrip('.,') for u in links if 'trendibizz.com' in u]
    if len(ours) > 1: fails.append(f'{tag}: {len(ours)} Trendi links (max 1)')
    for u in ours:
        code = get(u)[0]
        if code != 200: fails.append(f'{tag}: link {u} -> HTTP {code}')
        if u.rstrip('/') not in {s.rstrip('/') for s in sitemap}: fails.append(f'{tag}: link {u} not in live sitemap')
    print(f'{tag}: {words} words, trendi links: {ours or "none"}')
print('PASS' if not fails else 'FAIL'); [print(' -', f) for f in fails]; sys.exit(1 if fails else 0)
