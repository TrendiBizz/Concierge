"""Aggregate private Treg evidence and local release data. Never contact cited sites."""
import csv, fcntl
from collections import Counter,defaultdict
from urllib.parse import urlsplit
from expansion import OUT,R,D,ROUTES,terms,read,os,dt,re,json,Path,dropped
from analyse import table,save,host
ROOT=Path(__file__).resolve().parents[3]
THEMES={'After hours':r'after.hours|overnight','Human handoff':r'transfer|handoff|real person|human','Pricing':r'price|pricing|cost|expensive|per minute','Booking':r'book|schedule','Accuracy':r'hallucinat|wrong|mistake|accuracy','Privacy':r'privacy|consent|recording','Setup':r'setup|set up|onboard','Voice':r'robotic|natural voice|latency'}
def themes(text):
    return [k for k,v in THEMES.items() if re.search(v,text,re.I)]
def collect(month):
    out=defaultdict(list)
    with (D/'ledger.jsonl').open() as f:
        fcntl.flock(f,fcntl.LOCK_SH)
        drops=dropped()
        ledger=[x for x in map(json.loads,f) if x['month']==month and x.get('programme')=='expansion' and x['name'] not in drops]
    billed=0
    intents={}
    issues=[]
    counts=Counter()
    refs=defaultdict(set)
    for entry in ledger:
        k=entry['kind']
        if k=='adjust':continue
        name=entry['name']
        file=OUT/(name+'.json')
        if not file.exists():
            issues.append(name+' missing receipt')
            continue
        row=read(file)
        billed+=row['charge']
        if not row['ok']:
            issues.append(name+' provider error')
            continue
        d,b=row['data'],row['body']
        try:
            if k in ('intent','brands'):
                items=d['tasks'][0]['result'][0]['items'] or []
                if k=='intent':
                    for v in items:
                        e=v.get('keyword_intent') or {}
                        intents[v['keyword']]=(e.get('label','unknown'),e.get('probability'))
                    if len(intents)!=len(b[0]['keywords']):issues.append('Incomplete intent panel')
                else:
                    for v in items:out['brands'].append([v['brand'],v['metrics']['mentions']])
            if k=='links':
                for v in d['backlinks']:
                    out['links'].append([b['target'],v['url_from'],v['url_to'],v.get('title'),v.get('anchor'),v.get('nofollow')])
            if k in ('overview','bing','search'):
                if k=='overview':
                    a=d['ai_overview']
                    urls=[x['link'] for x in (a or {}).get('references',[]) if x.get('link')]
                    answer=' '.join(x.get('snippet','') for x in (a or {}).get('text_blocks',[]))
                    q=b['gl']+' · '+b['q']
                elif k=='bing':
                    a=d['result']
                    answer=a['text']
                    urls=[x['url'] for x in a.get('sources',[]) if x.get('url')]
                    q=b['prompt']
                else:
                    urls=[x['url'] for x in d['results'] if x.get('url')]
                    answer=''
                    q=b['query']
                    for item in d['results']:
                        if host(item.get('url',''))!='trendibizz.com' and re.search(r'trendibizz|trendi concierge',item.get('snippet',''),re.I):
                            out['mentions'].append([item.get('url'),'Manually confirm context and whether a link exists before outreach'])
                for url in urls:
                    if host(url):refs[host(url)].add((k,q,url))
                out['visibility'].append([k,q,bool(re.search(r'\btrendi(?:bizz)?\b',answer,re.I)) if answer else None,any(host(u)=='trendibizz.com' for u in urls) if urls else None,urls])
            if k=='comments':
                comments=d['rows']
                hits=Counter(t for x in comments for t in themes(x['text']))
                out['comments'].append([b['url'],len(comments),dict(hits)])
            if k=='video':
                for v in d['rows']:
                    topics=themes(v['text'])
                    out['video'].append([b['video'],v['channel'],v['title'],v.get('is_auto_generated'),topics,'Show a real workflow and state limitations for '+', '.join(topics[:3]) if topics else 'Review topic manually'])
                if not d['rows']:issues.append(name+' no captions')
            counts[k]+=1
        except (TypeError,KeyError,IndexError,AttributeError):
            issues.append(name+' response needs review')
    for domain,values in refs.items():
        if domain=='trendibizz.com':continue
        out['sources'].append([domain,len({k for k,q,u in values}),len({q for k,q,u in values}),sorted({u for k,q,u in values})[:3]])
    out['sources'].sort(key=lambda x:(-x[1],-x[2],x[0]))
    return out,intents,dict(month=month,checked=dt.datetime.now().astimezone().isoformat(),charged_micro=billed,reserved_micro=sum(x['cap'] for x in ledger),counts=dict(counts),issues=issues)

