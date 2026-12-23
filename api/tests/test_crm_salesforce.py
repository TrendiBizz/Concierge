"""Salesforce native connector against a FAKE Salesforce (no live account used)."""
from __future__ import annotations

import asyncio
import json
import os
import pathlib
import re
import time
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import asyncpg
import httpx
import pytest

from app import casetimeline, crm_salesforce, crm_sync, db, integrations, main as app_main, owner_auth
from app.config import get_settings

DSN = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")
SCHEMA = (pathlib.Path(__file__).resolve().parents[1] / "app" / "schema.sql").read_text()
DOM = "https://acme.my.salesforce.com"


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


class FakeSF:
    def __init__(self):
        self.objs: dict[str, dict[str, dict]] = {}
        self.calls: list[tuple[str, str]] = []
        self.token_forms: list[dict] = []
        self.auth_headers: set[str] = set()
        self.queries: list[str] = []
        self.n = 100

    def _id(self, pre="003"):
        self.n += 1
        return f"{pre}{self.n:015d}"

    def make_contact(self, **kw):
        cid = kw.pop("Id", None) or self._id()
        mod = kw.pop("mod_ms", int(time.time() * 1000))
        self.objs.setdefault("Contact", {})[cid] = {"Id": cid, **kw, "_mod": mod}
        return cid

    def posts(self, obj):
        return [u for m, u in self.calls if m == "POST" and urlsplit(u).path.endswith("/sobjects/" + obj)]

    async def __call__(self, method, url, **kw):
        self.calls.append((method, url))
        h = kw.get("headers") or {}
        if "Authorization" in h:
            self.auth_headers.add(h["Authorization"])
        if url.endswith("/services/oauth2/token"):
            self.token_forms.append(dict(kw.get("data") or {}))
            out = {"access_token": "tok-new", "instance_url": DOM}
            if kw["data"]["grant_type"] == "authorization_code":
                out["refresh_token"] = "r2"
            return httpx.Response(200, json=out)       # Salesforce sends no expires_in
        sp = urlsplit(url)
        path, q = sp.path, {k: v[0] for k, v in parse_qs(sp.query).items()}
        body = json.loads(kw["content"]) if kw.get("content") else {}
        if path.endswith("/query"):
            soql = q["q"]
            self.queries.append(soql)
            if "FROM Organization" in soql:
                return httpx.Response(200, json={"records": [{"Name": "Acme Plumbing"}]})
            m = re.match(r"SELECT Id FROM (\w+) WHERE (\w+) = '((?:[^'\\]|\\.)*)' LIMIT 1$", soql)
            if m:
                obj, f, val = m.groups()
                val = re.sub(r"\\(.)", r"\1", val)
                return httpx.Response(200, json={"records": [{"Id": r["Id"]} for r in self.objs.get(obj, {}).values() if r.get(f) == val][:1]})
            m = re.match(r"SELECT (.*) FROM Contact WHERE SystemModstamp >= (\S+) ORDER BY SystemModstamp ASC LIMIT 100$", soql)
            since = datetime.fromisoformat(m.group(2).replace("Z", "+00:00")).timestamp() * 1000
            rows = sorted([c for c in self.objs.get("Contact", {}).values() if c["_mod"] >= since], key=lambda c: c["_mod"])[:100]
            return httpx.Response(200, json={"records": [
                {**{k: v for k, v in c.items() if k != "_mod"},
                 **({"Account": {"Name": self.objs["Account"][c["AccountId"]]["Name"]}} if c.get("AccountId") else {}),
                 "SystemModstamp": datetime.fromtimestamp(c["_mod"] / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000+0000")} for c in rows]})
        m = re.search(r"/sobjects/(\w+)$", path)
        if m and method == "POST":
            oid = self._id()
            self.objs.setdefault(m.group(1), {})[oid] = {"Id": oid, **body, "_mod": int(time.time() * 1000)}
            return httpx.Response(201, json={"id": oid, "success": True, "errors": []})
        m = re.search(r"/sobjects/(\w+)/(\w+)$", path)
        if m and method == "PATCH":
            rec = self.objs[m.group(1)][m.group(2)]
            rec.update(body)
            rec["_mod"] = int(time.time() * 1000)
            return httpx.Response(204)
        return httpx.Response(404, json={})


async def _setup(pool, monkeypatch, slug="sf", expires=3000, host=DOM):
    t = await pool.fetchval("INSERT INTO tenants(slug,name,public_key) VALUES($1,$2,$3) RETURNING id", slug, slug, "pk_" + slug)
    s = get_settings()
    monkeypatch.setattr(s, "salesforce_client_id", "cid", raising=False)
    monkeypatch.setattr(s, "salesforce_client_secret", "csec", raising=False)
    await integrations._save(t, "salesforce", {"access_token": "tok", "refresh_token": "r", "api_domain": host, "expires_at": int(time.time()) + expires})
    fake = FakeSF()
    monkeypatch.setattr(integrations, "http", fake)
    return t, fake


ENQUIRY = {"lead_id": "L1", "channel": "form", "name": "Ann Lee", "company": "Lee Ltd", "phone": "+6421111111",
           "email": "ann@lee.nz", "message": "Need a quote", "case_key": ""}


def test_disabled_until_credentials(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "salesforce_client_id", "", raising=False)
    monkeypatch.setattr(s, "salesforce_client_secret", "", raising=False)
    assert integrations.available()["salesforce"]["enabled"] is False
    with pytest.raises(Exception) as e:
        integrations._require("salesforce")
    assert e.value.status_code == 409
    assert "salesforce" in crm_sync.ADAPTERS and integrations.CRM_SUPPORT["salesforce"]["level"] == "native"


def test_instance_host_must_be_salesforce():
    assert crm_salesforce.check_host("https://acme.my.salesforce.com/") == "https://acme.my.salesforce.com"
    assert crm_salesforce.check_host("https://acme.lightning.force.com") == "https://acme.lightning.force.com"
    for bad in ("", "http://acme.my.salesforce.com", "https://salesforce.com.evil.example", "https://evil.example/x.salesforce.com", "https://169.254.169.254"):
        with pytest.raises(RuntimeError):
            crm_salesforce.check_host(bad)


@needs_db
def test_callback_stores_instance_url_encrypted(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch, "cb")
        await pool.execute("DELETE FROM tenant_integrations")
        await integrations.complete_oauth(t, "salesforce", "code1")
        assert fake.token_forms[0]["client_id"] == "cid" and fake.token_forms[0]["client_secret"] == "csec"
        row = await integrations._row(t, "salesforce")
        assert row["external_account"] == "Acme Plumbing" and "tok-new" not in json.dumps(row["credentials"], default=str)
        c = integrations._creds(row)
        assert c["api_domain"] == DOM and c["refresh_token"] == "r2"
        assert fake.auth_headers == {"Bearer tok-new"}
    run(go)


@needs_db
def test_refresh_keeps_refresh_token(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch, "rf", expires=-10)
        await integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Ann Lee", "email": "ann@lee.nz", "phone": ""})
        assert fake.token_forms[0]["grant_type"] == "refresh_token" and fake.token_forms[0]["refresh_token"] == "r"
        assert integrations._creds(await integrations._row(t, "salesforce"))["refresh_token"] == "r"
        assert "Bearer tok-new" in fake.auth_headers and len(fake.objs["Contact"]) == 1
    run(go)


@needs_db
def test_bad_instance_url_blocks_calls(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch, host="https://evil.example")
        await integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Ann Lee", "email": "ann@lee.nz", "phone": ""})
        assert not fake.calls and "not a Salesforce host" in await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='salesforce'")
    run(go)


@needs_db
def test_push_every_event_kind_once_and_idempotent(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        for _ in range(2):
            await integrations.dispatch(t, "customer.enquiry", ENQUIRY)
            await integrations.dispatch(t, "customer.enquiry", {"lead_id": "L2", "channel": "chat", "name": "Ann Lee", "email": "ann@lee.nz", "message": "hi there"})
            await integrations.dispatch(t, "call.completed", {"call_sid": "CA1", "from": "+6421111111", "started_at": "2026-12-05T01:00:00+00:00", "ended_at": "2026-12-05T01:05:07+00:00", "transcript": "hello"})
            await integrations.dispatch(t, "appointment.booked", {"appointment_id": "A1", "starts_at": "2026-12-09T01:00:00+00:00", "ends_at": "2026-12-09T02:00:00+00:00", "name": "Ann Lee", "phone": "+6421111111", "email": "ann@lee.nz", "notes": "n"})
            await integrations.dispatch(t, "quote.accepted", {"quote_id": "Q1", "number": "Q-7", "total_cents": 12345, "contact": {"name": "Ann Lee", "email": "ann@lee.nz"}})
            await integrations.dispatch(t, "task.created", {"task_id": "7", "title": "Call Ann", "notes": "", "due_at": "2026-12-12T00:00:00+00:00", "case_id": ""})
        O = fake.objs
        assert len(O["Contact"]) == 1 and len(O["Account"]) == 1
        c = next(iter(O["Contact"].values()))
        assert c["Email"] == "ann@lee.nz" and c["FirstName"] == "Ann" and c["LastName"] == "Lee" and c["AccountId"] == next(iter(O["Account"]))
        assert [len(fake.posts(k)) for k in ("Lead", "Event", "Opportunity", "OpportunityContactRole", "Task")] == [1, 1, 1, 1, 3]
        lead = next(iter(O["Lead"].values()))
        assert lead["LastName"] == "Lee" and lead["Company"] == "Lee Ltd" and "Need a quote" in lead["Description"]
        tasks = list(O["Task"].values())
        call = next(x for x in tasks if x.get("TaskSubtype") == "Call")
        assert call["CallDurationInSeconds"] == 307 and call["WhoId"] == c["Id"] and call["CallType"] == "Inbound"
        assert next(x for x in tasks if x["Subject"] == "Chat with Concierge")["Status"] == "Completed"
        assert next(x for x in tasks if x["Subject"] == "Call Ann")["ActivityDate"] == "2026-12-12"
        opp = next(iter(O["Opportunity"].values()))
        assert opp["StageName"] == "Closed Won" and opp["Amount"] == 123.45
        role = next(iter(O["OpportunityContactRole"].values()))
        assert role["ContactId"] == c["Id"] and role["OpportunityId"] == opp["Id"]
        await integrations.dispatch(t, "appointment.rescheduled", {"appointment_id": "A1", "starts_at": "2026-12-10T03:00:00+00:00", "ends_at": "2026-12-10T04:00:00+00:00"})
        ev = next(iter(O["Event"].values()))
        assert ev["StartDateTime"] == "2026-12-10T03:00:00Z" and len(fake.posts("Event")) == 1
        await integrations.dispatch(t, "appointment.cancelled", {"appointment_id": "A1"})
        assert ev["Description"] == "Cancelled"
        assert await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='salesforce'") == ""
    run(go)


@needs_db
def test_soql_values_are_escaped_and_existing_contact_found(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        fake.make_contact(Email="o'brien@x.co", FirstName="A", LastName="OBrien")
        await integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Pat", "email": "o'brien@x.co", "phone": ""})
        assert len(fake.objs["Contact"]) == 1 and not fake.posts("Contact")
        assert any("\\'" in q for q in fake.queries)
        await integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Bo", "email": "", "phone": "+6429999999"})
        assert "Bo" in [c["LastName"] for c in fake.objs["Contact"].values()]
    run(go)


@needs_db
def test_empty_chat_greeting_creates_nothing(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        await integrations.dispatch(t, "customer.enquiry", {"lead_id": "L9", "channel": "chat", "message": "hi"})
        assert not fake.objs and not fake.calls
    run(go)


@needs_db
def test_mapping_override_applies_custom_field(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        app_main.app.dependency_overrides[owner_auth.current_user] = lambda: {"tenant_id": t, "role": "owner", "email": "o@acme.nz"}
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://t") as c:
                assert (await c.get("/owner/integrations/salesforce/mapping")).json()["mapping"]["first_name"] == "FirstName"
                ok = await c.put("/owner/integrations/salesforce/mapping", json={"mapping": {"phone": "Mobile__c"}})
                assert ok.status_code == 200 and ok.json()["mapping"]["phone"] == "Mobile__c"
                assert (await c.put("/owner/integrations/salesforce/mapping", json={"mapping": {"phone": "Phone FROM User--"}})).status_code == 400
        finally:
            app_main.app.dependency_overrides.clear()
        await integrations.dispatch(t, "customer.enquiry", ENQUIRY)
        c = next(iter(fake.objs["Contact"].values()))
        assert c["Mobile__c"] == "+6421111111" and "Phone" not in c
    run(go)


@needs_db
def test_pull_creates_no_echo_and_last_write_wins(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        fake.make_contact(Id="003HANA", FirstName="Hana", LastName="Kim", Account={"Name": "Kim Co"},
                          Email="hana@x.co", Phone="+6421222222", mod_ms=int(time.time() * 1000) - 5000)
        assert (await crm_sync.pull_tenant(t, "salesforce"))["created"] == 1
        case = await pool.fetchrow("SELECT * FROM customer_cases WHERE tenant_id=$1", t)
        assert case["display_name"] == "Hana Kim" and case["company"] == "Kim Co"
        n = len(fake.calls)
        r = await crm_sync.pull_tenant(t, "salesforce")
        assert r["created"] == 0 and r["updated"] == 0
        assert not [1 for m, u in fake.calls[n:] if m in ("PATCH", "POST")]
        ann = await casetimeline.reconcile(t, phone="+6421111111", email="ann@lee.nz", name="Ann Lee", company="Lee Ltd", default_cc="64", source="inbound")
        await integrations.dispatch(t, "customer.enquiry", {**ENQUIRY, "case_key": ann["case_key"]})
        # Newer than our copy, so only the loop guard can stop our own push coming back as a change.
        next(c for c in fake.objs["Contact"].values() if c.get("Email") == "ann@lee.nz")["_mod"] += 60_000
        r = await crm_sync.pull_tenant(t, "salesforce")
        assert r["created"] == 0 and r["updated"] == 0
        await pool.execute("UPDATE customer_cases SET display_name='Hana Ours', updated_at=now() WHERE case_key=$1", case["case_key"])
        fake.objs["Contact"]["003HANA"].update(LastName="Stale", _mod=int(time.time() * 1000) - 60_000)
        await pool.execute("UPDATE tenant_integrations SET settings='{}'::jsonb")
        await crm_sync.pull_tenant(t, "salesforce")
        assert await pool.fetchval("SELECT display_name FROM customer_cases WHERE case_key=$1", case["case_key"]) == "Hana Ours"
        fake.objs["Contact"]["003HANA"].update(LastName="Newer", _mod=int(time.time() * 1000) + 60_000)
        await pool.execute("UPDATE tenant_integrations SET settings='{}'::jsonb")
        assert (await crm_sync.pull_tenant(t, "salesforce"))["updated"] == 1
        assert await pool.fetchval("SELECT display_name FROM customer_cases WHERE case_key=$1", case["case_key"]) == "Hana Newer"
    run(go)


@needs_db
def test_pull_failure_recorded_never_raises(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)

        async def boom(method, url, **kw):
            return httpx.Response(500, json={})
        monkeypatch.setattr(integrations, "http", boom)
        assert (await crm_sync.pull_tenant(t, "salesforce")).get("error") == "RuntimeError"
        assert "HTTP 500" in await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='salesforce'")
    run(go)


@needs_db
def test_concurrent_events_for_one_person_create_one_contact(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        await asyncio.gather(
            integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Ann Lee", "email": "ann@lee.nz", "phone": "+6421111111"}),
            integrations.dispatch(t, "customer.enquiry", ENQUIRY))
        assert len(fake.objs["Contact"]) == 1
    run(go)


@needs_db
def test_loop_guard_skips_unchanged_record_even_when_crm_time_is_newer(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        rec = {"external_id": "55", "email": "z@x.co", "phone": "", "company": "", "first_name": "Zed", "last_name": "One",
               "modified_ms": int(time.time() * 1000) - 1000}
        assert await crm_sync.apply_remote_contact(t, "salesforce", rec) == "created"
        later = {**rec, "modified_ms": int(time.time() * 1000) + 60_000}
        assert await crm_sync.apply_remote_contact(t, "salesforce", later) == "skipped"
        assert await crm_sync.apply_remote_contact(t, "salesforce", {**later, "last_name": "Two"}) == "updated"
    run(go)
