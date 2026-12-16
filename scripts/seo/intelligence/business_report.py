"""Local report. Never turn untrusted text into HTML, commands or automatic public claims."""
import os,json,re,datetime as dt
from collections import Counter,defaultdict
from statistics import mean
from urllib.parse import urlsplit
from business import D,R,plan,prompts
from analyse import table,save,read,host

def buying_question(title):
    topic=re.search(r'receptionist|missed calls?|answering service|ai visibility|ai search|call answering',title,re.I)
    intent=re.search(r'looking for|recommend|alternative|which|worth|switching|anyone use|how are you|what handoff|main line|comparing',title,re.I)
    return bool(topic and intent and not re.search(r'linkedin network|reselling|i.m building|for an .* ad',title,re.I))
def ai_result(data):
    answer=data.get('result',data)
    text=answer.get('text') or answer.get('markdown') or answer.get('answer')
    if not text:raise ValueError('empty')
    urls=[]
    for source in (answer.get('sources') or [])+(answer.get('citationPills') or []):
        url=source if isinstance(source,str) else source.get('url') or source.get('link')
        if url and host(url):urls.append(url.split('#')[0])
    mentions=bool(re.search(r'\btrendi(?:bizz)?\b',re.sub(r'https?://\S+','',text),re.I))
    return [mentions,any(host(u)=='trendibizz.com' for u in urls) if urls else None,sorted(set(urls)),text]
def trend_rows(item,day):
    rows=[x for x in item['data'] if x.get('date_to','')<str(day) and (dt.date.fromisoformat(x['date_to'])-dt.date.fromisoformat(x['date_from'])).days==6]
    for i,k in enumerate(item['keywords']):
        series=[x['values'][i] for x in rows[-8:]]
        if len(series)==8 and all(isinstance(x,(int,float)) for x in series):
            yield [k,rows[-1]['date_to'],round(mean(series[:4]),2),round(mean(series[4:]),2)]
def retell_urls(xml):
    import xml.etree.ElementTree as ET
    if len(xml)>5000000 or b'<!DOCTYPE' in xml.upper():
        raise ValueError('Unexpected sitemap')
    urls=list(dict.fromkeys(v.text for v in ET.fromstring(xml).iterfind('./{*}url/{*}loc')
                            if v.text and v.text.startswith('https://www.retellai.com/')))
    if not urls:raise ValueError('Empty sitemap')
    return urls[:100]

def retell(day):
    import requests
    source='https://www.retellai.com/sitemap.xml'
    path=R/'retellai-sitemap.json'
    old=read(path) if path.exists() else {}
    if old.get('verified')==str(day) and old.get('source')==source:
        return old
    with requests.get(source,timeout=15,allow_redirects=False,stream=True) as res:
        res.raise_for_status()
        sample=bytearray()
        for chunk in res.iter_content(65536):
            sample.extend(chunk)
            if sample.count(b'</url>')>=100:
                sample=sample[:sample.rindex(b'</url>')+6]+b'</urlset>'
                break
            if len(sample)>5000000:raise ValueError('Oversize sample')
        urls=retell_urls(bytes(sample))
    record=dict(source=source,date=str(day),verified=str(day),urls=urls,previous=old.get('urls',[]))
    save(path,json.dumps(record,indent=2))
    return record