def prioritise(out,intents):
    latest=read(R/'latest.json')
    intel=read(R/'intelligence.json')
    sales=read(R/'aggregates.json')
    segment=latest['segments']
    old={q:(n,c,p) for q,n,c,p in segment['1query']}
    new={q:(n,c,p) for q,n,c,p in segment['0query']}
    overlaps=defaultdict(set)
    for q,url,n,c,pos in segment['0query page']:
        if n>=5:overlaps[q].add(urlsplit(url).path)
    for q,paths in overlaps.items():
        if len(paths)>1:out['overlap'].append([q,sorted(paths),'Check redirects and distinct buyer needs before merging'])
    for q,(n,c,p) in old.items():
        if n<20:continue
        now=new.get(q)
        if not now or now[0]<n*.7 or now[2]>p+5 or now[1]<c*.6:
            out['decay'].append([q,[n,c,round(p,1)],now,'Check demand and query mix before editing' if now and now[2]<p else 'Check query availability, canonical and indexing'])
    for q,path in terms.items():
        label,confidence=intents.get(q,('unknown',None))
        n,c,p=new.get(q,(None,None,None))
        paid=any(v.get('landing')==path and (v.get('gross_cents') or 0)>0 for v in sales['outcomes'])
        leads=sum(v['enquiries'] for v in sales['enquiry_sources'] if v.get('entry_landing')==path)
        weight={'commercial':2,'transactional':3}.get(label,1) if (confidence or 0)>=.5 else 1
        score=(n or 0)*weight
        out['queue'].append([q,path,label,confidence,n,c,p,paid,leads,score])
    out['queue'].sort(key=lambda x:(x[7],x[8],x[9]),reverse=True)
    for row in intel['local']:
        if row['where'] in ('NZ','AU'):
            out['serp'].append([row['where'],row['query'],row['rank'],row['domains'][:5]])
    out['matrix']=read(R/'business.json')['observations']['comparison']
    for target,n in Counter(x[2] for x in out['links']).most_common():
        audit=intel['competitor_pages'].get(host(target)) or intel['competitor_pages'].get('www.'+host(target),{})
        code=audit.get('checks',{}).get(urlsplit(target).path or '/')
        state='Recheck possible broken link' if code in (404,410) else 'Verify current page manually' if not code else 'Observed HTTP '+str(code)
        out['targets'].append([target,n,state])
    with (R.parent/'changes.csv').open() as f:
        out['experiments']=[row[:7] for row in list(csv.reader(f))[1:] if len(row)>=7][-20:]
    paths={x[0] for x in latest['inspection'] if 'not indexed' in x[1].lower() or 'unknown to google' in x[1].lower()}
    for target in sorted(paths):
        for source in ('/concierge','/ai-office-cost','/ai-answering-service','/seo','/after-hours-answering'):
            if target==source or (target.startswith('/seo')!=(source=='/seo')):continue
            page=ROOT/('website'+source+'.html')
            if not page.exists():continue
            text=page.read_text().split('<main',1)[-1].split('</main>')[0]
            if not re.search('href=["\x27]'+re.escape(target)+'(?:[#"\x27?])',text):
                out['internal'].append([source,target,'Check relevance and crawl status before editing'])
    seen=set()
    for site,url,target,title,anchor,nofollow in out['links']:
        domain=host(url)
        if not domain or domain in seen or domain==site:continue
        seen.add(domain)
        category='Directory or list' if re.search(r'director|tools|alternatives|top-|best-',url,re.I) else 'Publication or other'
        out['prospects'].append([domain,url,site,category,'Draft only, verify editorial policy first. Would your readers benefit from a worked example of monthly AI receptionist costs, including usage fees? We publish the calculation at https://trendibizz.com/ai-office-cost.'])
    return latest['end']

