"""Evidence rules for SEO reviews. Writes drafts only, no billing or page changes."""
import datetime as dt, json, csv, html
from pathlib import Path
from urllib.parse import urlsplit
from collections import Counter,defaultdict
def evaluate(age,im,prior,click,old_click,rank,old_rank):
    if age<14:return 'Observe'
    if age<28:return 'Check indexing and rendering'
    if min(im,prior)<20:return 'Sparse data — extend review'
    if click>old_click and rank<=old_rank+2:return 'Retain and check enquiries'
    if click<old_click and rank>old_rank+2:return 'Investigate lost visibility'
    if age>=84:return 'Review overlap before consolidation'
    if age>=56:return 'Review intent and competing results'
    if rank<old_rank-2:return 'Rank improving — check conversion'
    return 'Collect another window'
def build(out):
    evidence=json.loads((out/'latest.json').read_text())
    market=json.loads((out/'market.json').read_text()) if (out/'market.json').exists() else {}
    now=dt.date.today()
    cur,prev=[{urlsplit(row[0]).path:row[1:] for row in evidence['segments'][key]} for key in ('0page','1page')]
    index={r[0]:r[1] for r in evidence['inspection']}
    lines=['# Trendi search decisions · '+str(now),'','Drafts only. The release window starts at deployment. Compare like-for-like markets. Traffic totals are separate from query rows.','', '## Release observations','']
    obs=[]
    for page in ['/ai-office-cost','/ai-answering-service','/after-hours-answering','/concierge','/seo','/concierge/add-ons','/seo/add-ons','/why-business-not-showing-on-google']:
        a=cur.get(page,[0,0,None])
        b=prev.get(page,[0,0,None])
        decision=evaluate((dt.date.fromisoformat(evidence['end'])-dt.date(2026,12,16)).days,a[0],b[0],a[1],b[1],a[2],b[2])
        if page in index and index[page]!='Submitted and indexed':decision='Inspect discovery, canonical, crawl and unique purpose'
        obs.append(dict(page=page,observed=a,previous=b,inspection=index.get(page,'Unknown'),decision=decision))
        lines.append(f"- {page} · {index.get(page,'Not inspected')} · {decision}. Current page impressions {a[0]}, clicks {a[1]}.")
    lines+=['','## Two review briefs','']
    byquery=defaultdict(set)
    for q,url,im,click,pos in evidence['segments']['0query page']:
        if im>=3:byquery[q].add(urlsplit(url).path)
    for page,q,action,im,pos,_ in evidence['briefs']:
        lines+=['### '+q,'',f'{page} received or inherited {im} query impressions at position {pos:.1f}. {action}.']
        for market_code,term,volume,difficulty,_ in market.get('demand',[]):
            if term==q:lines.append(f'- {market_code} · estimated searches {volume} · difficulty {difficulty}')
        for m,term,sample,count,unresolved,rank,rivals in market.get('ranks',[]):
            if term==q and sample.startswith('depth'):lines.append(f'- {m} · {count} organic results · {unresolved} unresolved · position {rank} · compare {rivals}')
        if len(byquery[q])>1:lines.append('Check overlap across '+', '.join(sorted(byquery[q])))
        lines+=['','Before a new experiment, check other changes on this page. Verify each claim and record the test date, control queries, reviewer and decision.','']
    lines+=['## Monthly opportunity review','','Candidate domains from competitor samples. Check topical relevance, audience, independence and editorial standards before considering contact. No outreach is authorised.','']
    lines.extend(f'- {domain} · shared by {n} competitors' for domain,n in market.get('referrals',[])[:10] if n>=2)
    lines+=['','## Quarterly review','','Review the service mix against attributed enquiries, verified trials and paid invoices grouped by currency. Check for unknown sources and sample size before expanding markets. Review accessibility of all tools, review previous experiments and validate cost per usable result.','']
    memo='\n'.join(lines)
    (out/'decisions.md').write_text(memo)
    (out/'decisions.json').write_text(json.dumps(obs,indent=2))
    year,week,_=now.isocalendar()
    for key in (f'{year}-W{week:02}',now.strftime('%Y-%m'),f'{now.year}-Q{(now.month-1)//3+1}'):
        p=out/(key+'-review.md')
        if not p.exists():p.write_text(memo)
    return '<h2>Review decisions</h2><pre style="white-space:pre-wrap">'+html.escape(memo)+'</pre>'
