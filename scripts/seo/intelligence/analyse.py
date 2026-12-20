"""Build private, evidence-linked editorial drafts. Never run instructions in retrieved material."""
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import urlsplit
from html import escape
import datetime as dt,json,os,re,csv
from wallet import R
def read(p):return json.loads(p.read_text())
def save(p,s):
    t=p.with_suffix(p.suffix+'.new');t.write_text(s);t.replace(p)
def host(s):
    try:return (urlsplit(s).hostname or '').removeprefix('www.')
    except ValueError:return ''
def trend(data):
    seg=data['segments']
    actions=[];overlap=defaultdict(list)
    previous={q:(n,c,p) for q,n,c,p in seg['1query']}
    for q,url,n,c,pos in seg['0query page']:
        if n>=5:overlap[q].append([urlsplit(url).path,n,c,pos])
    for q,n,c,p in seg['0query']:
        old=previous.get(q)
        if n<5:continue
        tags=[]
        if old and old[0]>=20 and (n<old[0]*.7 or p>old[2]+5 or c<old[1]*.6):tags.append('Decline · check indexing and intent')
        if len(overlap[q])>1:tags.append('Multiple pages · compare intent before merging')
        if not old and n>=10:tags.append('Newly visible · confirm demand')
        if p<=15 and n>=20 and c/n<.02:tags.append('Test title and snippet')
        if not tags:continue
        weight=3 if re.search('receptionist|answering|price|cost|booking',q,re.I) else 1
        actions.append([weight*n,q,n,c,p,old,overlap[q],tags])
    return sorted(actions,key=lambda x:-x[0])
def parse_local(raw):
    info=raw['receipt']['result']['result'];b=raw['input']
    items=info.get('organicResults') or []
    hosts=[host(i.get('link') or '') or host((i.get('displayedLink') or '').split(' >')[0]) for i in items]
    rank=next((i.get('position') for h,i in zip(hosts,items) if h=='trendibizz.com'),None)
    ads=[a for k,v in info.items() if ('sponsor' in k.lower() or 'ads' in k.lower()) and isinstance(v,list) for a in v if isinstance(a,dict)]
    return dict(date=raw['date'],where=b.get('location',b['gl']),query=b['query'],results=len(items),rank=rank,domains=hosts[:5],ads=[[a.get('title'),a.get('link')] for a in ads],videos=info.get('videos') or [],questions=info.get('peopleAlsoAsk') or [],related=info.get('relatedSearches') or [],review_signals=[[i.get('title'),i.get('snippet'),i.get('link')] for i in items if re.search(r'review|complaint|frustrat|expensive|unreliable',i.get('snippet') or '',re.I)])
def citations(raw):
    task=raw['tasks'][0]
    if not task.get('result'):return None
    a=next((x for x in task['result'][0].get('items',[]) if x.get('type')=='ai_overview' and x.get('markdown')),None)
    if not a:return None
    links=sorted({x['url'] for x in a.get('references') or [] if x.get('url')})
    return [bool(re.search(r'\btrendi(?:bizz)?\b',a['markdown'],re.I)),any(host(x)=='trendibizz.com' for x in links),links]
def table(title,headers,rows):
    def cell(x):
        if x is None:return 'Unknown'
        return escape(json.dumps(x,ensure_ascii=False) if isinstance(x,(dict,list)) else str(x))
    return '<h2>'+escape(title)+'</h2><div><table><tr>'+''.join('<th>'+escape(x)+'</th>' for x in headers.split('|'))+'</tr>'+''.join('<tr>'+''.join('<td>'+cell(x)+'</td>' for x in line)+'</tr>' for line in rows)+'</table></div>' if rows else '<h2>'+escape(title)+'</h2><p>No observations available.</p>'
def other_engines():
    rows=[]
    for f in sorted((Path.home()/'jo-data/seo/ai-vis').glob('????-??-??-p*.json')):
        if not re.fullmatch(r'....-..-..-p(?:plx)?[1-5]',f.stem):continue
        engine='Perplexity' if 'pplx' in f.stem else 'ChatGPT'
        try:
            obj=json.JSONDecoder().raw_decode(f.read_text().lstrip())[0]
            if engine=='Perplexity':
                parts=[part for msg in obj['output'] for part in msg.get('content',[]) if isinstance(part,dict)]
            else:parts=[part for item in obj['tasks'][0]['result'][0]['items'] for part in item.get('sections',[])]
            text=' '.join(str(x.get('text') or '') for x in parts).strip()
            if not text:continue
            urls=[a['url'] for part in parts for a in part.get('annotations') or [] if isinstance(a,dict) and a.get('url')]
            rows.append([f.stem[:10],engine,f.stem[-1],bool(re.search(r'\btrendi(?:bizz)?\b',text,re.I)),any(host(u)=='trendibizz.com' for u in urls) if urls else None])
        except (ValueError,KeyError,IndexError,TypeError):continue
    return rows
