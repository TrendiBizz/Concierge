"""Free daily collection. Private local evidence only. No posting, billing or release access."""
import csv, datetime as dt, json, os, html, collections, subprocess, fcntl
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
import requests
from google.oauth2 import service_account
from google.auth.transport.requests import Request
from measure import agg,gsc,save,op
from panel import terms
BASE='https://trendibizz.com'
HOME=Path.home()
OUT=op.SEO/'review'
TODAY=dt.date.today()
DELTA=dt.timedelta
SCOPE=['','concierge','seo','ai-answering-service','after-hours-answering','ai-office-cost','ai-receptionist-cost','pricing','concierge/add-ons','seo/add-ons']
def write(path,txt):
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(txt)
    tmp.replace(path)
def inspect(pair):
    p,token=pair
    r=requests.post('https://searchconsole.googleapis.com/v1/urlInspection/index:inspect',json={'inspectionUrl':BASE+'/'+p,'siteUrl':'sc-domain:trendibizz.com'},headers={'Authorization':'Bearer '+token},timeout=45)
    r.raise_for_status()
    j=r.json()['inspectionResult']['indexStatusResult']
    return ['/'+p,j.get('coverageState'),j.get('googleCanonical'),j.get('lastCrawlTime')]
def get(pair):
    period,dims=pair
    end=TODAY-DELTA(days=4+period*28)
    return (str(period)+dims,gsc(end-DELTA(days=27),end,dims.split()))
def simplify(rows):
    return [[*x['keys'],x['impressions'],x['clicks'],round(x['position'],2)] for x in sorted(rows,key=lambda x:-x['impressions'])]
