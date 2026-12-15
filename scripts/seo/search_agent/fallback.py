"""One country-specific fallback for failed searches. Keep remaining first-pass reservations free."""
from pilot import call,root,terms,ThreadPoolExecutor
import sys,json
def jobs():
    rows=[json.loads(x) for x in (root/'reservations.jsonl').read_text().splitlines()]
    names={r['name'] for r in rows}
    allowance=3500000-sum(x['cap'] for x in rows)-(400-sum(n.startswith('first-') for n in names))*2000-26000
    for i,q in enumerate(terms):
        for m in ['us','au','gb','nz']:
            cell=f'{i:03}-{m}'
            if 'backup-'+cell in names:continue
            files=[root/(t+cell+'.json') for t in ['first-','retry-','repair_first-','repair_retry-']]
            statuses=[json.loads(f.read_text())['result'].get('tasks',[{'status_code':20000}])[0]['status_code'] for f in files if f.exists()]
            if not statuses or set(statuses)!={40101}:continue
            if allowance<2000:return
            allowance-=2000
            yield 'backup-'+cell,'cloro.google.serp.organic',2000,dict(query=q,gl=m.upper(),hl='en',pages=1,include=dict(googleGoto=True))
if __name__=='__main__' and sys.argv[1:]==['authorised-pilot']:
    with ThreadPoolExecutor(3) as ex:list(ex.map(call,jobs()))
