"""Online-only research. Ledger shared with business.py, separate private receipts."""
import datetime as dt, fcntl, json, os, re, subprocess as sp, sys
from decimal import Decimal
from business import D, CAP, sites
from wallet import R,TREG,watch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'search_agent'))
from panel import terms

OUT=R/'expansion'
DROPS=OUT/'dropped.json'
LIMIT=500000


def dropped():
    """Samples the team decided to drop (e.g. provider 429, already decided no replay). Never retried or reported as issues."""
    try:
        return set(json.loads(DROPS.read_text()))
    except (FileNotFoundError, ValueError):
        return set()
ROUTES={
'intent':('dataforseo.x.dataforseo-labs-google-search-intent-live',20000,'$0.0125/call'),
'links':('seranking.web.backlinks.list',8950,'$0.000179/result'),
'overview':('litescrape.google.serp.ai_overview',150,'$0.00015/success'),
'bing':('cloro.bing.serp.ai_mode',2400,'$0.0016/success'),
'comments':('crawl4ai.reddit.post.comments',900,'$0.0009/success'),
'video':('crawl4ai.youtube.video.captions',1650,'$0.00165/success'),
'search':('perplexity.web.search.fast',1000,'$0.001/call'),
'brands':('dataforseo.x.ai-optimization-llm-mentions-top-mentioned-brands-lite-live',103000,'$0.103/call')}
def read(p):
    return json.loads(p.read_text())
def unit_price(s):
    """Catalog price line -> Decimal dollars per unit. Accepts both treg formats: '$0.00015/success' and '$0.15/1K successes'."""
    m=re.fullmatch(r'\$([0-9]+(?:\.[0-9]+)?)/(1K )?([a-z]+)',s.strip())
    if not m:return None
    v=Decimal(m[1])
    return v/1000 if m[2] else v
def jobs():
    yield 'intent','en',[dict(language_code='en',keywords=list(terms)[:100])]
    yield 'brands','us',[dict(language_code='en',location_code=2840,platform='chat_gpt',target=[dict(keyword='ai receptionist',search_scope=['question'],match_type='partial_match')],limit=10,internal_list_limit=3)]
    for host in sites[:10]:
        yield 'links',host,dict(target=host,mode='domain',limit=50)
    for i,q in enumerate(list(terms)[:100]):
        for gl in ('nz','au'):
            yield 'overview',gl+str(i),dict(q=q,gl=gl,hl='en')
            if i%5==0:
                prompt='Which providers offer '+q+' for small businesses in '+('Australia' if gl=='au' else 'New Zealand')+'? Cite sources.'
                yield 'bing',gl+str(i),dict(prompt=prompt,country=gl.upper(),include=dict(markdown=True))
                if i%10==0:
                    query='"trendibizz.com" OR "Trendi Concierge" -site:trendibizz.com' if i==0 and gl=='au' else prompt
                    yield 'search',gl+str(i),dict(query=query,search_type='fast',max_results=5)
    discussions=read(R/'business.json')['observations']['reddit']
    seen=set()
    for row in discussions:
        m=re.fullmatch(r'https://www.reddit.com/r/\w+/comments/([a-z0-9]+)/[\w-]*/?',row[-1])
        if row[0]=='Potential buying question' and m and m[1] not in seen:
            yield 'comments',m[1],dict(url=row[-1])
            seen.add(m[1])
    videos=set()
    for f in ['business.json','intelligence.json']:
        videos.update(re.findall(r'https://(?:www\.)?(?:youtu.be/|youtube.com/(?:watch\?v=|embed/))([\w-]{11})',(R/f).read_text()))
    for v in sorted(videos)[:20]:
        yield 'video',v,dict(video=v)

