"""Fill missing first-page cells once. No retries for a success. Shared ledger locks and caps apply."""
from pilot import root,terms,call,ThreadPoolExecutor,markets
import json,sys

def gaps():
    reservations={j['name']:j for j in map(json.loads,(root/'reservations.jsonl').read_text().splitlines())}
    failures={line.split()[0] for line in (root.parent/'pilot.log').read_text().splitlines() if ' failed ' in line}
    for i,q in enumerate(terms):
        for m,n in markets.items():
            key=f'first-{i:03}-{m}'
            if key not in reservations:
                yield key,'dataforseo.google.serp.organic',2000,[dict(keyword=q,location_code=n,language_code='en',depth=10,device='desktop')]
            elif key in failures:
                yield key.replace('first-','retry-'),'dataforseo.google.serp.organic',2000,[dict(keyword=q,location_code=n,language_code='en',depth=10,device='desktop')]
if __name__=='__main__' and sys.argv[1:]==['authorised-pilot']:
    with ThreadPoolExecutor(4) as pool:list(pool.map(call,gaps()))
