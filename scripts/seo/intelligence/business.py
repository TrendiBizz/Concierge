"""Independent expansion. Pre-reserve each request, never replay an ambiguous result."""
import datetime as dt,fcntl,json,os,subprocess as sp,sys
from wallet import R,TREG,watch
from pathlib import Path
D=R/'business'
CAP=2830000
quotes={
 'maps':('crawl4ai.google.serp.maps',230,'$0.00023/success'),
 'autocomplete':('anyapi.google.keywords.ideas',990,'$0.00099/call'),
 'trends':('dataforseo.x.keywords-data-dataforseo-trends-explore-live',1200,'$0.0012/call'),
 'reddit':('crawl4ai.reddit.search.posts',900,'$0.0009/success'),
 'map':('crawl4ai.web.map',950,'$0.00095/success'),
 'googleads':('adyntel.google.ads.transparency',11000,'$0.011/success'),
 'linkedinads':('adyntel.linkedin.search.ads.company',11000,'$0.011/success'),
 'tiktokads':('adyntel.tiktok-ads.library.search.company',11000,'$0.011/success'),
 'metaads':('adyntel.meta-ads.library.advertiser',11000,'$0.011/success'),
 'gemini':('cloro.ai-search.gemini.scrape',2400,'$0.0024/success'),
 'chatgpt':('cloro.ai-search.chatgpt.scrape',2800,'$0.0028/success'),
 'citations':('dataforseo.x.ai-optimization-llm-mentions-top-mentioned-pages-lite-live',103000,'$0.103/call'),
 'grid':('localfalcon.google.maps.rank_grid',57600,'$0.0064/grid point')}
sites=['smith.ai','goodcall.com','myaifrontdesk.com','synthflow.ai','retellai.com','bland.ai','ruby.com','aircall.io','dialpad.com','ringcentral.com']
prompts=['Which AI receptionists suit small construction businesses? Cite original sources.','Which services answer after-hours plumbing calls and capture booking details? Cite sources.','Which AI receptionists work well for a deaf business owner? Cite sources.','Compare AI receptionist costs for small businesses with sources.','What does Trendi Concierge at trendibizz.com offer, what does it cost and what needs setup? Cite sources.']
def plan(day,place=None):
    week=day.strftime('%G-W%V')
    month=day.strftime('%Y-%m')
    for m,loc in [('NZ',2554),('AU',2036)]:
        yield week,'trends',m,[dict(keywords=['ai receptionist','ai answering service','virtual receptionist','answering service','ai search optimisation'],location_code=loc)]
    for i,q in enumerate(['ai receptionist for','ai answering service for','ai receptionist vs','ai receptionist pricing','ai search visibility','after hours answering service']):
        yield week,'autocomplete',str(i),dict(query=q)
    for i,q in enumerate(['"ai receptionist"','"missed calls" plumber','"answering service" alternative','"AI visibility" small business']):
        yield week,'reddit',str(i),dict(query=q,sort='new',limit=12)
    yield month,'maps','trendi',dict(query='Trendi trendibizz.com New Zealand',limit=5)
    for host in sites:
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
    if place:
        if not (place['place_id'].startswith('ChIJ') and -48<float(place['lat'])<-33 and 165<float(place['lng'])<180 and place['domain']=='trendibizz.com'):raise ValueError('check verified listing')
        yield month,'grid','trendi',dict(place_id=place['place_id'],lat=place['lat'],lng=place['lng'],keyword='AI receptionist',grid_size='3',radius='5',measurement='km')
def run(day):
    os.umask(0o077);D.mkdir(exist_ok=True)
    month=str(day)[:7]
    place=D/'verified-place.json'
    with (D/'ledger.jsonl').open('a+') as log:
        fcntl.flock(log,fcntl.LOCK_EX)
        log.seek(0);history=list(map(json.loads,log))
        used=sum(x['cap'] for x in history if x['month']==month)
        done={x['name'] for x in history}
        jobs=[(f'{date}-{kind}-{label}',kind,body) for date,kind,label,body in plan(day,json.loads(place.read_text()) if place.exists() else None) if f'{date}-{kind}-{label}' not in done]
        if not jobs:return
        remaining=sum(quotes[k][1] for n,k,b in jobs)
        if used+remaining>CAP or watch(remaining)!='ok':raise RuntimeError('hold: budget or wallet')
        tested=set();blocked=set()
        for name,kind,body in jobs:
            if kind in blocked:continue
            provider,cap,price=quotes[kind]
            if kind not in tested:
                desc=sp.check_output([TREG,'catalog','get',provider],timeout=40,text=True,stderr=sp.DEVNULL)
                if 'price: '+price not in desc.splitlines():blocked.add(kind);continue
                tested.add(kind)
                if watch(remaining)!='ok':raise RuntimeError('wallet hold')
            row=dict(month=month,day=str(day),name=name,kind=kind,cap=cap,provider=provider)
            log.write(json.dumps(row)+'\n');log.flush();os.fsync(log.fileno())
            remaining-=cap
            args=['--method','POST','--data',json.dumps(body)] if kind!='grid' else [arg for k,v in body.items() for arg in ('--query',k+'='+str(v))]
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