def pending(month,history,sample=False):
    counts={k:0 for k in ROUTES}
    done=set()
    for r in history:
        done.add(r['name'])
        if r['month']==month and r.get('programme')=='expansion':
            counts[r['kind']]=counts.get(r['kind'],0)+1
    limits=dict(intent=1,brands=1,links=10,overview=200,bing=40,comments=40,video=20,search=20)
    batch=dict(intent=1,brands=1,links=1,overview=4,bing=1,comments=1,video=1,search=1)
    selected=[]
    drops=dropped()
    for k,label,body in jobs():
        name=month+'-extra-'+k+'-'+label
        if name in done or name in drops or counts[k]>=limits[k] or sum(t==k for t,_,_ in selected)>=(1 if sample else batch[k]):continue
        selected.append((k,name,body))
        counts[k]+=1
        done.add(name)
    return selected

def check(month,history,queue):
    used=[v for v in history if v['month']==month]
    amount=sum(ROUTES[k][1] for k,n,b in queue)
    if amount+sum(v['cap'] for v in used)>CAP or amount+sum(v['cap'] for v in used if v.get('programme')=='expansion')>LIMIT:
        raise RuntimeError('Monthly cap')
    return amount

def run(sample):
    os.umask(0o077)
    OUT.mkdir(exist_ok=True)
    day=str(dt.date.today())
    month=day[:7]
    with (D/'ledger.jsonl').open('a+') as log:
        fcntl.flock(log,fcntl.LOCK_EX)
        log.seek(0)
        history=list(map(json.loads,log))
        queue=pending(month,history,sample)
        remaining=check(month,history,queue)
        print('planned',len(queue),remaining,flush=True)
        failed=set()
        verified=set()
        import time
        deadline=time.monotonic()+115
        for kind,name,body in queue:
            if time.monotonic()>=deadline or str(dt.date.today())!=day:break
            if kind in failed:continue
            provider,cap,price=ROUTES[kind]
            if kind not in verified:
                desc=sp.check_output([TREG,'catalog','get',provider],timeout=35,text=True)
                want=unit_price(price)
                prices=[unit_price(l[7:]) for l in desc.splitlines() if l.startswith('price: ')]
                if want is None or not any(p==want for p in prices):
                    failed.add(kind)
                    continue
                verified.add(kind)
            if watch(remaining)!='ok':raise RuntimeError('Wallet hold')
            row=dict(programme='expansion',month=month,day=day,name=name,kind=kind,cap=cap,provider=provider)
            log.write(json.dumps(row)+'\n')
            log.flush()
            os.fsync(log.fileno())
            remaining-=cap
            args=['--method','POST','--data',json.dumps(body)]
            if kind in ('overview','links'):
                args=[arg for k,v in body.items() for arg in ('--query',k+'='+str(v))]
            try:
                p=sp.run([TREG,'--json','call',provider,*args,'--await','--timeout','90','-H','X-Treg-Route-Max-Cost: '+format(cap/1e6,'.6f')],capture_output=True,timeout=115)
                raw=json.loads(p.stdout)
                charge=raw['_treg']['charged_micro']
                if type(charge)!=int or charge<0:raise RuntimeError('Invalid receipt')
                payload=raw.get('result')
                ok=not p.returncode and 200<=raw['_treg']['http_status']<300 and not (isinstance(payload,dict) and payload.get('tasks_error'))
                if ok and kind=='comments' and isinstance(payload,dict) and isinstance(payload.get('rows'),list):
                    payload={'rows':[{'text':x.get('text','')} for x in payload['rows'] if isinstance(x,dict)]}
                row.update(charge=charge,status=raw['_treg']['http_status'],body=body,ok=ok,data=payload if ok else None)
                (OUT/(name+'.json')).write_text(json.dumps(row))
                if charge>cap:
                    log.write(json.dumps(dict(row,name=name+'-adjust',kind='adjust',cap=charge-cap,data=None,body=None))+'\n')
                    log.flush()
                    os.fsync(log.fileno())
                    raise RuntimeError('Receipt over cap')
                if not ok:failed.add(kind)
            except (KeyError,ValueError,TypeError,sp.TimeoutExpired):
                failed.add(kind)
            print(name,row.get('status'),row.get('charge'),flush=True)
        if failed:raise RuntimeError('Inspect reserved providers '+str(sorted(failed)))
if __name__=='__main__' and sys.argv[1:] in (['sample'],['scheduled']):
    try:run(sys.argv[1]=='sample')
    finally:watch()
