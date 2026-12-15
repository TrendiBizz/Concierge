"""One bounded, explicitly authorised research run. Never scheduled. No retries on ambiguous calls."""
import json, subprocess, os, fcntl, hashlib, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from panel import terms
os.umask(0o077)
root=Path.home()/'OpenBot/Shared/trendi-seo/review/pilot-20261216'
markets={'us':2840,'gb':2826,'au':2036,'nz':2554}
domains='smith.ai goodcall.com myaifrontdesk.com synthflow.ai retellai.com bland.ai ruby.com aircall.io dialpad.com ringcentral.com'.split()
def jobs():
    for m,n in markets.items():
        yield 'volume-'+m,'dataforseo.google.keywords.volume',90000,[dict(keywords=list(terms),location_code=n,language_code='en')]
    for host in domains:
        yield 'domain-'+host,'dataforseo.google.domain.ranked_keywords',24000,[dict(target=host,location_code=2840,language_code='en',limit=100)]
    for i,q in enumerate(terms):
        for m in markets:
            yield f'first-{i:03}-{m}','litescrape.google.serp.organic',150,dict(q=q,gl=m,hl='en')
def call(job):
    name,provider,cap,body=job
    path=root/(name+'.json')
    with (root/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        ledger=root/'reservations.jsonl'
        rows=[json.loads(x) for x in ledger.read_text().splitlines()] if ledger.exists() else []
        if any(x['name']==name for x in rows):return
        total=sum(x['cap'] for x in rows)
        if total+cap>3500000:raise RuntimeError('pilot limit')
        if len(rows)%20==0 or not hasattr(call,"wallet"):
            call.wallet=json.loads(subprocess.check_output(['treg','--json','balance'],timeout=25))
        wallet=call.wallet
        if wallet['org_id']!=169323 or min(wallet['balance_micro']-cap-500000,9672817-total-cap)<5500000: raise RuntimeError('credit floor')
        with ledger.open('a') as log:
            log.write(json.dumps(dict(name=name,cap=cap,provider=provider,body=body))+'\n')
            log.flush();os.fsync(log.fileno())
    args=['--method','POST','--data',json.dumps(body)] if isinstance(body,list) or provider.startswith(('serpstat.','cloro.')) else [arg for k,v in body.items() for arg in ('--query',f'{k}={v}')]
    result=subprocess.run(['treg','--json','call',provider,*args,'--await','--timeout','450','-H','X-Treg-Route-Max-Cost: '+format(cap/1e6,'.6f')],capture_output=True,timeout=490)
    if result.returncode:
        print(name,'failed',result.returncode,result.stdout.decode()[:180],flush=True)
        return
    parsed=json.loads(result.stdout)
    path.write_bytes(result.stdout)
    print(name,'returned',len(result.stdout),flush=True)
if __name__=='__main__':
    root.mkdir(parents=True,exist_ok=True)
    batch=list(jobs())
    assert len(batch)==414 and sum(x[2] for x in batch)==660000
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(call,[batch[14]] if sys.argv[1:]==['sample'] else batch[:14] if sys.argv[1:]==['research'] else batch if sys.argv[1:]==['full'] else []))
