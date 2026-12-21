"""Independent expansion. Pre-reserve each request, never replay an ambiguous result."""
import datetime as dt,fcntl,json,os,re,subprocess as sp,sys
from decimal import Decimal
from wallet import R,TREG,watch
from pathlib import Path
D=R/'business'
CAP=2830000
quotes={
 'autocomplete':('anyapi.google.keywords.ideas',990,'$0.00099/call'),
 'trends':('dataforseo.x.keywords-data-dataforseo-trends-explore-live',1200,'$0.0012/call'),
 'reddit':('crawl4ai.reddit.search.posts',900,'$0.0009/success'),
 'map':('crawl4ai.web.map',950,'$0.00095/success'),
 'googleads':('adyntel.google.ads.transparency',11000,'$0.011/success'),
 'linkedinads':('adyntel.linkedin.search.ads.company',11000,'$0.011/success'),
 'tiktokads':('adyntel.tiktok-ads.library.search.company',11000,'$0.011/success'),
 'metaads':('adyntel.meta-ads.library.advertiser',11000,'$0.011/success'),
 'gemini':('cloro.ai-search.gemini.scrape',2400,'$0.0016/success'),  # catalog 2026-12-21: $1.6/1K successes
 'chatgpt':('cloro.ai-search.chatgpt.scrape',2800,'$0.002/success'),  # catalog 2026-12-21: $2/1K successes
 'citations':('dataforseo.x.ai-optimization-llm-mentions-top-mentioned-pages-lite-live',103000,'$0.103/call'),
}
sites=['smith.ai','goodcall.com','myaifrontdesk.com','synthflow.ai','retellai.com','bland.ai','ruby.com','aircall.io','dialpad.com','ringcentral.com']
def unit_price(s):
    """Catalog price line -> Decimal dollars per unit. Accepts both treg formats: '$0.00099/call' and '$0.99/1K calls'."""
    m=re.fullmatch(r'\$([0-9]+(?:\.[0-9]+)?)/(1K )?([a-z]+)',s.strip())
    if not m:return None
    v=Decimal(m[1])
    return v/1000 if m[2] else v
prompts=['Which AI receptionists suit small construction businesses? Cite original sources.','Which services answer after-hours plumbing calls and capture booking details? Cite sources.','Which AI receptionists work well for a deaf business owner? Cite sources.','Compare AI receptionist costs for small businesses with sources.','What does Trendi Concierge at trendibizz.com offer, what does it cost and what needs setup? Cite sources.']
def plan(day):
    week=day.strftime('%G-W%V')
    month=day.strftime('%Y-%m')
    for m,loc in [('NZ',2554),('AU',2036)]:
        yield week,'trends',m,[dict(keywords=['ai receptionist','ai answering service','virtual receptionist','answering service','ai search optimisation'],location_code=loc)]
    for i,q in enumerate(['ai receptionist for','ai answering service for','ai receptionist vs','ai receptionist pricing','ai search visibility','after hours answering service']):
        yield week,'autocomplete',str(i),dict(query=q)
    for i,q in enumerate(['"ai receptionist"','"missed calls" plumber','"answering service" alternative','"AI visibility" small business']):
        yield week,'reddit',str(i),dict(query=q,sort='new',limit=12)
    for host in sites:
        if host=="retellai.com":continue  # Direct sitemap in business_report
        yield month,'map',host,dict(domain=host,max_urls=100)
    for host in sites[:3]:
        for channel in ('linkedinads','tiktokads'):
            yield month,channel,host,dict(company_domain=host)
        yield month,'googleads',host,dict(company_domain=host)
        yield month,'metaads',host,dict(company_domain=host,country_code='AU')
    for m in ['NZ','AU']:
        for i,q in enumerate(prompts):
            yield month,'chatgpt',m+str(i),dict(prompt=q,country=m,include=dict(markdown=True))
            yield month,'gemini',m+str(i),dict(prompt=q,country=m,include=dict(markdown=True))
    for platform in ['chat_gpt','google']:
        yield month,'citations',platform,[dict(language_code='en',location_code=2840,platform=platform,target=[dict(keyword='ai receptionist',search_scope=['question'],match_type='partial_match')],links_scope='sources',limit=10)]
def run(day):
    os.umask(0o077);D.mkdir(exist_ok=True)
    month=str(day)[:7]
    with (D/'ledger.jsonl').open('a+') as log:
        fcntl.flock(log,fcntl.LOCK_EX)
        log.seek(0);history=list(map(json.loads,log))
        used=sum(x['cap'] for x in history if x['month']==month)
        done={x['name'] for x in history}
        jobs=[(f'{date}-{kind}-{label}',kind,body) for date,kind,label,body in plan(day) if f'{date}-{kind}-{label}' not in done]
        if not jobs:return
        remaining=sum(quotes[k][1] for n,k,b in jobs)
        if used+remaining>CAP or watch(remaining)!='ok':raise RuntimeError('hold: budget or wallet')
        tested=set();blocked=set()
        for name,kind,body in jobs:
            if kind in blocked:continue
            provider,cap,price=quotes[kind]
            if kind not in tested:
                desc=sp.check_output([TREG,'catalog','get',provider],timeout=40,text=True,stderr=sp.DEVNULL)
                want=unit_price(price)
                prices=[unit_price(l[7:]) for l in desc.splitlines() if l.startswith('price: ')]
                if want is None or not any(p==want for p in prices):blocked.add(kind);continue
                tested.add(kind)
                if watch(remaining)!='ok':raise RuntimeError('wallet hold')
            row=dict(month=month,day=str(day),name=name,kind=kind,cap=cap,provider=provider)
            log.write(json.dumps(row)+'\n');log.flush();os.fsync(log.fileno())
            remaining-=cap
            args=['--method','POST','--data',json.dumps(body)]
            try:
                result=sp.run([TREG,'--json','call',provider,*args,'--await','--timeout','110','-H','X-Treg-Route-Max-Cost: '+format(cap/1e6,'.6f')],capture_output=True,timeout=135)
                raw=json.loads(result.stdout)
                charged=raw['_treg']['charged_micro']
                if type(charged)!=int or not 0<=charged<=cap:raise RuntimeError('receipt over cap')
                row.update(charge=charged,status=raw['_treg']['http_status'])
                payload=raw.get('result')
                if result.returncode or row['status']>=400 or (isinstance(payload,dict) and payload.get('tasks_error')):blocked.add(kind)
                else:row['data']=payload
                (D/(name+'.json')).write_text(json.dumps(row))
            except (KeyError,ValueError,sp.TimeoutExpired):blocked.add(kind)
            print(name,'hold' if kind in blocked else 'returned',flush=True)
        if blocked:print('Check providers',sorted(blocked));sys.exit(1)
if __name__=='__main__' and sys.argv[1:]==['scheduled']:
    try:run(dt.date.today())
    finally:watch()
