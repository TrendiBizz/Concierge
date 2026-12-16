"""Read only GA4 property for the production measurement ID. No user IDs or raw URLs."""
import datetime as dt,json,os
from pathlib import Path
from google.oauth2.service_account import Credentials
from google.auth.transport.requests import AuthorizedSession
from wallet import R
EVENTS=['page_view','pricing_view','pricing_link_click','addon_selected','trial_link_click','setup_link_click','generate_lead','report_export_click']
def discover(s):
    base='https://analyticsadmin.googleapis.com/v1beta/'
    def pages(path,key):
        params={}
        for _ in range(10):
            resp=s.get(base+path,params=params,timeout=20);resp.raise_for_status()
            d=resp.json();yield from d.get(key,[])
            if not d.get('nextPageToken'):break
            params['pageToken']=d['nextPageToken']
    for a in pages('accountSummaries','accountSummaries'):
        for p in a.get('propertySummaries',[]):
            for stream in pages(p['property']+'/dataStreams','dataStreams'):
                data=stream.get('webStreamData',{})
                if data.get('measurementId')=='G-RF9KSYC84Y' and data.get('defaultUri','').rstrip('/') in ('https://trendibizz.com','https://www.trendibizz.com'):
                    return p['property'],stream['name'].split('/')[-1]
def fetch():
    c=Credentials.from_service_account_file(str(Path.home()/'.config/trendi-seo/gsc-sa.json'),scopes=['https://www.googleapis.com/auth/analytics.readonly'])
    s=AuthorizedSession(c)
    match=discover(s)
    if not match:return dict(status='Blocked: no matching Analytics stream accessible')
    prop,stream=match
    fields=['eventName','sessionDefaultChannelGroup','deviceCategory']
    out={}
    for label,start,end in [('current',31,4),('previous',59,32),('recent',3,0)]:
        payload=dict(dateRanges=[dict(startDate=f'{start}daysAgo',endDate=f'{end}daysAgo' if end else 'today')],dimensions=[{'name':f} for f in fields],metrics=[{'name':'eventCount'},{'name':'totalUsers'}],dimensionFilter={'andGroup':{'expressions':[{'filter':{'fieldName':'eventName','inListFilter':{'values':EVENTS}}},{'filter':{'fieldName':'streamId','stringFilter':{'value':stream,'matchType':'EXACT'}}}]}})
        resp=s.post('https://analyticsdata.googleapis.com/v1beta/'+prop+':runReport',json=payload,timeout=40)
        resp.raise_for_status()
        out[label]=[[v['value'] for v in x['dimensionValues']+x['metricValues']] for x in resp.json().get('rows',[])]
    return dict(status='Connected',**out)
if __name__=='__main__':
    os.umask(0o077)
    try:d=fetch()
    except Exception as e:d=dict(status='Unavailable: '+type(e).__name__)
    d['checked']=str(dt.date.today())
    path=R/'journey.json';tmp=path.with_suffix('.new')
    tmp.write_text(json.dumps(d,indent=2));tmp.replace(path)
    print(d['status'])
