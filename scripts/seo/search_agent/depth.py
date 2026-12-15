"""Supplement the pilot with depth, difficulty, and domain evidence, using the same locked budget."""
from pilot import call, markets, terms, domains, root, ThreadPoolExecutor
def jobs():
    for m,n in markets.items():
        yield 'difficulty-'+m,'dataforseo.x.dataforseo-labs-google-bulk-keyword-difficulty-live',24000,[dict(location_code=n,language_code='en',keywords=list(terms))]
    for host in ['trendibizz.com']+domains:
        yield 'links-'+host,'seranking.web.linking_domains.list',8950,dict(target=host,mode='domain',limit=50)
    for i in [0,1,8,9,14,17,19,20,21,22,25,33,39,63,72,84]:
        for m,n in markets.items():
            yield f'depth-{i:03}-{m}','dataforseo.google.serp.organic',20000,[dict(keyword=list(terms)[i],location_code=n,language_code='en',depth=100,device='desktop')]
if __name__=='__main__':
    import sys
    if sys.argv[1:]==['authorised-pilot']:
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(call,jobs()))
