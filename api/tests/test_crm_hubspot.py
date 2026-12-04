"""HubSpot native connector + shared CRM detector, against a FAKE HubSpot (no live portal used)."""
from __future__ import annotations

import asyncio
import json
import os
import pathlib
import re
import time

import asyncpg
import httpx
import pytest

from app import casetimeline, crm_detect, crm_hubspot, crm_sync, db, integrations, main as app_main, owner_auth
from app.config import get_settings

DSN = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")
SCHEMA = (pathlib.Path(__file__).resolve().parents[1] / "app" / "schema.sql").read_text()


def run(fn):
    async def wrapper():
        pool = await asyncpg.create_pool(DSN, min_size=1, max_size=4)
        async with pool.acquire() as conn:
            await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            await conn.execute(SCHEMA.replace("__DIM__", "1536"))
        db._pool = pool
        try:
            await fn(pool)
        finally:
            await pool.close()
            db._pool = None
    asyncio.run(wrapper())


class FakeHubSpot:
    """Just enough of HubSpot CRM v3: contacts (search/create/patch) and engagement objects."""

    def __init__(self):
        self.contacts: dict[str, dict] = {}
        self.objects: dict[str, dict[str, dict]] = {}
        self.calls: list[tuple[str, str]] = []
        self.n = 100
        self.tokens = 0

    def _id(self):
        self.n += 1
        return str(self.n)

    async def __call__(self, method, url, **kw):
        self.calls.append((method, url))
        body = json.loads(kw["content"]) if kw.get("content") else {}
        if url.endswith("/oauth/v1/token"):
            self.tokens += 1
            return httpx.Response(200, json={"access_token": "tok-new", "refresh_token": "r2", "expires_in": 1800})
        if "/oauth/v1/access-tokens/" in url:
            return httpx.Response(200, json={"hub_id": 42, "hub_domain": "acme.hubspot.test"})
        path = url.replace("https://api.hubapi.com", "")
        if path == "/crm/v3/objects/contacts/search":
            f = body["filterGroups"][0]["filters"][0]
            if f["propertyName"] == "hs_lastmodifieddate":
                since = int(f["value"])
                rows = [c for c in self.contacts.values() if c["_mod"] >= since]
                rows.sort(key=lambda c: c["_mod"])
                return httpx.Response(200, json={"results": [
                    {"id": c["id"], "properties": {**c["properties"], "hs_lastmodifieddate": str(c["_mod"])}} for c in rows[:100]]})
            hits = [c for c in self.contacts.values() if c["properties"].get(f["propertyName"]) == f["value"]]
            return httpx.Response(200, json={"results": [{"id": c["id"], "properties": c["properties"]} for c in hits[:1]]})
        if path == "/crm/v3/objects/contacts" and method == "POST":
            email = body["properties"].get("email")
            for c in self.contacts.values():
                if email and c["properties"].get("email") == email:
                    return httpx.Response(409, json={"message": f"Contact already exists. Existing ID: {c['id']}"})
            cid = self._id()
            self.contacts[cid] = {"id": cid, "properties": dict(body["properties"]), "_mod": int(time.time() * 1000)}
            return httpx.Response(201, json={"id": cid})
        m = re.match(r"/crm/v3/objects/contacts/(\d+)$", path)
        if m and method == "PATCH":
            self.contacts[m.group(1)]["properties"].update(body["properties"])
            self.contacts[m.group(1)]["_mod"] = int(time.time() * 1000)
            return httpx.Response(200, json={"id": m.group(1)})
        m = re.match(r"/crm/v3/objects/(\w+)$", path)
        if m and method == "POST":
            oid = self._id()
            self.objects.setdefault(m.group(1), {})[oid] = {"properties": body["properties"], "associations": body.get("associations")}
            return httpx.Response(201, json={"id": oid})
        m = re.match(r"/crm/v3/objects/(\w+)/(\d+)$", path)
        if m and method == "PATCH":
            self.objects[m.group(1)][m.group(2)]["properties"].update(body["properties"])
            return httpx.Response(200, json={"id": m.group(2)})
        return httpx.Response(404, json={})

    def posts(self, obj):
        return [u for mth, u in self.calls if mth == "POST" and u.endswith("/crm/v3/objects/" + obj)]


