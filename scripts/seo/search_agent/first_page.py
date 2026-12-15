"""Complete previously unreserved cells in reverse priority and retry explicit first-page failures once."""
from pilot import call,root,terms,markets,ThreadPoolExecutor
import sys
def tasks():
    failed={line.split()[0] for line in (root.parent/'pilot.log').read_text().splitlines() if ' failed ' in line}
    for i,q in reversed(list(enumerate(terms))):
        for m,n in markets.items():
            name=f'first-{i:03}-{m}'
            if name in failed:name=name.replace('first-','retry-')
            yield name,'dataforseo.google.serp.organic',2000,[dict(keyword=q,location_code=n,language_code='en',depth=10,device='desktop')]
if __name__=='__main__' and sys.argv[1:]==['authorised-pilot']:
    with ThreadPoolExecutor(6) as pool:list(pool.map(call,tasks()))
