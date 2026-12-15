"""One retry for explicit provider error 40101, reusing its original priced job."""
from pilot import root,call,ThreadPoolExecutor
import sys,json
def repair():
    rows=[json.loads(x) for x in (root/'reservations.jsonl').read_text().splitlines()]
    for r in rows:
        p=root/(r['name']+'.json')
        if r['name'].startswith('repair_') or not p.exists():continue
        j=json.loads(p.read_text())['result']
        if 'tasks' in j and j['tasks'][0]['status_code']==40101:
            yield ('repair_'+r['name'],r['provider'],r['cap'],r['body'])
if __name__=='__main__' and sys.argv[1:]==['authorised-pilot']:
    with ThreadPoolExecutor(3) as ex:list(ex.map(call,repair()))