def run():
    with ThreadPoolExecutor(4) as ex:
        data=dict(ex.map(get,[(i,d) for i in (0,1) for d in ('','query','page','country','device','query page','date')]))
        if any(not data[str(i)] for i in [0,1]): raise ValueError('missing Google property totals')
        c=service_account.Credentials.from_service_account_file(str(HOME/'.config/trendi-seo/gsc-sa.json'), scopes=['https://www.googleapis.com/auth/webmasters.readonly'])
        c.refresh(Request())
        indexed=list(ex.map(inspect,[(p,c.token) for p in SCOPE]))
    now,prev=[agg(data[str(i)]) for i in [0,1]]
    qs=data['0query']
    bands=lambda k:sum(x['position']<=k and x['impressions']>=3 for x in qs)
    save(OUT/'scorecard.csv',dict(date=TODAY,impr=now['impr'],clicks=now['clicks'],avg_pos=round(now['pos'],2),q_top10=bands(10),q_top20=bands(20),q_top50=bands(50),queries=len(qs),prev_impr=prev['impr'],prev_clicks=prev['clicks']))
    markets=[]; rivals=collections.Counter(); weak=collections.defaultdict(list)
    for m in ('us','uk','au','nz'):
        path=max((op.SEO/'monitor/serp'/m).glob('????-??-??.csv'),default=None)
        if not path: continue
        rows=[r for r in csv.DictReader(path.open()) if r['ok'].lower()=='true']
        markets.append([m,path.stem,len(rows),sum(bool(r['position']) for r in rows)])
        for r in rows:
            names=[x for x in r['competitors'].split(';') if x and 'trendibizz.com' not in x]
            rivals.update(set(names))
            if names: weak[r['term']].append(100*sum(any(z in n for z in op.UGC) for n in names)/len(names))
    # Use the stored pilot as a dated signal, never as an evergreen ranking.
    if (OUT/'market.json').exists() and 0 <= (TODAY-dt.date(2026,12,16)).days <= 28:
        market=json.loads((OUT/'market.json').read_text())
        for m,q,kind,rows,missing,place,rivals in market['ranks']:
            domains=[x for x in rivals.split(', ') if x]
            if kind=='first' and len(domains)>=3:
                weak[q].append(100*sum(any(z in h for z in op.UGC) for h in domains)/len(domains))
    candidates=[]
    for q,url,im,click,pos in simplify(data['0query page']):
        old=urlsplit(url).path
        target=terms.get(q,'/ai-office-cost' if old=='/ai-receptionist-cost' else old)
        buyer=any(t in q for t in ('receptionist','answering service','price','cost','pricing','seo services','appointment booking'))
        scores=[100 if buyer else 35,min(100,im*2),100 if 4<=pos<=20 else 65 if pos<=40 else 25,
            sum(weak[q])/len(weak[q]) if weak[q] else None,None,
            100 if (op.ROOT/'website'/((target.strip('/') or 'index')+'.html')).exists() else 0]
        # Missing conversion and competitive data contribute no points. Report coverage.
        pairs=[(v,w) for v,w in zip(scores,[25,20,15,15,15,10]) if v is not None]
        pts=sum(v*w for v,w in pairs)/100
        candidates.append([round(pts,1),sum(w for v,w in pairs),q,target,im,pos,click,old])
    candidates.sort(reverse=True)
    plans=[]
    for score,coverage,q,page,im,pos,click,old in candidates:
        if page in [x[0] for x in plans] or im<8 or page=='/terms':continue
        action='Review indexing and query intent' if pos>40 else 'Compare offer, examples and competing answers' if pos>10 else 'Test snippet and conversion path'
        plans.append([page,q,action,im,pos,'Draft only'])
        if len(plans)==2:break
    panel=max((op.SEO/'ai_panel/runs').glob('*.summary.json'),default=None)
    ai=json.loads(panel.read_text()) if panel else {}
    results={'run':str(TODAY),'end':str(TODAY-DELTA(days=4)),'property':now,'previous':prev,'inspection':indexed,'markets':markets,'rivals':rivals.most_common(20),'opportunities':candidates,'briefs':plans,'ai':{k:ai.get(k) for k in ('run_date','prompts','gemini_answered','complete','disclaimer')},'segments':{k:simplify(v) for k,v in data.items() if len(k)>1}}
    esc=lambda x:html.escape(str(x))
    def table(name,head,rows):
        return '<h2>'+esc(name)+'</h2><div><table><tr>'+''.join('<th>'+esc(h)+'</th>' for h in head.split('|'))+'</tr>'+''.join('<tr>'+''.join('<td>'+esc(c if c!=None else 'Unknown')+'</td>' for c in row)+'</tr>' for row in rows)+'</table></div>'
    report="""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Trendi | Search review</title>
    <style>body{font:16px/1.5 system-ui;background:#f5f8fa;color:#132f43;margin:4vw auto;width:92%;max-width:1150px}h2{margin-top:2em}div{overflow:auto}table{width:100%;border-collapse:collapse;background:white}th,td{text-align:left;padding:10px;border-bottom:1px solid #d7e4ec}th{background:#134d59;color:white}small{color:#006a69}tr:hover{background:#ebf8fc}</style>
    <small>TRENDI / INTERNAL ONLY</small><h1>Organic search review</h1>"""
    report+=f"Run {TODAY} · 28 days ending {results['end']} · compared with preceding 28 days"
    report+=table('Google Search Console','Period|Impressions|Clicks|CTR|Position',[[label,d['impr'],d['clicks'],f"{100*d['clicks']/d['impr']:.2f}%" if d['impr'] else 'Unknown',round(d['pos'],2)] for label,d in [('Current',now),('Previous',prev)]])
    report+='<p><a href="market.html">Treg market research</a> · <a href="#outcomes">Outcomes and job status</a> · <a href="https://trendibizz.com/search-review.txt">Public method</a></p>'
    records=[]
    for i,period in enumerate(['current','previous']):
        for row in simplify(data[str(i)+'query']):
            if any('\t' in str(v) or '\n' in str(v) for v in row):continue
            records.append('\t'.join([period]+list(map(str,row))))
    comparison=subprocess.run([str(OUT/'compare')],input='\n'.join(reversed(records)),text=True,capture_output=True,check=True)
    report+=table('Query movement · positive is better','Query|Impressions|Clicks|Position|Gain|Action',[row.split('\t') for row in comparison.stdout.splitlines()])
    report+=table('Index inspection','URL|Google status|Canonical|Crawl',indexed)
    report+=table('Next two reviews','Page|Query|Action|Impressions|Position|State',plans)
    report+=table('Priority by evidence','Points|Coverage %|Query|Destination|Impressions|Position|Clicks|Reported URL',candidates[:30])
    report+='Missing competitor and conversion evidence earns no points. Market snapshots may be older. Page and query totals differ from property totals.'
    for d in ('country','device','page','query'):
        report+=table(d.title(),d+'|Impressions|Clicks|Position',simplify(data['0'+d])[:30])
    report+=table('Observed top 10','Market|Snapshot|Completed|Placements',markets)+table('Domains in sampled results','Domain|Searches',results['rivals'])
    report+='<h2>AI panel quality</h2>'+esc(results['ai'])+'<p>Incomplete or ungrounded panels cannot establish AI visibility. Revenue and acquisition costs require verified CRM and billing data.</p>'
    report+=table('Experiment review calendar','URL|Change|Day 14|Day 28|Day 56|Day 84',[[r['url'],r['change']]+[dt.date.fromisoformat(r['date'])+DELTA(days=i) for i in (14,28,56,84)] for r in list(csv.DictReader((op.SEO/'changes.csv').open()))[::-1] if r['status']=='live'][:15])
    write(OUT/(str(TODAY)+'.json'),json.dumps(results,indent=1))
    write(OUT/'index.html',report)
    write(OUT/'latest.json',json.dumps(results,indent=1))
    print(TODAY,now,prev,len(candidates),'query/page pairs',len(indexed),'inspections',flush=True)
if __name__=='__main__':
    os.umask(0o077)
    OUT.mkdir(exist_ok=True)
    with (OUT/'job.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run()
