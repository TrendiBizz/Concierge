"""Authenticated, on-demand business reports. No client-selected tenant or cross-business join."""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from fastapi import Response, Depends
from . import db, owner_auth

def origin(site):
    try:
        u=urlsplit(site or '')
        if u.scheme in ('http','https') and u.hostname and '.' in u.hostname and not u.username and not u.password:
            return u.scheme+'://'+u.hostname.encode('idna').decode()
    except (ValueError,UnicodeError):
        pass
    return None

async def summary(response: Response, user=Depends(owner_auth.current_user)):
    from .licensing import require
    owner_auth.require_role(user,'owner')
    tid=user['tenant_id']
    await require(tid,'seo')
    response.headers['Cache-Control']='private, no-store'
    end=datetime.now(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
    mid=end-timedelta(days=28)
    start=mid-timedelta(days=28)
    async with db.pool().acquire() as c:
        async with c.transaction(isolation='repeatable_read',readonly=True):
            site=await c.fetchrow('SELECT name,site_url,licence_features FROM tenants WHERE id=$1',tid)
            result={'business':site['name'],'origin':origin(site['site_url']),'through':(end-timedelta(days=1)).date().isoformat(),
                    'period_days':28,'basis':'All channels, complete UTC days. Wins use current status of leads created in the window. Payments use payment date.'}
            if not {'crm','reports'}.issubset(site['licence_features']):
                return dict(result,available=False)
            leads=await c.fetch("""SELECT created_at >= $3 AS recent, count(*) AS leads,
                count(*) FILTER(WHERE status='won') AS wins,
                count(*) FILTER(WHERE lower(utm->>'utm_medium')='organic' OR lower(utm->>'medium')='organic') AS tagged
                FROM leads WHERE tenant_id=$1 AND created_at >= $2 AND created_at < $4 GROUP BY 1""",tid,start,mid,end)
            payments=await c.fetch("""SELECT paid_at >= $3 AS recent,currency,sum(amount_cents)::bigint AS cents
                FROM invoice_payments WHERE tenant_id=$1 AND status='paid' AND paid_at >= $2 AND paid_at < $4 GROUP BY 1,2 ORDER BY currency""",tid,start,mid,end)
    for key,recent in [('current',True),('previous',False)]:
        block=next((dict(r) for r in leads if r['recent']==recent),dict(leads=0,wins=0,tagged=0))
        block.pop('recent',None)
        block['paid_cents']={r['currency']:r['cents'] for r in payments if r['recent']==recent}
        result[key]=block
    return dict(result,available=True)
