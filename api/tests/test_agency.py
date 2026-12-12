"""Agency / sub-account mode: switching, roles, white-label, unlink, and hard tenant isolation."""
import asyncio

import pytest

from app import owner_auth
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


async def _user(pool, tenant, email, role="owner"):
    return await pool.fetchval("INSERT INTO tenant_users(tenant_id,email,role,password_hash) VALUES($1,$2,$3,'x') RETURNING id", tenant, email, role)


def _as(tenant, uid, role="owner", email="x@y.z", slug="acme"):
    """A client bound to a REAL user row (agency code looks the user up) via a real session token."""
    import httpx
    from app import main as app_main
    app_main.app.dependency_overrides.clear()
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="https://test")


async def _session(pool, uid):
    import secrets
    tok = secrets.token_urlsafe(24)
    await pool.execute("INSERT INTO tenant_sessions(user_id,token_hash,expires_at) VALUES($1,$2,now()+interval '1 hour')", uid, owner_auth.digest(tok))
    return {"authorization": f"Bearer {tok}"}


def test_agency_switch_dashboard_branding_unlink_and_isolation():
    async def run():
        pool = await _pool()
        try:
            home, other_home, loner = await _tenant("agency"), await _tenant("rival", "pk2"), await _tenant("loner", "pk3")
            boss = await _user(pool, home, "boss@agency.test", "owner")
            ed = await _user(pool, home, "ed@agency.test", "editor")
            view = await _user(pool, home, "view@agency.test", "viewer")
            rival = await _user(pool, other_home, "boss@rival.test", "owner")
            loner_owner = await _user(pool, loner, "o@loner.test", "owner")
            H = {n: await _session(pool, u) for n, u in (("boss", boss), ("ed", ed), ("view", view), ("rival", rival), ("loner", loner_owner))}
            import httpx
            from app import main as app_main
            c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="https://test")
            # nobody is an agency yet
            assert (await c.get("/owner/agency", headers=H["boss"])).status_code == 404
            assert (await c.post("/owner/agency", json={"name": "Acme Agency"}, headers=H["ed"])).status_code == 403
            assert (await c.post("/owner/agency", json={"name": "Acme Agency"}, headers=H["boss"])).status_code == 200
            assert (await c.post("/owner/agency", json={"name": "Again"}, headers=H["boss"])).status_code == 409
            # two clients, plus data inside each
            a1 = (await c.post("/owner/agency/clients", json={"name": "Client One"}, headers=H["boss"])).json()
            a2 = (await c.post("/owner/agency/clients", json={"name": "Client Two"}, headers=H["boss"])).json()
            # An agency cannot self-issue a paid licence by creating a client.
            assert (await c.post(f"/owner/agency/switch/{a1['id']}", headers=H["boss"])).status_code == 402
            from app import licensing
            for client in (a1, a2):
                await licensing.change(client["slug"], licensing.Change(action="monthly", version=0,
                    reason="Test bank receipt"), {"name":"Test admin","role":"superadmin"})
            await pool.execute("INSERT INTO leads(tenant_id,channel,status,value_cents) VALUES($1,'chat','new',5000),($1,'chat','new',2500)", a1["id"])
            await pool.execute("INSERT INTO leads(tenant_id,channel,status,value_cents) VALUES($1,'chat','new',700)", a2["id"])
            await pool.execute("INSERT INTO leads(tenant_id,channel,status,value_cents) VALUES($1,'chat','new',999999)", loner)   # not ours
            ov = (await c.get("/owner/agency", headers=H["view"])).json()                   # a viewer may look at the dashboard
            assert [x["name"] for x in ov["clients"]] == ["Client One", "Client Two"]
            assert {x["name"]: x["open_value_cents"] for x in ov["clients"]} == {"Client One": 7500, "Client Two": 700}
            assert ov["totals"]["leads_30d"] == 3 and ov["totals"]["open_value_cents"] == 8200      # loner's lead is not in it
            # other businesses see no agency at all
            assert (await c.get("/owner/agency", headers=H["rival"])).status_code == 404
            assert (await c.get("/owner/agency", headers=H["loner"])).status_code == 404
            assert (await c.post(f"/owner/agency/switch/{a1['id']}", headers=H["rival"])).status_code == 404
            assert (await c.post(f"/owner/agency/switch/{loner}", headers=H["boss"])).status_code == 404          # not a client
            assert (await c.post(f"/owner/agency/switch/{a1['id']}", headers=H["view"])).status_code == 403      # viewers cannot enter
            assert (await c.post("/owner/agency/clients", json={"name": "Sneaky"}, headers=H["ed"])).status_code == 403
            # white label
            assert (await c.get("/owner/agency/white-label", headers=H["boss"])).json() == {"white_label": None}
            bad = lambda **kw: c.put("/owner/agency/brand", json=kw, headers=H["boss"])
            assert (await bad(logo_url="http://x/logo.png")).status_code == 422 and (await bad(accent="red")).status_code == 422 and (await bad(custom_domain="not a domain")).status_code == 422
            ok = await bad(brand_name="Acme Digital", logo_url="https://cdn.acme.test/l.png", accent="#112233", custom_domain="App.Acme.test")
            assert ok.status_code == 200 and ok.json()["brand"]["custom_domain"] == "app.acme.test"
            # enter client one as the owner, then as the editor
            sw = (await c.post(f"/owner/agency/switch/{a1['id']}", headers=H["boss"])).json()
            D = {"authorization": "Bearer " + sw["token"]}
            who = (await c.get("/owner/agency/whoami", headers=D)).json()
            assert who["delegated"] and who["role"] == "owner"
            wl = (await c.get("/owner/agency/white-label", headers=D)).json()["white_label"]
            assert wl["brand_name"] == "Acme Digital" and wl["accent"] == "#112233"
            # inside client one: sees only client one's data
            await pool.execute("INSERT INTO jobs(tenant_id,number,title) VALUES($1,1,'Client one job'),($2,1,'Client two secret job'),($3,1,'Loner secret job')", a1["id"], a2["id"], loner)
            seen = [j["title"] for j in (await c.get("/owner/jobs", headers=D)).json()["jobs"]]
            assert seen == ["Client one job"]                                    # only the client we are inside
            wrote = await c.post("/owner/jobs", json={"title": "made by agency"}, headers=D)
            assert wrote.status_code == 200 and await pool.fetchval("SELECT tenant_id FROM jobs WHERE title='made by agency'") == __import__("uuid").UUID(a1["id"])
            # a delegated session cannot administer the agency or become one
            assert (await c.get("/owner/agency", headers=D)).status_code == 404
            assert (await c.post("/owner/agency/clients", json={"name": "Sneaky"}, headers=D)).status_code == 404
            assert (await c.post("/owner/agency", json={"name": "Nested"}, headers=D)).status_code in (403, 409)
            assert (await c.post(f"/owner/agency/switch/{a2['id']}", headers=D)).status_code == 404            # no hopping between clients
            # editor gets editor, never owner
            sw2 = (await c.post(f"/owner/agency/switch/{a1['id']}", headers=H["ed"])).json()
            assert (await c.get("/owner/agency/whoami", headers={"authorization": "Bearer " + sw2["token"]})).json()["role"] == "editor"
            # return to the agency login
            back = (await c.post("/owner/agency/return", headers=D)).json()
            assert (await c.get("/owner/agency", headers={"authorization": "Bearer " + back["token"]})).status_code == 200
            assert (await c.get("/owner/agency/whoami", headers=D)).status_code == 401                          # delegated session destroyed
            # delegate users cannot log in by password
            assert await owner_auth.login_for_tenant(a1["slug"], f"agency-owner-{str(await pool.fetchval('SELECT id FROM agencies'))[:8]}@agency.invalid", "!no-password") is None
            # unlink: access ends immediately, client and its data remain
            sw3 = (await c.post(f"/owner/agency/switch/{a1['id']}", headers=H["boss"])).json()
            assert (await c.delete(f"/owner/agency/clients/{a1['id']}", headers=H["boss"])).status_code == 200
            assert (await c.get("/owner/agency/whoami", headers={"authorization": "Bearer " + sw3["token"]})).status_code == 401
            assert (await c.post(f"/owner/agency/switch/{a1['id']}", headers=H["boss"])).status_code == 404
            assert await pool.fetchval("SELECT count(*) FROM leads WHERE tenant_id=$1", a1["id"]) == 2
            assert (await c.get("/owner/agency", headers=H["boss"])).json()["agency"]["brand"]["brand_name"] == "Acme Digital"
            # a managed business cannot start its own agency; a client belongs to one agency only
            c2_owner = await _session(pool, await _user(pool, a2["id"], "own@client2.test", "owner"))
            assert (await c.post("/owner/agency", json={"name": "Client Two Agency"}, headers=c2_owner)).status_code == 409
        finally:
            _reset()
    asyncio.run(run())
