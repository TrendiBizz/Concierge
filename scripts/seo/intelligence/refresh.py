"""Narrow weekly location panel and monthly independent AI and referring-domain samples."""
import sys,datetime as dt,subprocess as sp,json,os,fcntl,re
from decimal import Decimal
from pathlib import Path
from wallet import R,TREG,watch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'search_agent'))
from ai_panel import questions
from pilot import domains
def plan(day):
    week=day.strftime('%G-W%V')
    month=day.strftime('%Y-%m')
    for gl,cities in [('NZ',['Auckland','Wellington']),('AU',['Sydney','Melbourne'])]:
        for location in ['',*cities]:
            for i,q in enumerate(['ai receptionist','ai answering service','after hours answering service','ai receptionist for small business','ai receptionist reviews','best ai receptionist pricing']):
                body=dict(gl=gl,hl='en',query=q,pages=1,include=dict(googleGoto=True))
                if location:body['location']=location+(', New Zealand' if gl=='NZ' else ', Australia')
                yield f'{week}-local-{location or gl}-{i}','cloro.google.serp.organic',9200,body
    for i,q in enumerate(questions):
        yield f'{month}-ai-{i:02}','dataforseo.x.serp-google-ai-mode-live-advanced',4000,[dict(language_code='en',location_code=2840,keyword=q)]
    for site in ['trendibizz.com',*domains]:
        yield f'{month}-ref-{site}','serpstat.web.linking_domains.list',25000,dict(method='SerpstatBacklinksProcedure.getRefDomains',id='1',params=dict(query=site,size=50,page=1))
EST={'cloro.google.serp.organic':1200,'dataforseo.x.serp-google-ai-mode-live-advanced':4000,'serpstat.web.linking_domains.list':25000}
def spent(folder,rows,month):
    """Month spend so far: billed amount from receipts; a reservation with no receipt counts at its cap (outcome unknown)."""
    used=0
    for x in rows:
        if x['month']!=month:continue
        try:used+=json.loads((folder/(x['name']+'.json')).read_text())['receipt']['_treg']['charged_micro']
        except (OSError,KeyError,ValueError):used+=x['cap']
    return used
def unit_price(s):
    """Catalog price line -> Decimal dollars per unit. Accepts both treg formats: '$0.00015/success' and '$0.15/1K successes'."""
    m=re.fullmatch(r'\$([0-9]+(?:\.[0-9]+)?)/(1K )?([a-z]+)',s.strip())
    if not m:return None
    v=Decimal(m[1])
    return v/1000 if m[2] else v
def run(day):
    os.umask(0o077)
    folder=R/'panels'
    folder.mkdir(exist_ok=True)
    month=day.strftime('%Y-%m')
    with (folder/'reservations.jsonl').open('a+') as log:
        fcntl.flock(log,fcntl.LOCK_EX)
        log.seek(0)
        rows=[json.loads(x) for x in log]
        done={x['name'] for x in rows}
        used=spent(folder,rows,month)
        jobs=[j for j in plan(day) if j[0] not in done and not (month=='2026-12' and j[0].startswith(month))]
        if not jobs:return
        total=sum(EST[j[1]] for j in jobs)
        if used+total>800000:raise RuntimeError('monthly cap')
        if watch(total)!='ok':raise RuntimeError('insufficient headroom above US$1')
        prices={'cloro.google.serp.organic':'$0.0012/success','dataforseo.x.serp-google-ai-mode-live-advanced':'$0.004/call','serpstat.web.linking_domains.list':'$0.0005/result'}
        for provider in sorted(set(j[1] for j in jobs)):
            desc=sp.check_output([TREG,'catalog','get',provider],text=True,timeout=40,stderr=sp.DEVNULL)
            want=unit_price(prices[provider])
            catalog=[unit_price(l[7:]) for l in desc.splitlines() if l.startswith('price: ')]
            if want is None or not any(p==want for p in catalog):raise RuntimeError('provider price changed')
        failures=0
        try:
            for i,(name,provider,cap,body) in enumerate(jobs):
                if i%5==0 and watch(sum(j[2] for j in jobs[i:]))!='ok':raise RuntimeError('reserve')
                log.write(json.dumps(dict(month=month,name=name,cap=cap,provider=provider))+'\n')
                log.flush();os.fsync(log.fileno())
                result=sp.run([TREG,'--json','call',provider,'--method','POST','--data',json.dumps(body),'--await','--timeout','50','-H','X-Treg-Route-Max-Cost: '+format(cap/1e6,'.6f')],capture_output=True,timeout=70)
                if result.returncode:
                    failures+=1
                    if failures>=3:raise RuntimeError('three provider failures')
                    continue
                raw=json.loads(result.stdout)
                billed=raw['_treg']['charged_micro']
                (folder/(name+'.json')).write_text(json.dumps(dict(input=body,receipt=raw,date=str(day))))
                if not 0<=billed<=cap:raise RuntimeError('unexpected receipt')
            if failures:raise RuntimeError('partial provider coverage')
        finally:watch()
if __name__=='__main__' and sys.argv[1:]==['scheduled-panel']:
    run(dt.date.today())
