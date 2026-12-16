import os
import httpx
import pytest
from app import main,owner_auth
from app.seo_report import origin
from test_licensing import new,act
from test_n1_subscription import run

def test_domain_boundaries():
    assert origin('https://example.com/private?x=1')=='https://example.com'
    assert origin('https://user:pass@example.com') is None
    assert origin('javascript:alert(1)') is None

@pytest.mark.skipif(not os.getenv('TEST_DATABASE_URL'),reason='test database required')
def test_isolated_periods_and_authority():
    async def go(pool):
        async def create(slug):
            t=await new(slug,'https://'+slug+'.example.org')
            await act('trial',0,slug=slug)
            return t['id']
        a,b=await create('alpha'),await create('beta')
        for tid,days,status in [(a,1,'won'),(a,34,'lost'),(a,59,'new'),(b,3,'new'),(b,5,'new')]:
            await pool.execute("INSERT INTO leads(tenant_id,status,created_at) VALUES($1,$2,now()-$3*interval '1 day')",tid,status,days)
        async def token(tid,role):
            slug='alpha' if tid==a else 'beta'
            email=f'{role}@{slug}.test'
            uid=await pool.fetchval("INSERT INTO tenant_users(tenant_id,email,role,password_hash,active) VALUES($1,$2,$3,'',true) RETURNING id",tid,email,role)
            session=await owner_auth.issue_session_for_user(uid,email,role,slug)
            return {'Authorization':'Bearer '+session['access_token']}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),base_url='http://test') as c:
            url='/owner/seo/performance'
            assert (await c.get(url)).status_code in [401,403]
            h=await token(a,'owner')
            r=await c.get(url+'?tenant_id='+str(b),headers=h)
            assert r.status_code==200,r.text
            assert 'no-store' in r.headers['cache-control']
            assert r.json()['current']==dict(leads=1,wins=1,tagged=0,paid_cents={})
            assert r.json()['previous']['leads']==1
            assert (await c.get(url,headers=await token(b,'owner'))).json()['current']['leads']==2
            assert (await c.get(url,headers=await token(a,'viewer'))).status_code==403
            await pool.execute("UPDATE tenants SET licence_features=ARRAY['seo'] WHERE id=$1",a)
            assert (await c.get(url,headers=h)).json()['available'] is False
            await pool.execute("UPDATE tenants SET licence_until=now()-interval '1 second' WHERE id=$1",a)
            assert (await c.get(url,headers=h)).status_code==402
    run(go)
