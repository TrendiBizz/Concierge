"""Observe public pricing and linked pages on a fixed list. No login, scripts or arbitrary links."""
import os,json,re,time,hashlib,datetime as dt,urllib.robotparser as robots
from urllib.parse import urljoin,urlsplit
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import requests
from wallet import R
SITES=['smith.ai','www.goodcall.com','www.myaifrontdesk.com','synthflow.ai','www.retellai.com','www.bland.ai','www.ruby.com','aircall.io','www.dialpad.com','www.ringcentral.com']
class Page(HTMLParser):
    def __init__(self):
        super().__init__();self.links=set();self.text=[];self.skip=False
    def handle_starttag(self,t,a):
        if t in ('script','style','svg','noscript'):self.skip=True
        if t=='a' and dict(a).get('href'):self.links.add(dict(a)['href'])
    def handle_endtag(self,t):
        if t in ('script','style','svg','noscript'):self.skip=False
    def handle_data(self,d):
        if not self.skip:self.text.append(d.strip())
def fetch(url):
    with requests.get(url,headers={'User-Agent':'TrendiResearch/1.0 (+https://trendibizz.com)'},timeout=10,stream=True,allow_redirects=False) as r:
        if r.status_code!=200:return r.status_code,r.headers.get('Location','')
        body=bytearray()
        for part in r.iter_content(65536):
            body.extend(part)
            if len(body)>3000000:return 413,''
        return 200,body.decode('utf-8','replace')
def inspect(site):
    base='https://'+site
    try:
        status,rules=fetch(base+'/robots.txt')
        if status not in (200,404):return {'status':'robots '+str(status)}
        rp=robots.RobotFileParser();rp.parse(rules.splitlines())
        delay=max(2,rp.crawl_delay('TrendiResearch') or 0)
        if delay>15:return {'status':'deferred'}
        result={}
        for path in ['/','/pricing']:
            url=base+path
            if not rp.can_fetch('TrendiResearch',url):result[path]={'status':'excluded'};continue
            time.sleep(delay)
            code,body=fetch(url)
            if code in (301,302,307,308) and body:
                final=urljoin(url,body)
                if urlsplit(final).scheme=='https' and urlsplit(final).netloc==site and rp.can_fetch('TrendiResearch',final):
                    time.sleep(delay)
                    code,body=fetch(final)
                    url=final
            row={'status':code,'url':url};result[path]=row
            if code!=200:continue
            p=Page();p.feed(body)
            urls=[urlsplit(urljoin(base,x)) for x in p.links]
            row['pages']=sorted({x.path for x in urls if x.hostname==site and len(x.path)<180})[:250]
            row['amounts']=sorted(set(re.findall(r'\$\s?\d[\d,.]*',' '.join(p.text))))[:30]
        return result
    except Exception as exc:return {'status':type(exc).__name__}
def main():
    os.umask(0o077)
    today=str(dt.date.today());out=R/'competitors.json'
    prev=json.loads(out.read_text()) if out.exists() else {}
    report={}
    with ThreadPoolExecutor(4) as pool:
        for site,obs in zip(SITES,pool.map(inspect,SITES)):
            old=prev.get(site,{}).get('baseline',{})
            base=dict(old);delta={}
            for path in ['/','/pricing']:
                row=obs.get(path,{})
                if row.get('status')!=200:continue
                if path in old:
                    delta[path]=dict(new_links=sorted(set(row['pages'])-set(old[path]['pages'])),removed_links=sorted(set(old[path]['pages'])-set(row['pages'])),amounts_changed=row['amounts']!=old[path]['amounts'])
                base[path]=dict(row,date=today)
            report[site]=dict(date=today,checks={k:v.get('status') if isinstance(v,dict) else v for k,v in obs.items()},changes=delta,baseline=base)
    payload=json.dumps(report,indent=1)
    (R/(today+'-competitors.json')).write_text(payload)
    tmp=out.with_suffix('.new');tmp.write_text(payload);tmp.replace(out)
    print('sites with readable pages',sum(any(x==200 for x in v['checks'].values()) for v in report.values()))
if __name__=='__main__':main()