def build():
    os.umask(0o077)
    day=dt.date.today();month=day.strftime('%Y-%m');week=day.strftime('%G-W%V')
    planned={f'{t}-{k}-{label}':(k,body) for t,k,label,body in plan(day)}
    rows=defaultdict(list);issues=[];cost=0;seen=set();pages={};prior={};people=set()
    for p in sorted(D.glob('*.json')):
        if p.name=='verified-place.json':continue
        rec=read(p);k=rec['kind'];label=p.stem.split('-',3)[-1]
        if rec.get('month')==month:cost+=rec.get('charge',0)
        if k=='map' and p.stem[:7]<month and rec.get('data'):prior[label]={x['url'] for x in rec['data']['rows']}
        if p.stem not in planned:continue
        seen.add(p.stem);x=rec.get('data')
        if rec.get('status')==204 and k in ('googleads','metaads','linkedinads','tiktokads'):
            rows['ads'].append([label,k,None,None,0,'No matching response'])
            continue
        if not x:
            issues.append(p.stem+' HTTP '+str(rec.get('status')));continue
        try:
            if k=='trends':
                item=x['tasks'][0]['result'][0]['items'][0]
                for v in trend_rows(item,day):rows[k].append([label,*v])
            elif k=='autocomplete':
                a=x['output']['data']
                if not a and x['output'].get('found') is False:
                    rows[k].append([planned[p.stem][1]['query'],[]])
                else:rows[k].append([a['query'],[v['value'] for v in a['suggestions']]])
            elif k=='reddit':
                for v in x['rows']:
                    if v['url'] in people:continue
                    people.add(v['url']);title=v.get('title') or ''
                    intent='Question' if '?' in title else 'Discussion'
                    if buying_question(title):intent='Potential buying question'
                    rows[k].append([intent,title[:210],v.get('subreddit'),v['url']])
            elif k=='map':
                urls={v['url'] for v in x['rows'] if v.get('url')};pages[label]=sorted(urls)
                rows[k].append([label,len(urls),sorted(urls-prior[label])[:15] if label in prior else 'First observation',sorted(v for v in urls if re.search('pric|compar|industr|alternative|integrat',v))[:8]])
            elif k in ('googleads','metaads','linkedinads','tiktokads'):
                ads=x.get('ads') or x.get('results') or x.get('brand_ads') or []
                rows['ads'].append([label,k,x.get('country_code'),x.get('total_ad_count',x.get('number_of_ads',x.get('total_ads'))),len(ads),x.get('unique_landing_pages') or [a.get('original_url') or a.get('landing_page_url') for a in ads[:3] if isinstance(a,dict)]])
            elif k in ('gemini','chatgpt'):
                mention,link,sources,answer=ai_result(x)
                group='brand accuracy' if label[-1]=='4' else 'unprompted'
                rows['answers'].append([k,label[:2],group,prompts[int(label[-1])],mention,link,sources])
                if group=='brand accuracy' or mention:
                    checks=[]
                    if not re.search(r'(?<![0-9])199(?![0-9])',answer):checks.append('Check missing or different USD 199 price')
                    if not re.search(r'7[ -]day|seven[ -]day',answer,re.I):checks.append('Check seven-day trial wording')
                    if re.search(r'phone|sms|email',answer,re.I) and not re.search(r'connect|enable|setup|set up|configur',answer,re.I):checks.append('Check channel setup requirements')
                    rows['claims'].append([k,label,answer[:2200],checks or ['Verify claims manually']])
            elif k=='citations':
                result=x['tasks'][0]['result'][0]
                for a in result.get('items') or []:rows[k].append([label,a.get('url') or a.get('page_url') or a.get('page'),str(a)[:400]])
        except (KeyError,ValueError,IndexError,TypeError,AttributeError):issues.append(p.stem+' unknown response')
    issues.extend('No receipt '+n for n in sorted(set(planned)-seen))
    direct='Unavailable'
    try:
        inventory=retell(day)
        urls=inventory['urls']
        direct=inventory['source']+' · '+str(len(urls))+' URLs · '+inventory['verified']
        rows['map'].append(['retellai.com',len(urls),sorted(set(urls)-set(inventory['previous']))[:15] if inventory['previous'] else 'First observation',[u for u in urls if re.search('pric|compar|industr|alternative|integrat',u)][:8]])
    except Exception as error:
        issues.append('Direct Retell sitemap '+type(error).__name__)
    journey=read(R/'journey.json');sales=read(R/'aggregates.json')
    status=dict(date=str(day),week=week,month=month,received=len(seen),planned=len(planned),exceptions=issues,monthly_micro=cost,ga4=journey['status'],retell_sitemap=direct)
    rates=[]
    for engine in ('chatgpt','gemini'):
        for region in ('AU','NZ'):
            sample=[a for a in rows['answers'] if a[0]==engine and a[1]==region and a[2]=='unprompted']
            rates.append([engine,region,len(sample),sum(a[4] for a in sample),sum(a[5] is True for a in sample),sum(a[5] is None for a in sample)])
    content=read(R/'intelligence.json')
    for site,obs in content.get('competitor_pages',{}).items():
        prices=obs['baseline'].get('/pricing',{})
        domain=site.removeprefix('www.')
        links=set(prices.get('pages',[])+pages.get(domain,[]))
        signals=[label for label,pattern in [('integrations','integrat'),('booking','book|schedul'),('calls','voice|call'),('accessibility','accessib'),('CRM','crm'),('SMS','sms|texting')] if any(re.search(pattern,u,re.I) for u in links)]
        rows['comparison'].append([site,prices.get('date'),prices.get('url'),prices.get('amounts'),signals])
    for a in rows['reddit']:
        if a[0]=='Potential buying question':rows['briefs'].append([a[1],a[3],'Verify the question and prepare a useful example. No outreach.'])
    for market,term,end,old,current in rows['trends']:
        if old and current>old*1.25:rows['briefs'].append([term,market+' · '+end,'Rising relative index. Check actual impressions before changing content.'])

    html='''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Trendi · Business review</title><style>body{font:16px/1.6 system-ui;color:#12324a;max-width:1100px;margin:3% auto;padding:1rem}div{overflow:auto;max-height:24rem}table{border-collapse:collapse;width:100%}th{background:#133a56;color:white;position:sticky;top:0}td,th{padding:.7rem;text-align:left;vertical-align:top;min-width:7rem;overflow-wrap:anywhere}tr:nth-child(even){background:#edf6fa}</style><a href="intelligence.html">Search intelligence</a><h1>Business review</h1><p>Sampled results only. Missing observations are unknown. Use aggregate events as activity counts, never as proof that one person completed a sequence.</p>'''
    html+=table('Collection and exceptions','Measure|Result',list(status.items()))
    html+=table('Unprompted answers · four planned per market and engine','Engine|Market|Completed|Mentions|Links|Link status unknown',rates)
    html+=table('GA4 recent activity · last four days including today, provisional','Event|Channel|Device|Events|Users',journey.get('recent',[]))
    html+=table('GA4 events · 28 days ending four days ago','Period|Event|Channel|Device|Events|Users',[[period,*a] for period in ('current','previous') for a in journey.get(period,[])])
    html+=table('Outcomes · separate API records','Group|Totals',list(sales.items()))
    html+=table('Comparison · links and extracted dollar amounts are clues, not verified offerings','Domain|Observed|Pricing source|Amounts|Topics in links',rows['comparison'])
    html+=table('Draft opportunities · verify demand','Question or term|Source|Next step',rows['briefs'])
    for k,title,headers in [('trends','DataForSEO Trends · four complete weeks vs previous four','Market|Term|Through|Prior index|Recent index'),('autocomplete','Suggestions','Seed|Suggestions'),('reddit','Public discussions · verify before using','Signal|Topic|Community|Source'),('ads','Advertising observations · no spend inferred','Site|Library|Market|Reported|Sample|Examples'),('map','Competitor pages · up to 100 per site','Domain|Sample|New to sample|Pricing and product pages'),('citations','US citation research','Engine|Page|Metrics'),('claims','Accuracy checks · unverified answer excerpts','Engine|Market and prompt|Excerpt|Action'),('answers','Individual answers','Engine|Market|Group|Prompt|Mention|Link|Sources')]:
        html+=table(title,headers,rows[k])
    result=dict(status=status,rates=rates,observations=rows,journey=journey,priority=content['actions'][:5],sales=sales)
    save(R/'business.html',html)
    for f in ['business.json',str(day)+'-business.json']:save(R/f,json.dumps(result,indent=1))
    for f in ['index.html','intelligence.html']:
        p=R/f;s=p.read_text()
        if 'href="business.html"' not in s:save(p,s.replace('<h1>','<a href="business.html">Market and customer journey report</a><h1>',1))
    print(status['received'],status['planned'],len(issues),cost,{k:len(v) for k,v in rows.items()})
if __name__=='__main__':build()
