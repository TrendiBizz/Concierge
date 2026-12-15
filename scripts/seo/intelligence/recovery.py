"""Check historical public paths on the owned site. No external redirects or outreach."""
import json,re,csv,datetime as dt
from pathlib import Path
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor
import requests
from wallet import R
ROOT=Path(__file__).resolve().parents[1]
def check(path):
    try:
        r=requests.get('https://trendibizz.com'+path,timeout=12,allow_redirects=False,stream=True)
        with r:
            return [path,r.status_code,r.headers.get('Location','')[:250]]
    except requests.RequestException:return [path,None,'unknown']
def run():
    data=json.loads((R/'latest.json').read_text())['segments']
    urls=[row[0] for k in ['0page','1page'] for row in data[k]]
    with (ROOT/'backlinks/links.csv').open() as f:urls.extend(row['target_url'] for row in csv.DictReader(f))
    paths=sorted({urlsplit(u).path for u in urls if urlsplit(u).hostname=='trendibizz.com' and re.fullmatch('/[a-zA-Z0-9_./-]*',urlsplit(u).path) and '..' not in urlsplit(u).path and not urlsplit(u).path.startswith(('/api/','/admin','/owner','/auth'))})
    with ThreadPoolExecutor(3) as pool:rows=list(pool.map(check,paths[:100]))
    output={'date':str(dt.date.today()),'targets':len(paths),'checked':len(rows),'exceptions':[x for x in rows if x[1]!=200]}
    (R/'recovery.json').write_text(json.dumps(output,indent=2))
    print(len(rows),'checked',len(output['exceptions']),'review')
if __name__=='__main__':run()
