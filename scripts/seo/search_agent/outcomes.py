"""Local-only, approved aggregate SELECTs. No browser, tenant or contact identifiers returned."""
from pathlib import Path
import subprocess,os,json,datetime
ROOT=Path(__file__).resolve().parent
def collect(out):
    sections=['enquiry_sources','trial_sources','outcomes']
    sql="BEGIN READ ONLY;\nSET LOCAL statement_timeout='10s';\n"
    for section in sections:
        body=(ROOT/(section+'.sql')).read_text().strip().rstrip(';')
        sql+="SELECT coalesce(jsonb_agg(summary),'[]'::jsonb) FROM (\n"+body+"\n) summary;\n"
    sql+='ROLLBACK;\n'
    r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=10','-o','IdentitiesOnly=yes','-i',str(Path.home()/'work-staging/concierge-integration/Concierge'),'root@152.42.239.240','podman exec -i trendi-postgres-1 psql -X -qAt -v ON_ERROR_STOP=1 -U postgres -d concierge'],text=True,input=sql,capture_output=True,timeout=60,check=True)
    rows=[json.loads(s) for s in r.stdout.splitlines() if s.strip()]
    if len(rows)!=3: raise ValueError('incomplete aggregate response')
    result=dict(zip(sections,rows),asof=str(datetime.date.today()))
    tmp=out/'aggregates.tmp'
    tmp.write_text(json.dumps(result,indent=1))
    tmp.replace(out/'aggregates.json')
    print('aggregate groups',list(map(len,rows)))
if __name__=='__main__':
    os.umask(0o077)
    collect(Path.home()/'OpenBot/Shared/trendi-seo/review')