async def _setup(pool, monkeypatch, slug="hs"):
    t = await pool.fetchval("INSERT INTO tenants(slug,name,public_key) VALUES($1,$2,$3) RETURNING id", slug, slug, "pk_" + slug)
    s = get_settings()
    monkeypatch.setattr(s, "hubspot_client_id", "cid", raising=False)
    monkeypatch.setattr(s, "hubspot_client_secret", "csec", raising=False)
    await integrations._save(t, "hubspot", {"access_token": "tok", "refresh_token": "r", "expires_at": int(time.time()) + 3000})
    fake = FakeHubSpot()
    monkeypatch.setattr(integrations, "http", fake)
    return t, fake


ENQUIRY = {"lead_id": "L1", "channel": "form", "name": "Ann Lee", "company": "Lee Ltd", "phone": "+6421111111",
           "email": "ann@lee.nz", "message": "Need a quote", "case_key": ""}


def test_disabled_until_credentials_and_connect_is_409(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "hubspot_client_id", "", raising=False)
    monkeypatch.setattr(s, "hubspot_client_secret", "", raising=False)
    info = integrations.available()["hubspot"]
    assert info["enabled"] is False and info["method"] == "oauth" and info["unavailable_reason"]
    with pytest.raises(Exception) as e:
        integrations._require("hubspot")
    assert e.value.status_code == 409
    assert "hubspot" in crm_sync.ADAPTERS and integrations.CRM_SUPPORT["hubspot"]["level"] == "native"


def test_authorize_url_uses_hubspot_endpoint_and_signed_state(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "test-oauth-signing-secret")
    get_settings.cache_clear()
    s = get_settings()
    monkeypatch.setattr(s, "hubspot_client_id", "cid", raising=False)
    monkeypatch.setattr(s, "hubspot_client_secret", "csec", raising=False)
    url = integrations.authorize_url("t-1", "hubspot")
    assert url.startswith("https://app.hubspot.com/oauth/authorize?") and "client_id=cid" in url and "csec" not in url
    assert "crm.objects.contacts.write" in url


@needs_db
def test_connect_callback_stores_encrypted_tokens_and_hides_them(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch, "cb")
        await pool.execute("DELETE FROM tenant_integrations")
        monkeypatch.setattr(integrations, "http", fake)
        await integrations.complete_oauth(t, "hubspot", "code123")
        row = await integrations._row(t, "hubspot")
        assert row["external_account"] == "acme.hubspot.test"
        assert "tok-new" not in json.dumps(row["credentials"], default=str)     # encrypted at rest
        assert integrations._creds(row)["access_token"] == "tok-new"
        app_main.app.dependency_overrides[owner_auth.current_user] = lambda: {"tenant_id": t, "role": "owner", "email": "o@acme.nz"}
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://t") as c:
                body = (await c.get("/owner/integrations")).text
                assert "tok-new" not in body and "csec" not in body and "refresh" not in body
        finally:
            app_main.app.dependency_overrides.clear()
    run(go)