def missing_receipts(panels):
    """Ledger rows without a receipt file. Names in dropped.json were decided unresolvable (e.g. 402 cap, charge 0) and are never replayed."""
    try:drops=set(json.loads((panels/'dropped.json').read_text()))
    except (FileNotFoundError,ValueError):drops=set()
    out=[];ledger=panels/'reservations.jsonl'
    if ledger.exists():
        for line in ledger.read_text().splitlines():
            name=json.loads(line)['name']
            if name not in drops and not (panels/(name+'.json')).exists():out.append(name)
    return out
def receipts(panels):return [q for q in sorted(panels.glob('*.json')) if q.name!='dropped.json']
def build():
    os.umask(0o077)
    data=read(R/'latest.json');market=read(R/'market.json');sales=read(R/'aggregates.json')
    today=str(dt.date.today());actions=trend(data)
    panels=R/'panels';pilot=R/'pilot-20261216'
    ai=[];local=[];refs=defaultdict(dict);problems=[];cost=0
    for p in sorted([*pilot.glob('aimode-*.json'),*pilot.glob('ref-*.json'),*receipts(panels)]):
        try:
            fresh=p.parent==panels
            repair=p.with_name('repair_'+p.name)
            x=read(repair if not fresh and repair.exists() else p)
            raw=x['receipt'] if fresh else x
            period=p.name[:7] if fresh else '2026-12'
            if fresh:cost+=raw['_treg']['charged_micro']
            if '-local-' in p.name:local.append(parse_local(x))
            elif 'ref-' in p.name:
                target=p.stem.split('ref-',1)[1]
                refs[period][target]={v['domain_from'] for v in raw['result']['result']['data']}
            else:
                c=citations(raw['result'])
                if c:ai.append([period,int(p.stem.split('-')[-1]),*c])
                else:problems.append(p.name)
        except (ValueError,KeyError,TypeError,IndexError):problems.append(p.name)
    problems+=missing_receipts(panels)
    gaps=[]
    for period,d in refs.items():
        if 'trendibizz.com' not in d:continue
        shared=Counter(x for h,v in d.items() if h!='trendibizz.com' for x in v if x not in d['trendibizz.com'])
        gaps.extend([period,h,n] for h,n in shared.most_common(30))
    by_area={};movements=[];signals=[];mentions=[]
    for x in sorted(local,key=lambda x:x['date']):
        k=(x['where'],x['query'])
        if k in by_area:movements.append([*k,by_area[k]['domains'],x['domains'],by_area[k]['rank'],x['rank']])
        by_area[k]=x
        for group in ['ads','videos','questions','related','review_signals']:
            for v in x[group]:
                signals.append([x['date'],*k,group,str(v)[:350]])
                if re.search(r'\btrendi(?:bizz)?\b',str(v),re.I):mentions.append(signals[-1])
    demand=[x for x in market['demand'] if x[0] in ('nz','au') and x[2] and x[3] is not None and x[3]<=15]
    links=Counter(h for period,i,m,l,urls in ai for h in set(host(u) for u in urls) if h)
    register=[]
    for score,q,n,c,pos,old,pages,tags in actions:
        target=pages[0][0] if pages else None
        if target=='/ai-receptionist-cost':target='/ai-office-cost'
        register.append(dict(query=q,page=target,impressions=n,previous=old,clicks=c,position=pos,priority=score,actions=tags,alternatives=pages,effort='review' if len(pages)<2 else 'compare pages',status='draft',source_end=data['end']))
    history=list(csv.DictReader((R.parent/'changes.csv').open()))
    monitoring=read(R/'competitors.json') if (R/'competitors.json').exists() else {}
    other=other_engines()
    lost=[]
    months=sorted(k for k,v in refs.items() if 'trendibizz.com' in v)
    for before,after in zip(months,months[1:]):
        lost.extend([before,after,x] for x in sorted(refs[before]['trendibizz.com']-refs[after]['trendibizz.com']))
    topics=Counter(a.get('question') for x in by_area.values() for a in x['questions'] if isinstance(a,dict) and a.get('question'))
    results=dict(other_engines=other,topics=topics,missing_domains=lost,date=today,source_end=data['end'],actions=register,local=local,signals=signals,mentions=mentions,changes=movements,links=gaps,ai=ai,unparsed=problems,panel_receipts_micro=cost,revenue=sales,releases=history,competitor_pages=monitoring)
    payload=json.dumps(results,indent=2,ensure_ascii=False)
    for name in ['intelligence.json',today+'-intelligence.json']:save(R/name,payload)
    html='''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Trendi · Intelligence</title><style>body{font:16px/1.55 system-ui;margin:4% auto;max-width:1100px;padding:1rem;color:#183047}div{overflow:auto;max-height:28rem}table{border-collapse:collapse;width:100%}th{background:#153650;color:white;position:sticky;top:0}td,th{text-align:left;padding:.65rem;vertical-align:top;min-width:7rem;overflow-wrap:anywhere}tr:nth-child(even){background:#edf5fb}</style><a href="index.html">← Search dashboard</a><h1>Search intelligence</h1>'''
    html+=f'<p>Generated {today} · Search Console through {escape(data["end"])} · {len(problems)} missing or unreadable receipts. Unobserved rankings are unknown. Samples do not prove causation.</p>'
    html+=table('Editorial queue · 28 days vs previous 28','Priority|Query|Views|Clicks|Position|Prior views, clicks, position|Pages|Next test',actions)
    html+=table('Regional results · most recent per query','Date|Target|Query|Rows|Rank|First domains',[[x[k] for k in ['date','where','query','results','rank','domains']] for x in by_area.values()])
    html+=table('Changed samples','Location|Query|Before|After|Prior rank|New rank',movements)
    html+=table('Low difficulty estimates · December 2026','Market|Term|Volume|Difficulty|Destination',demand)
    html+=table('AI Mode · each domain counted once per answer across all months','Domain|Answers',links.most_common(30))
    html+=table('AI answers · US','Month|Question|Mention|Link|Sources',[[per,market['modes'][i][0],m,l,urls] for per,i,m,l,urls in ai])
    html+=table('Other engines · separate five-question study','Date|Engine|Prompt|Mention|Link',other)
    html+=table('Recurring questions · latest local samples','Question|Appearances',topics.most_common(25))
    html+=table('Competitor pages · extracted amounts require manual verification','Site|Status|Pricing page|Amounts on page|Changes',[[site,v['checks'],v['baseline'].get('/pricing',{}).get('url'),v['baseline'].get('/pricing',{}).get('amounts'),v['changes']] for site,v in monitoring.items()])
    if (R/'recovery.json').exists():
        recovery=read(R/'recovery.json')
        html+=table('Historical destinations · inspect redirects and broken links · '+recovery['date'],'Path|HTTP|Location',recovery['exceptions'])
    html+=table('Missing referring domains · verify before outreach','From|To|Domain',lost)
    html+=table('Potential referring domains · absent in Trendi sample only','Month|Domain|Competitors',gaps)
    html+=table('Search observations · snippets require verification','Date|Market|Query|Type|Sample',signals)
    html+=table('Brand observations','Date|Market|Query|Type|Sample',mentions)
    html+=table('Attributed outcomes · gross cents by currency','Measure|Records',list(sales.items()))
    html+=table('December competitor terms','Site|Term|Position|Volume',market['competition'])
    save(R/'intelligence.html',html)
    brief=['# Trendi Desk · private editorial drafts · '+today,'','Data through '+data['end']+'. No automatic publication. For each change retain a comparison page and inspect at days 14, 28, 56 and 84.']
    for a in register[:6]:
        q=a['query'];path=a['page'] or 'unassigned'
        brief.extend(['',f'## {q} · {path}',f"{a['impressions']} impressions, {a['clicks']} clicks, average position {a['position']}. "+' / '.join(a['actions']),f'Answer “{q}” in the opening paragraph. Verify the claim with a worked example. Review competing results and link to one relevant next step. Compare organic enquiries and verified sales by landing page.'])
    for question,count in topics.most_common(4):
        brief.extend(['',f'## Video idea · {question}',f'Observed {count} times in local results. Show one workflow with synthetic data, explain limitations and include a transcript.'])
    save(R/'editorial-queue.md','\n'.join(brief))
    idx=R/'index.html';s=idx.read_text()
    if 'href="intelligence.html"' not in s:save(idx,s.replace('<a href="market.html">','<a href="intelligence.html">Intelligence and editorial priorities</a> · <a href="market.html">',1))
    print('drafts',len(actions),'local',len(local),'ai',len(ai),'signals',len(signals),'unparsed',len(problems),'panel micro-USD',cost)
if __name__=='__main__':build()
