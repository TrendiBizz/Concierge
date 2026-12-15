"""Second provider after the initial link provider returned no results. Shared budget."""
from pilot import domains,call
import sys
if __name__=='__main__' and sys.argv[1:]==['authorised-pilot']:
    for host in ['trendibizz.com']+domains:
        call(('ref-'+host,'serpstat.web.linking_domains.list',25000,
              dict(method='SerpstatBacklinksProcedure.getRefDomains',id='1',params=dict(query=host,size=50,page=1))))
