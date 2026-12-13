"""Integration tests use the same disposable PostgreSQL service as the lifecycle suite."""
import asyncio
import os
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace


import httpx
import pytest
from fastapi import HTTPException

from app import licensing as lic, main, owner_auth, tenants, api_keys, phone_relay
from app.social import store
from test_n1_subscription import run

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="test database required")
ADMIN = {"name":"licence test","role":"superadmin"}


async def new(slug="acme", site="https://www.acme.test"):
    return await tenants.create(slug, site, slug=slug, licence_pending=True)


async def act(action, version, slug="acme", **kw):
    return await lic.change(slug,lic.Change(action=action,version=version,reason="verified",**kw),ADMIN)


def test_trial_exact_expiry_unique_business_and_extension():
    async def go(pool):
        t = await new()
        with pytest.raises(HTTPException):
            await lic.require(t["id"])
        x = await act("trial",0)
        assert 604790 < (x["until"]-datetime.now(timezone.utc)).total_seconds() <= 604800
        assert x["enabled"] and x["cap"]==100
        await new("alias","https://acme.test/path")
        with pytest.raises(HTTPException,match="already"):
            await act("trial",0,"alias")
        with pytest.raises(HTTPException):
            await act("extend",0)
        x2 = await act("extend",1,days=14)
        assert x2["until"]-x["until"]==timedelta(hours=336)
        await pool.execute("UPDATE tenants SET licence_until=now()")
        with pytest.raises(HTTPException):
            await lic.require(t["id"],"voice")
        assert (await act("extend",2))["enabled"]
        assert len(await lic.history("acme",ADMIN))==3
        assert len((await lic.overview(ADMIN))["rows"])==2
    run(go)


def test_atomic_usage_limit_product_access_and_independent_locks():
    async def go(pool):
        t = await new()
        await act("trial",0)
        await act("settings",1,features=["concierge"],limit=1)
        results = await asyncio.gather(*(lic.require(t["id"],"concierge",consume=True) for _ in range(4)),return_exceptions=True)
        assert results.count(None)==1 and sum(isinstance(x,HTTPException) for x in results)==3
        with pytest.raises(HTTPException):
            await lic.require(t["id"],"voice")
        assert not (await act("suspend",2))["enabled"]
        assert not (await act("monthly",3))["enabled"]
        assert (await act("reinstate",4))["enabled"]
        assert (await act("cancel",5))["enabled"]
        assert not (await act("revoke",6))["enabled"]
        with pytest.raises(HTTPException):
            await act("reinstate",7)
        with pytest.raises(HTTPException):
            await lic.manager({"role":"operator"})
    run(go)


def test_expired_session_widget_key_social_and_recovery():
    async def go(pool):
        t=await new()
        await act("trial",0)
        uid=await pool.fetchval("INSERT INTO tenant_users(tenant_id,email,role,password_hash,active) VALUES($1,'a@acme.test','owner','',true) RETURNING id",t["id"])
        session=await owner_auth.issue_session_for_user(uid,"a@acme.test","owner","acme")
        headers={"Authorization":"Bearer "+session["access_token"]}
        key=await api_keys.create_key(t["id"],"test")
        await store.ensure_customer("acme","Acme")
        await pool.execute("""INSERT INTO social_posts(id,customer_slug,content,status,scheduled_at,revision,approved_revision,account_ids)
        VALUES('lt-test','acme','test','scheduled',now(),1,1,'[]'::jsonb)""")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),base_url="http://test") as client:
            widget="/api/v1/widget-config?key="+t["public_key"]
            assert (await client.get(widget)).status_code==200
            page=await client.get("/owner/seo/workshop",headers=headers)
            assert page.status_code==200 and "nonce=" in page.text
            result=await client.post("/owner/seo/rank",headers=headers,json={"metrics":[{"c":1,"m":100,"p":5},{"c":0,"m":90,"p":10}]})
            assert result.json()[0]["index"]==1
            assert (await client.get("/admin/licences")).status_code in (401,503)
            await pool.execute("UPDATE tenants SET licence_until=now()-interval '1 second'")
            assert (await client.get(widget)).status_code==402
            assert (await client.get("/owner/seo/access",headers=headers)).status_code==402
            assert (await client.get("/owner/crm",headers=headers)).status_code==402
            assert (await client.get("/owner/billing/status",headers=headers)).status_code==200
            with pytest.raises(HTTPException) as exc:
                await api_keys.authenticate("Bearer "+key["key"])
            assert exc.value.status_code==402
            assert not await store.claim_due_posts()
            assert (await act("monthly",1))["enabled"]
            assert (await client.get(widget)).status_code==200
            assert len(await store.claim_due_posts())==1
    run(go)


