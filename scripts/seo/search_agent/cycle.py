"""Local review scheduler. Runs only free checks and reads saved pilot outputs."""
import datetime as dt, subprocess, sys, json, os, fcntl, html
from pathlib import Path
HERE=Path(__file__).resolve().parent
DIR=Path.home()/'OpenBot/Shared/trendi-seo/review'
DIR.mkdir(mode=0o700,exist_ok=True)
os.umask(0o077)
today=dt.date.today()
def run():
    actions=[('evidence.py',[]),('review.py',[]),('public_review.py',[]),('outcomes.py',[])]
    if today.weekday()==0:actions.append(('opportunities.py',['--no-gsc','--no-probe']))
    status={}
    for script,args in actions:
        try:
            res=subprocess.run([sys.executable,str(HERE/script),*args],capture_output=True,text=True,timeout=360)
            status[script]=res.returncode
            (DIR/(script+'.log')).write_text(res.stdout+res.stderr)
            if script=='public_review.py' and res.stdout.startswith('{'):
                (DIR/(str(today)+'-public.json')).write_text(res.stdout)
        except Exception as e:status[script]=type(e).__name__
    if (HERE/'browser.cjs').exists() and (Path.home()/'work-staging/argo-video/node_modules/playwright').exists():
        env={**os.environ,'NODE_PATH':str(Path.home()/'work-staging/argo-video/node_modules')}
        try:
            result=subprocess.run(['/opt/homebrew/bin/node',str(HERE/'browser.cjs')],env=env,capture_output=True,text=True,timeout=100)
            status['browser']=result.returncode
            (DIR/'browser.log').write_text(result.stdout+result.stderr)
        except Exception as e:status['browser']=type(e).__name__
    else:status['browser']='not installed'
    current=json.loads((DIR/'latest.json').read_text())
    schedule=[]
    for day in (14,28,56,84):
        date=dt.date(2026,12,16)+dt.timedelta(days=day)
        schedule.append([day,str(date),'review due' if today>=date else 'observing'])
    audit={'date':str(today),'results':status,'release_review':schedule,'data_date':current['end']}
    if status.get('public_review.py')==0:
        tests=json.loads((DIR/'public_review.py.log').read_text())
        browser=3 if status.get('browser')==0 else 0
        audit['public']={'passed':tests['passed']+browser,'total':tests['total'],'utc':tests['utc']}
    if status.get('evidence.py')==0:
        market=json.loads((DIR/'market.json').read_text())
        audit['pilot']={'observed_date':'2026-12-16','coverage':market['received'],'receipt_usd':market['cost_usd'],'first_page_gaps':len(market['missing'])}
    report=DIR/'index.html'
    s=report.read_text().split('<!-- audit -->')[0]
    s=s.replace('<h1>Organic search review</h1>','<h1>Organic search review</h1><p><a href="market.html">Treg market research</a> · <a href="#outcomes">Outcomes and job status</a> · <a href="https://trendibizz.com/search-review.txt">Public method</a></p>') if 'href="market.html"' not in s else s
    s+='<!-- audit --><p><a href="opportunities.html">Buyer intent, competitor links and AI sources</a> · <a href="executive.md">Weekly priorities and draft checks</a></p><h2 id="outcomes">Job status · zero means success</h2><pre>'+html.escape(json.dumps(audit,indent=2))+'</pre>'
    if (DIR/'aggregates.json').exists():
        s+='<h2>Trailing 28 days · enquiries, trials and paid invoices</h2><p>Empty lists mean no matching records. Resolved enquiries do not establish sales. Revenue is gross cents by currency, attributed only for linked verified trials.</p><pre>'+html.escape((DIR/'aggregates.json').read_text())+'</pre>'
    from decisions import build
    s+=build(DIR)
    report.write_text(s)
    (DIR/'heartbeat.json').write_text(json.dumps(audit,indent=2))
    if not any(status.values()):
        report_run=subprocess.run([sys.executable,str(HERE.parent/'intelligence/analyse.py')],capture_output=True,text=True,timeout=90)
        (DIR/'analyse.log').write_text(report_run.stdout+report_run.stderr)
        status['intelligence']=report_run.returncode
        (DIR/'heartbeat.json').write_text(json.dumps(audit,indent=2))
    if status.get('intelligence')==0:
        for task in ('journey','business_report','expansion_report','executive','property_reports'):
            proc=subprocess.run([sys.executable,str(HERE.parent/'intelligence'/(task+'.py'))],capture_output=True,text=True,timeout=180)
            (DIR/(task+'.log')).write_text(proc.stdout+proc.stderr)
            status[task]=proc.returncode
        (DIR/'heartbeat.json').write_text(json.dumps(audit,indent=2))
    print(audit)
    if any(status.values()): raise SystemExit(1)
if __name__=='__main__':
    with (DIR/'cycle.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run()
