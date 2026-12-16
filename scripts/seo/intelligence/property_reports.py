"""Private operator reports only. Require both local opt-in and current Google access."""
import datetime as dt
import json
import os
from pathlib import Path
import re
from urllib.parse import quote
from journey import Credentials, AuthorizedSession

CONFIG=Path.home()/'.config/trendi-seo'
OUT=CONFIG/'property-reports'
BASE='https://www.googleapis.com/webmasters/v3/sites'

def collect(session, properties, today, folder):
    allowed=session.get(BASE,timeout=15)
    allowed.raise_for_status()
    grants={v['siteUrl'] for v in allowed.json().get('siteEntry',[])
            if v['permissionLevel'] in ('siteOwner','siteFullUser','siteRestrictedUser')}
    failures=[]
    for prop in sorted(set(properties)):
        if not re.fullmatch(r'sc-domain:(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,63}',prop):
            raise ValueError('Expected verified domain property')
        dest=folder/prop.split(':')[1]
        dest.mkdir(mode=0o700,parents=True,exist_ok=True)
        report=dest/'latest.json'
        report.unlink(missing_ok=True)
        if prop not in grants:
            failures.append(prop)
            continue
        result=dict(property=prop,checked=str(today))
        try:
            for key,lag in [('current',4),('previous',32)]:
                end=today-dt.timedelta(days=lag)
                period=dict(startDate=str(end-dt.timedelta(days=27)),endDate=str(end))
                r=session.post(BASE+'/'+quote(prop,safe='')+'/searchAnalytics/query',json=period,timeout=15)
                r.raise_for_status()
                rows=r.json().get('rows',[])
                result[key]=dict(period,metrics={k:rows[0][k] for k in ('impressions','clicks','position','ctr')} if rows else None)
            tmp=report.with_suffix('.tmp')
            tmp.write_text(json.dumps(result,indent=2))
            tmp.replace(report)
        except Exception:
            failures.append(prop)
    if failures:raise RuntimeError('Check authorisation and report requests for '+str(len(failures))+' properties')

if __name__=='__main__':
    os.umask(0o077)
    config=CONFIG/'approved-domains.json'
    properties=json.loads(config.read_text()) if config.exists() else []
    session=AuthorizedSession(Credentials.from_service_account_file(str(CONFIG/'gsc-sa.json'),scopes=['https://www.googleapis.com/auth/webmasters.readonly']))
    collect(session,['sc-domain:trendibizz.com',*properties],dt.date.today(),OUT)
