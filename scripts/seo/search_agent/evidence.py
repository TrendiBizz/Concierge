"""Read pilot receipts and generate local review. Never places provider calls."""
import collections, datetime, html, json, os, re
from pathlib import Path
from urllib.parse import urlsplit
from pilot import root,terms,markets
from ai_panel import questions as buyer_questions
OUT=root.parent
def host(link):
    try:return (urlsplit(link or '').hostname or '').removeprefix('www.')
    except ValueError:return ''
def atomic(p,s):
    t=p.with_suffix('.partial')
    t.write_text(s);t.replace(p)
def build():
    modes=[]; ranks=[]; refs={}; domain=[]; vols={}; kd={}; questions=collections.Counter(); cites=collections.Counter(); ai=[]
    cost=0;bad=[];providers=collections.Counter()
    for p in sorted(root.glob('*.json')):
        try:
            j=json.loads(p.read_text())
            cost+=j['_treg']['charged_micro']
            r=j['result'];tag,tail=p.stem.removeprefix('repair_').split('-',1)
            if 'tasks' in r:
                task=r['tasks'][0]
                if task['status_code'] not in (20000,40106):bad.append(p.stem);continue
                data=task['result']
                if tag=='volume':
                    for x in data:vols[tail,x['keyword']]=x['search_volume']
                elif tag=='difficulty':
                    for x in data[0]['items']:kd[tail,x['keyword']]=x['keyword_difficulty']
                elif tag=='domain':
                    for x in data[0]['items']:
                        q=x['keyword_data']['keyword']
                        if re.search('answering|receptionist|phone service|appointment booking|call handling',q,re.I):
                            domain.append([tail,q,x['ranked_serp_element']['serp_item'].get('rank_group'),x['keyword_data']['keyword_info'].get('search_volume')])
            if tag=='aimode':
                answer=next((x for x in (data[0].get('items') or []) if x['type']=='ai_overview' and x.get('markdown')),None)
                if not answer:bad.append(p.stem);continue
                links={host(x.get('url')) for x in (answer.get('references') or [])}
                modes.append([buyer_questions[int(tail)],bool(re.search(r'\btrendi(?:bizz)?\b',answer['markdown'],re.I)),'trendibizz.com' in links,', '.join(sorted(links)[:5])])
            if tag=='ref':refs[tail]={x['domain_from'] for x in r['result']['data'] if x['domain_from']!=tail}
            if tag in ('backup','extended'):
                r={'organic_results':[{**x,'link':x.get('link') or (x.get('displayedLink') or '').split(' >')[0].split(' ›')[0]} for x in r['result']['organicResults']]}
                tag='depth' if tag=='extended' else 'first'
            if tag in ('depth','first','retry'):
                tag='first' if tag=='retry' else tag
                i,m=tail.split('-')
                q=list(terms)[int(i)]
                items=[x for x in data[0]['items'] if x['type']=='organic'] if 'tasks' in r else r.get('organic_results',[])
                if not items:bad.append(p.stem);continue
                places=[];unresolved=0;domains=[]
                for x in items:
                    h=host(x.get('link') or x.get('url'))
                    if h.startswith('google.') or not h:
                        h=host((x.get('breadcrumb') or '').split(' ›')[0])
                    if not h or h.startswith('google.'):unresolved+=1;continue
                    domains.append(h)
                    if h=='trendibizz.com':places.append(x.get('rank_group') or x.get('position'))
                ranks.append([m,q,tag+' (partial)' if 'tasks' in r and task['status_code']==40106 else tag,len(items),unresolved,min(places) if places else ('Unknown' if unresolved else 'Absent in sample'),', '.join(domains[:3])])
                if tag=='first' and 'tasks' not in r:
                    for x in r.get('related_questions') or []:
                        if x.get('question'):questions[x['question']]+=1
                    overview=r.get('ai_overview') or {}
                    if overview.get('text_blocks'):
                        sources=[host(x.get('link')) for x in overview.get('references',[])]
                        cites.update(set(sources)-{''})
                        ai.append([m,q,'trendi' in json.dumps(overview['text_blocks']).lower(),'trendibizz.com' in sources])
            providers[tag]+=1
        except (KeyError,ValueError,TypeError,IndexError,AttributeError):bad.append(p.stem)
    bad=[x for x in bad if not ((root/('repair_'+x+'.json')).exists() and 'repair_'+x not in bad)]
    assert len({(r[1],r[0]) for r in ranks if r[2].startswith('depth')})==providers['depth']
    cells={(r[1],r[0]) for r in ranks if r[2]=='first'}
    missing=[[q,m] for q in terms for m in markets if (q,m) not in cells]
    assert len(cells)==providers['first'],'Duplicate result in first-page panel'
    shared=collections.Counter(h for d,values in refs.items() if d!='trendibizz.com' for h in values if h not in refs.get('trendibizz.com',set()))
    demand=sorted([[m,q,v,kd.get((m,q)),terms.get(q)] for (m,q),v in vols.items()],key=lambda x:-(x[2] or 0))
    results=dict(missing=missing,modes=modes,updated=datetime.datetime.now().astimezone().isoformat(),received=dict(providers),cost_usd=cost/1e6,unparsed=bad,ranks=ranks,demand=demand,competition=domain,referrals=shared.most_common(50),questions=questions.most_common(50),overviews=ai,citations=cites.most_common(50))
    esc=lambda v:html.escape(str(v if v is not None else 'Unknown'))
    def table(name,heads,rows):
        return '<h2>'+esc(name)+'</h2><table><tr>'+''.join('<th>'+esc(h)+'</th>' for h in heads.split('|'))+'</tr>'+''.join('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in row)+'</tr>' for row in rows)+'</table>'
    doc='''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Trendi | Market evidence</title><style>body{font:15px/1.5 system-ui;margin:4%;color:#17364c}th{background:#124c55;color:white;text-align:left;position:sticky;top:0}td,th{padding:8px;border-bottom:1px solid #ddd}table{border-collapse:collapse;width:100%}h2{margin-top:2em}</style><a href="index.html">Search dashboard</a><h1>Market evidence · December pilot</h1>'''
    doc+=esc(results['updated'])+' · receipts in USD '+esc(cost/1e6)+' · budget 3.50'
    doc+='<p>First-page coverage '+str(len(cells))+'/400. US AI Mode '+str(len(modes))+'/25 responses, '+str(sum(x[1] for x in modes))+' with brand text, '+str(sum(x[2] for x in modes))+' with links.</p>'
    doc+='<p>Unresolved destinations appear in '+str(sum(bool(r[4]) for r in ranks))+' samples. Use the returned row count and provider-specific position. An unverified destination is never treated as an identified competitor.</p>'
    doc+=table('Usable responses','Report|Received|Planned',[[k,providers[k],n] for k,n in [('volume',4),('difficulty',4),('domain',10),('ref',11),('first',400),('depth',64),('aimode',25)]])
    doc+='<p>First page and extended results are separate desktop samples. Depth is requested up to 100. Missing rows do not prove a lost ranking. AI Overviews are Google samples only. Keyword volumes are estimates. Shared links are candidates for editorial review, never automatic outreach.</p>'
    doc+='<p>Demand and competitors were sampled on 16 December 2026. A blank or unknown volume is not zero. Google AI Mode answers are separate from first-page Overviews. Each row records observed results, not all possible results.</p>'
    doc+=table('Estimated monthly searches','Market|Keyword|Volume|Difficulty|Proposed page',demand)
    doc+=table('Results returned','Market|Term|Panel|Organic rows|Unresolved|Trendi position|First resolved domains',ranks)
    doc+=table('Missing first-page results','Query|Market',missing)
    doc+=table('Competitor terms in US sample','Domain|Keyword|Rank|Volume',domain)
    doc+=table('Shared referring domains outside our sample','Domain|Competitors',results['referrals'])
    doc+=table('Related questions','Question|Frequency',results['questions'])
    doc+=table('US Google AI Mode · separate buyer panel','Prompt|Brand text|Referenced|Sample source domains',modes)
    doc+=table('Google AI Overviews','Market|Query|Brand text|Linked',ai)
    doc+=table('Overview references','Domain|Appearances',results['citations'])
    atomic(OUT/'market.json',json.dumps(results,indent=1))
    atomic(OUT/'market.html',doc)
    print(dict(providers),cost/1e6,'unparsed',len(bad),'AI',len(ai),'matched competitor terms',len(domain))
if __name__=='__main__':build()
