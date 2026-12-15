"""Reproduce public HTTP checks. Browser-only checks are never silently counted as passed."""
import json, sys, requests, datetime, pathlib
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
base='https://trendibizz.com'
def check(c):
    try:
        r=requests.get(base+c['path'],timeout=20)
        passed=r.status_code==200 and r.url==base+c.get('redirect_to',c['path'])
        if 'redirect_to' in c: passed=passed and bool(r.history) and r.history[0].status_code in [301,308]
        if 'contains' in c:passed=passed and c['contains'] in r.content.decode('utf8')
        if 'items' in c:passed=passed and len({a['id'] for a in r.json()['addons']})==c['items']
        return [c['path'],bool(passed),r.status_code,r.url]
    except Exception as ex:
        return [c['path'],False,type(ex).__name__]
if __name__=='__main__':
    local=json.loads((pathlib.Path(__file__).resolve().parents[3]/'website/search-review.json').read_text())
    live=requests.get(base+'/search-review.json',timeout=25).json()
    if live!=local:raise SystemExit('Published check definitions differ from release')
    with ThreadPoolExecutor(4) as pool:
        rows=list(pool.map(check,[c for c in live['checks'] if 'browser' not in c]))
    out=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),checks=rows,passed=sum(x[1] for x in rows),attempted=len(rows),total=len(live['checks']))
    print(json.dumps(out))
    sys.exit(out['passed']!=out['attempted'])
