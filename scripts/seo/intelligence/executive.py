"""Read local aggregates only. Never publish, spend or merge a draft."""
import datetime as dt
import json
import os
from pathlib import Path
import subprocess as sp
import sys

ROOT = Path(__file__).resolve().parents[3]
R = Path.home()/'OpenBot/Shared/trendi-seo/review'
TITLES = {
    '/ai-office-cost': ('AI Receptionist Cost &amp; Pricing | $199/Month | Trendi',
                        'AI Receptionist Cost | USD $199/month + usage | Trendi'),
    '/seo': ('SEO &amp; AI Visibility Services | Weekly Reports | Trendi',
             'SEO &amp; AI Visibility | Track Rankings and AI Mentions | Trendi'),
    '/concierge': ('AI Receptionist &amp; AI Answering Service for Business | Trendi',
                   'AI Receptionist for Calls, Website Chat and Bookings | Trendi'),
}


def read(name):
    return json.loads((R/(name+'.json')).read_text())


def movements(sites):
    for site, data in sites.items():
        for path, change in data.get('changes', {}).items():
            added = change.get('new_links', [])
            removed = change.get('removed_links', [])
            if data['checks'].get(path) == 200 and (change.get('amounts_changed') or len(added)+len(removed) >= 5):
                yield [data['date'], site, path, bool(change.get('amounts_changed')), len(added), len(removed)]


def rank(item, aggregates):
    path = item['page']
    paid = any(r.get('landing') == path and (r.get('gross_cents') or 0) > 0 for r in aggregates['outcomes'])
    enquiries = sum(r['enquiries'] for r in aggregates['enquiry_sources'] if r.get('entry_landing') == path)
    return paid, enquiries, item['priority']


def draft(actions, week):
    dest = Path.home()/'trendi-wt'/('seo-proposal-'+week)
    if dest.exists():
        changed=sp.check_output(['git','diff','--name-only','--','website'],cwd=dest,text=True).splitlines()
        if changed and all((ROOT/f).exists() and (dest/f).read_bytes()==(ROOT/f).read_bytes() for f in changed):
            return None
        return str(dest)
    for item in actions:
        path = item['page']
        if path not in TITLES or item['clicks'] or item['impressions'] < 30:
            continue
        old, new = TITLES[path]
        target = 'website'+path+'.html'
        source = (ROOT/target).read_text()
        if '<title>'+old+'</title>' not in source:
            continue
        sp.run(['git','worktree','add','-b','seo/proposal-'+week,str(dest),'HEAD'],cwd=ROOT,check=True)
        (dest/target).write_text(source.replace(old,new))
        record = dict(change='Draft title for '+path,customer_effect='Clarify the search result.',
                      verification='Run site and link checks before review.',offer_decision='Included',addon_ids=[])
        (dest/'docs/changes'/(str(dt.date.today())+'-seo-proposal.json')).write_text(json.dumps(record,indent=2)+'\n')
        return str(dest)
    return None


def run():
    os.umask(0o077)
    week = dt.date.today().strftime('%G-W%V')
    latest, intel, totals = read('latest'), read('intelligence'), read('aggregates')
    actions = sorted(intel['actions'],key=lambda a: rank(a,totals),reverse=True)
    alerts = list(movements(read('competitors')))
    if alerts and (not (R/'major-changes.json').exists() or alerts != read('major-changes')):
        sp.run(['osascript','-e','display notification "Check major-changes.json for pricing or navigation changes" with title "Trendi SEO"'],timeout=10,check=True)
        (R/'major-changes.json').write_text(json.dumps(alerts))
    proposal = draft(actions,week) if latest['run']==str(dt.date.today()) else None
    lines = ['# Search review '+week, 'Search Console through '+latest['end']]
    for label in ('property','previous'):
        row = latest[label]
        lines.append(f"{label} · {row['impr']} impressions · {row['clicks']} clicks · position {row['pos']:.1f}")
    evidence=read('expansion')
    research=evidence['results']
    lines+=['## Buyer priorities and citation research', 'See opportunities.html for the source pages and the collection date. Review the current experiments before editing.']
    for q,path,label,confidence,impressions,clicks,*_ in research['queue'][:5]:
        lines.append(f'- {path} · {q} · {label} · impressions {impressions} · clicks {clicks}')
    for key in ['overlap','decay','internal','prospects','sources','comments','video']:
        lines.append(f"- {key} · {len(research[key])} observations")
    lines += ['## Review queue', 'Ordered by positive receipts, enquiry count, then search priority. Landing pages do not establish causality.']
    for a in actions[:12]:
        paid, count, score = rank(a,totals)
        lines.append(f"- {a['page']} · {a['query']} · receipts {paid} · enquiries {count} · score {score} · "+', '.join(a['actions']))
    lines += ['## Competitor changes', json.dumps(alerts), '## Draft', str(proposal),
              'Review the diff manually. Keep experiments unpublished during an overlapping observation window.',
              '## Release checks', (R/'decisions.md').read_text(),
              'Consider reverting only the affected edit if equivalent 28-day periods show lower clicks and enquiries after ruling out tracking or indexing failures.']
    if proposal:
        for cmd in (['git','diff','--check'],[sys.executable,'scripts/seo/site_seo.py','check'],[sys.executable,'scripts/seo/link_audit.py']):
            sp.run(cmd,cwd=proposal,check=True,timeout=45)
        lines.append('Draft checks passed.')
    for name in ('executive',week):
        (R/(name+'.md')).write_text('\n\n'.join(lines)+'\n')


if __name__=='__main__':
    run()