@needs_db
def test_push_every_event_kind_once_and_idempotent(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        for _ in range(2):                                    # replay must not duplicate anything
            await integrations.dispatch(t, "customer.enquiry", ENQUIRY)
            await integrations.dispatch(t, "call.completed", {"call_sid": "CA1", "from": "+6421111111", "started_at": "2026-12-05T01:00:00+00:00", "transcript": "hello"})
            await integrations.dispatch(t, "appointment.booked", {"appointment_id": "A1", "starts_at": "2026-12-09T01:00:00+00:00", "ends_at": "2026-12-09T02:00:00+00:00", "name": "Ann Lee", "phone": "+6421111111", "email": "ann@lee.nz", "notes": "n"})
            await integrations.dispatch(t, "quote.accepted", {"quote_id": "Q1", "number": "Q-7", "total_cents": 12345, "contact": {"name": "Ann Lee", "email": "ann@lee.nz"}})
            await integrations.dispatch(t, "task.created", {"task_id": "7", "title": "Call Ann", "notes": "", "due_at": None, "case_id": ""})
        assert len(fake.contacts) == 1                         # one person, found again by email/phone
        c = next(iter(fake.contacts.values()))["properties"]
        assert c["email"] == "ann@lee.nz" and c["firstname"] == "Ann" and c["lastname"] == "Lee" and c["lifecyclestage"] == "lead"
        assert (len(fake.posts("notes")), len(fake.posts("calls")), len(fake.posts("meetings")), len(fake.posts("deals")), len(fake.posts("tasks"))) == (1, 1, 1, 1, 1)
        deal = next(iter(fake.objects["deals"].values()))
        assert deal["properties"]["amount"] == "123.45" and deal["properties"]["dealstage"] == "closedwon"
        assert deal["associations"][0]["types"][0]["associationTypeId"] == 3
        # reschedule + cancel patch the same meeting, never create a second
        await integrations.dispatch(t, "appointment.rescheduled", {"appointment_id": "A1", "starts_at": "2026-12-10T01:00:00+00:00", "ends_at": "2026-12-10T02:00:00+00:00"})
        await integrations.dispatch(t, "appointment.cancelled", {"appointment_id": "A1"})
        meeting = next(iter(fake.objects["meetings"].values()))["properties"]
        assert meeting["hs_meeting_outcome"] == "CANCELED" and len(fake.posts("meetings")) == 1
        assert await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='hubspot'") == ""
    run(go)


@needs_db
def test_empty_chat_greeting_creates_nothing_and_conflict_409_reuses_contact(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        await integrations.dispatch(t, "customer.enquiry", {"lead_id": "L9", "channel": "chat", "message": "hi"})
        assert not fake.contacts
        fake.contacts["900"] = {"id": "900", "properties": {"email": "ann@lee.nz"}, "_mod": 1}
        orig = fake.__call__

        async def blind(method, url, **kw):          # search finds nothing, so create hits 409
            if url.endswith("/contacts/search"):
                return httpx.Response(200, json={"results": []})
            return await orig(method, url, **kw)
        monkeypatch.setattr(integrations, "http", blind)
        await integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Ann", "email": "ann@lee.nz"})
        assert await pool.fetchval("SELECT external_id FROM integration_links WHERE kind='contact'") == "900"
    run(go)


@needs_db
def test_field_mapping_default_override_and_validation(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        app_main.app.dependency_overrides[owner_auth.current_user] = lambda: {"tenant_id": t, "role": "owner", "email": "o@acme.nz"}
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://t") as c:
                r = await c.get("/owner/integrations/hubspot/mapping")
                assert r.json()["mapping"]["company"] == "company"
                assert (await c.put("/owner/integrations/hubspot/mapping", json={"mapping": {"company": "Bad Name!"}})).status_code == 400
                assert (await c.put("/owner/integrations/hubspot/mapping", json={"mapping": {"nope": "x"}})).status_code == 400
                ok = await c.put("/owner/integrations/hubspot/mapping", json={"mapping": {"company": "company_name_custom"}})
                assert ok.status_code == 200 and ok.json()["mapping"]["company"] == "company_name_custom" and ok.json()["mapping"]["email"] == "email"
                assert (await c.get("/owner/integrations/zzz/mapping")).status_code == 404
        finally:
            app_main.app.dependency_overrides.clear()
        await integrations.dispatch(t, "customer.enquiry", ENQUIRY)
        props = next(iter(fake.contacts.values()))["properties"]
        assert props["company_name_custom"] == "Lee Ltd" and "company" not in props
    run(go)


@needs_db
def test_pull_creates_customers_and_own_push_does_not_echo(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        # 1. a person made in HubSpot arrives as a customer, linked to the HubSpot id
        fake.contacts["501"] = {"id": "501", "_mod": int(time.time() * 1000) - 5000,
                                "properties": {"email": "hana@x.co", "phone": "+6421222222", "firstname": "Hana", "lastname": "Kim", "company": "Kim Co"}}
        r = await crm_sync.pull_tenant(t, "hubspot")
        assert r["created"] == 1
        case = await pool.fetchrow("SELECT * FROM customer_cases WHERE tenant_id=$1", t)
        assert case["display_name"] == "Hana Kim" and case["primary_email"] == "hana@x.co"
        assert await pool.fetchval("SELECT external_id FROM integration_links WHERE kind='contact'") == "501"
        # 2. pulling again: unchanged, skipped, nothing written back to HubSpot
        before = len(fake.calls)
        r = await crm_sync.pull_tenant(t, "hubspot")
        assert r["created"] == 0 and r["updated"] == 0
        assert not [1 for m, u in fake.calls[before:] if m in ("PATCH",) or (m == "POST" and "/contacts" in u and "search" not in u)]
        # 3. our own push (contact created by an enquiry) is not re-imported as a change
        ann = await casetimeline.reconcile(t, phone="+6421111111", email="ann@lee.nz", name="Ann Lee", company="Lee Ltd", default_cc="64", source="inbound")
        await integrations.dispatch(t, "customer.enquiry", {**ENQUIRY, "case_key": ann["case_key"]})
        patches = len([1 for m, u in fake.calls if m == "PATCH"])
        r = await crm_sync.pull_tenant(t, "hubspot")
        assert r["updated"] == 0 and r["created"] == 0
        assert len([1 for m, u in fake.calls if m == "PATCH"]) == patches
        assert await pool.fetchval("SELECT count(*) FROM customer_cases WHERE tenant_id=$1", t) == 2
    run(go)


@needs_db
def test_pull_last_write_wins(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        now = int(time.time() * 1000)
        fake.contacts["7"] = {"id": "7", "_mod": now - 10_000, "properties": {"email": "bo@x.co", "firstname": "Bo", "lastname": "Old"}}
        await crm_sync.pull_tenant(t, "hubspot")
        await pool.execute("UPDATE customer_cases SET display_name='Bo Ours', updated_at=now() WHERE tenant_id=$1", t)
        # CRM edit older than our edit loses
        fake.contacts["7"]["properties"]["lastname"] = "Stale"
        fake.contacts["7"]["_mod"] = now - 5_000
        await pool.execute("UPDATE tenant_integrations SET settings='{}'::jsonb")
        assert (await crm_sync.pull_tenant(t, "hubspot"))["skipped"] == 1
        assert await pool.fetchval("SELECT display_name FROM customer_cases WHERE tenant_id=$1", t) == "Bo Ours"
        # CRM edit newer than our edit wins
        fake.contacts["7"]["properties"]["lastname"] = "Newer"
        fake.contacts["7"]["_mod"] = int(time.time() * 1000) + 60_000
        await pool.execute("UPDATE tenant_integrations SET settings='{}'::jsonb")
        assert (await crm_sync.pull_tenant(t, "hubspot"))["updated"] == 1
        assert await pool.fetchval("SELECT display_name FROM customer_cases WHERE tenant_id=$1", t) == "Bo Newer"
    run(go)


@needs_db
def test_pull_failure_records_error_and_never_raises(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)

        async def boom(method, url, **kw):
            return httpx.Response(500, json={})
        monkeypatch.setattr(integrations, "http", boom)
        r = await crm_sync.pull_tenant(t, "hubspot")
        assert r.get("error") == "RuntimeError"
        assert "HTTP 500" in await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='hubspot'")
    run(go)


@needs_db
def test_detect_ranks_site_dns_and_hints_and_confirm_stores_hint_only(monkeypatch):
    async def go(pool):
        t, _ = await _setup(pool, monkeypatch, "det")
        await pool.execute("DELETE FROM tenant_integrations")
        await pool.execute("UPDATE tenants SET site_url='https://www.acme-plumbing.nz' WHERE id=$1", t)
        await pool.execute("INSERT INTO integration_links(tenant_id,provider,kind,local_key,external_id) VALUES($1,'pipedrive','contact','k','1')", t)
        asked = []

        async def site(url):
            asked.append(url)
            return '<script src="//js.hs-scripts.com/123.js"></script><form class="hbspt.forms">'

        async def dns(name, rtype):
            return ["hs1-123.hubspotemail.net."] if name.startswith("hs1._domainkey.") else []
        monkeypatch.setattr(crm_detect, "fetch_site", site)
        monkeypatch.setattr(crm_detect, "dns_records", dns)
        app_main.app.dependency_overrides[owner_auth.current_user] = lambda: {"tenant_id": t, "role": "owner", "email": "boss@acme-plumbing.nz"}
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://t") as c:
                d = (await c.get("/owner/integrations/crm-detect")).json()
                assert d["suggestion"] == "hubspot" and d["candidates"][0]["level"] == "native"
                assert [x["crm"] for x in d["candidates"]] == ["hubspot", "pipedrive"]
                assert d["checked"]["domains"] == ["acme-plumbing.nz"] and asked == ["https://www.acme-plumbing.nz"]
                assert (await c.post("/owner/integrations/crm-detect/confirm", json={"crm": "nonsense"})).status_code == 400
                ok = (await c.post("/owner/integrations/crm-detect/confirm", json={"crm": "hubspot"})).json()
                assert ok["connect"] == "/owner/integrations/hubspot/connect" and ok["enabled"] is True
        finally:
            app_main.app.dependency_overrides.clear()
        # the hint row sends nothing: dispatch only talks to connected providers
        assert await pool.fetchval("SELECT status FROM tenant_integrations WHERE provider='crm_hint'") == "hint"
    run(go)


def test_detect_skips_free_mail_domains_and_junk_hosts():
    assert crm_detect.domains_for("a@gmail.com", "") == []
    assert crm_detect.domains_for("a@firm.co.nz", "https://www.firm.co.nz/x") == ["firm.co.nz"]
    assert crm_detect.domains_for("", "http://127.0.0.1") == []
    assert crm_detect.domains_for("x@bad host.com", "") == []
