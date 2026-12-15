"""Finish explicit provider gaps in the one-off panel. Reuse the locked ledger."""
import json,sys
from pilot import root,terms,call,markets,ThreadPoolExecutor
from depth import jobs
def recover():
    evidence=json.loads((root.parent/'market.json').read_text())
    observed={(q,m) for m,q,tag,*_ in evidence['ranks'] if tag.startswith('depth')}
    for name,provider,cap,body in jobs():
        if not name.startswith('depth-'):continue
        _,idx,m=name.split('-')
        q=list(terms)[int(idx)]
        if (q,m) not in observed:
            yield f'extended-{idx}-{m}','cloro.google.serp.organic',9200,dict(query=q,gl=m.upper(),hl='en',pages=10,include=dict(googleGoto=True))
    for q,m in evidence['missing']:
        yield f'backup-{list(terms).index(q):03}-{m}','cloro.google.serp.organic',2000,dict(query=q,gl=m.upper(),hl='en',pages=1,include=dict(googleGoto=True))
if __name__=='__main__' and sys.argv[1:]==['authorised-pilot']:
    with ThreadPoolExecutor(2) as pool:list(pool.map(call,recover()))