SECTIONS=[
 ('queue','Buyer priorities · sort by linked receipts, enquiries, then impressions weighted by intent','Query|Page|Intent|Confidence|Impressions|Clicks|Position|Paid landing|Enquiries|Score'),
 ('overlap','Multiple destinations · at least five impressions each','Query|Pages|Review'),
 ('decay','Declines · missing rows may be suppressed','Query|Prior impressions, clicks, position|Current|Next step'),
 ('internal','Potential links to unindexed pages','From|To|Review'),
 ('serp','Search result comparison','Market|Term|Position|Competing domains'),
 ('matrix','Competitor feature clues · verify manually','Domain|Observed|Pricing page|Extracted amounts|Feature links'),
 ('sources','Source opportunities · distinct engines first','Domain|Engines|Queries|Sample pages'),
 ('visibility','Google AI Overviews, Bing AI and Perplexity search · no answer means unknown','Service|Query|Mention|Linked|Sources'),
 ('brands','US ChatGPT sample · AI receptionist questions','Brand|Mentions'),
 ('comments','Customer discussions · counts per theme, not sentiment','Thread|Comments|Topics'),
 ('video','Video research · verify captions before use','Video ID|Channel|Title|Auto|Topics|Original brief'),
 ('mentions','Possible third-party mentions · search excerpts only','Page|Review'),
 ('targets','Competitor destinations · only confirmed 404 or 410 qualifies for review','Target|Source count|Status'),
 ('prospects','Editorial prospects · no automated outreach','Domain|Source|Competitor|Category|Action'),
 ('links','Individual links · sample only','Site|Source|Target|Title|Anchor|Nofollow'),
 ('experiments','Recent release register · see decisions.md for follow-up','Date|Page|Change|Before|After|Revision|Index review')]
def build():
    os.umask(0o077)
    month=str(dt.date.today())[:7]
    out,intents,status=collect(month)
    status['search_through']=prioritise(out,intents)
    status['intent']=dict(Counter(v[0] for v in intents.values()))
    html='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Search opportunities</title>
    <style>body{font:16px/1.5 system-ui;color:#132f44;margin:4%;background:#f7faf9}h1{font-size:2rem}h2{margin-top:2rem}div{max-height:32rem;overflow:auto;background:white}table{border-collapse:collapse;width:100%}td,th{padding:12px;border-bottom:1px solid #cfdfdd;min-width:7rem;overflow-wrap:anywhere;text-align:left;vertical-align:top}th{background:#12364b;color:white;position:sticky;top:0}</style>
    <a href="index.html">Search review</a><h1>Trendi search opportunities</h1>
    <p>Private research. Monthly samples roll forward. Search Console compares two 28-day windows. A landing page match does not prove attribution. Unknowns are not zeros. Verify every external claim before publishing.</p>'''
    html+=table('Evidence and spend · one million microdollars per USD','Measure|Value',list(status.items()))
    for k,title,heads in SECTIONS:html+=table(title,heads,out[k])
    save(R/'opportunities.html',html+'</html>')
    text=json.dumps(dict(status=status,results=out),indent=1)
    save(R/'expansion.json',text)
    save(R/(month+'-expansion.json'),text)
    print(status)
if __name__=='__main__':build()