def test_stripe_only_verified_paid_cycle_extends(monkeypatch):
    async def go(pool):
        t=await new()
        await pool.execute("UPDATE tenants SET stripe_customer_id='cus_1',stripe_subscription_id='sub_1'")
        obj={"id":"sub_1","customer":"cus_1","status":"active","current_period_end":int(datetime.now().timestamp())+86400,
             "latest_invoice":{"id":"in_1","status":"open","amount_paid":100,"customer":"cus_1"}}
        monkeypatch.setattr(lic,"get_settings",lambda:SimpleNamespace(stripe_secret_key="test"))
        async def fake(*args,**kwargs):
            return httpx.Response(200,json=obj,request=httpx.Request("GET","https://example.test"))
        monkeypatch.setattr(httpx.AsyncClient,"get",fake)
        assert not await lic.reconcile(t["id"],"cus_1","sub_1")
        obj["latest_invoice"]["status"]="paid"
        assert not await lic.reconcile(t["id"],"cus_other","sub_1")
        assert await lic.reconcile(t["id"],"cus_1","sub_1")
        assert not await lic.reconcile(t["id"],"cus_1","sub_1")
        await act("suspend",1)
        obj["latest_invoice"]["id"]="in_2"
        await lic.reconcile(t["id"],"cus_1","sub_1")
        assert not await pool.fetchval("SELECT licence_access($1)",t["id"])
    run(go)


def test_fallback_and_no_trial_billing():
    assert "<Dial>+64210000000</Dial>" in phone_relay.twiml({"_licence_fallback":"+64210000000"})
    assert "<Reject" in phone_relay.twiml({"_licence_fallback":""})
    async def go(pool):
        t=await new()
        await act("trial",0)
        await pool.execute("UPDATE tenants SET licence_until=now()-interval '1 day'")
        await lic.reminders()
        assert not await pool.fetchval("SELECT licence_access($1)",t["id"])
        assert not await pool.fetchval("SELECT count(*) FROM platform_invoices")
    run(go)


def test_trial_upgrade_is_verified_and_keeps_the_same_workspace(monkeypatch):
    async def go(pool):
        t=await new()
        await act("trial",0)
        await pool.execute("INSERT INTO tenant_users(tenant_id,email,role,password_hash,active) VALUES($1,'a@acme.test','owner','',true)",t["id"])
        obj={"id":"sub_123","customer":"cus_123","status":"active","current_period_end":int(datetime.now().timestamp())+2592000,
             "latest_invoice":{"id":"in_123","status":"paid","amount_paid":19900,"customer":"cus_123","customer_email":"wrong@example.test"}}
        async def fake(*args,**kwargs):
            return httpx.Response(200,json=obj,request=httpx.Request("GET","https://example.test"))
        monkeypatch.setattr(lic,"get_settings",lambda:SimpleNamespace(stripe_secret_key="test"))
        monkeypatch.setattr(httpx.AsyncClient,"get",fake)
        with pytest.raises(HTTPException):
            await act("link",1,customer="cus_123",subscription="sub_123")
        obj["latest_invoice"]["customer_email"]="a@acme.test"
        result=await act("link",1,customer="cus_123",subscription="sub_123")
        assert result["mode"]=="stripe" and result["enabled"] and result["cap"] is None
        assert await pool.fetchval("SELECT count(*) FROM tenants")==1
        with pytest.raises(HTTPException):
            await act("link",1,customer="cus_123",subscription="sub_123")
    run(go)


def test_trial_budget_and_review_deadline():
    async def go(pool):
        t = await new()
        await act("trial", 0)
        await pool.execute("UPDATE tenants SET licence_used=99 WHERE id=$1", t["id"])
        await lic.require(t["id"], "concierge", consume=True)
        with pytest.raises(HTTPException):
            await lic.require(t["id"], "concierge", consume=True)
        assert (await act("extend", 1))["cap"] == 200
        await lic.require(t["id"], "concierge", consume=True)
        await pool.execute("UPDATE tenants SET licence_mode='review', licence_until=now() WHERE id=$1", t["id"])
        with pytest.raises(HTTPException):
            await lic.require(t["id"])
    run(go)


def test_authenticated_checkout_binding():
    from app import platform_billing as billing
    async def go(pool):
        t = await new()
        await act("trial", 0)
        await pool.execute("INSERT INTO tenant_users(tenant_id,email,role,password_hash,active) VALUES($1,'a@acme.test','owner','',true)",t["id"])
        user = dict(role="owner", email="a@acme.test", tenant_id=t["id"])
        url = (await billing.upgrade(user))["url"]
        event = dict(payment_status="paid", client_reference_id=url.split("=")[1], customer="cus_test", subscription="sub_test", id="cs_test")
        assert await billing.upgrade_target(event, "wrong@example.test") is None
        for _ in range(2):
            assert await billing.upgrade_target(event, user["email"]) == t["id"]
        assert await billing.upgrade_target(dict(event, id="cs_other"), user["email"]) is None
        with pytest.raises(HTTPException):
            await billing.upgrade(dict(user, role="staff"))
    run(go)


def test_paid_upgrade_replay_keeps_business_and_invoice(monkeypatch):
    from app import platform_billing as billing

    async def go(pool):
        tenant = await new()
        await act("trial", 0)
        tid = tenant["id"]
        user = dict(role="owner", email="buyer@acme.test", tenant_id=tid)
        await pool.execute("""INSERT INTO tenant_users(tenant_id,email,role,password_hash,active)
            VALUES($1,$2,'owner','',true)""", tid, user["email"])
        url = (await billing.upgrade(user))["url"]
        checkout = dict(id="cs_upgrade", client_reference_id=url.split("=")[1], currency="usd",
                        subscription="sub_upgrade", customer="cus_upgrade", amount_total=19900,
                        payment_status="paid", customer_email=user["email"])
        obj = dict(id=checkout["subscription"], customer=checkout["customer"], status="active",
                   current_period_end=int(datetime.now().timestamp()) + 2592000,
                   latest_invoice=dict(id="in_upgrade", status="paid", amount_paid=19900,
                                       customer=checkout["customer"], customer_email=user["email"]))

        async def fake(*args, **kwargs):
            return httpx.Response(200, json=obj, request=httpx.Request("GET", "https://example.test"))

        monkeypatch.setattr(lic, "get_settings", lambda: SimpleNamespace(stripe_secret_key="test"))
        monkeypatch.setattr(httpx.AsyncClient, "get", fake)
        for _ in range(2):
            invoice = await billing.handle_checkout(checkout)
            assert invoice["tenant_id"] == tid
        assert await pool.fetchval("SELECT count(*) FROM tenants") == 1
        assert await pool.fetchval("SELECT count(*) FROM platform_invoices") == 1
        assert await pool.fetchval("SELECT count(*) FROM licence_receipts") == 1
        assert await pool.fetchval("SELECT licence_mode FROM tenants WHERE id=$1", tid) == "stripe"
        assert await pool.fetchval("SELECT count(*) FROM outbox WHERE kind='customer_invoice'") == 1
    run(go)


def test_numbered_offer_activation_expiry_and_download():
    from app import trial_offers as trials
    async def go(pool):
        email = "first@shop.test"
        invite = await trials.issue(trials.Offer(email=email, product="seo"), direct=True)
        assert invite["number"] == 1227 and not await pool.fetchval("SELECT count(*) FROM tenants")
        assert await pool.fetchval("SELECT code_hash FROM trial_offers") != invite["code"]
        data = dict(source="search", landing="/ai-office-cost", email=email, website="shop.test", business="Demo Shop", code=invite["code"], password="long-password-demo")
        url = "/owner/trial/activate"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),base_url="https://test") as client:
            assert (await client.get("/owner/trial")).status_code == 200
            assert (await client.post(url, json=dict(data,email="other@shop.test"))).status_code == 400
            results = await asyncio.gather(*(client.post(url,json=data) for _ in range(2)))
            assert sorted(x.status_code for x in results) == [200,400]
            assert (await client.get("/owner/seo/workshop")).status_code == 200
            assert (await client.get("/owner/crm")).status_code == 402
            assert await pool.fetchval("SELECT count(*) FROM billing_events WHERE detail LIKE '%source=search landing=/ai-office-cost'") == 1
            download = await client.get("/owner/trial/download")
            assert download.status_code == 200 and "trial-1227" in download.text and invite["code"] not in download.text
            assert await pool.fetchval("SELECT licence_until BETWEEN now()+interval '167 hours 59 minutes' AND now()+interval '168 hours' FROM tenants")
            await pool.execute("UPDATE tenants SET licence_until=now()")
            assert (await client.get("/owner/trial/download")).status_code == 402
            assert (await client.get("/owner/seo/workshop")).status_code == 402
            await act("extend",0,"trial-1227")
            assert (await client.get("/owner/seo/workshop")).status_code == 200
            await new("trendi-support","https://support.test")
            await trials.issue(trials.Offer(email="next@other.test"))
            msg=await pool.fetchval("SELECT body FROM outbox WHERE to_addr='next@other.test'")
            code=msg.split("code is ")[1].split(".")[0]
            second=dict(data,email="next@other.test",code=code)
            assert (await client.post(url,json=second)).status_code == 409
            reply=await client.post(url,json=dict(second,website="other.test"))
            assert reply.json()["number"] == 1228
    run(go)
