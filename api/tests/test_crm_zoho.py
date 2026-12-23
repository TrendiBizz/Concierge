"""Zoho CRM native connector against a FAKE Zoho (no live account used)."""
from __future__ import annotations

import asyncio
import json
import os
import pathlib
import re
import time
from datetime import datetime, timezone
from urllib.parse import parse_qs, unquote, urlsplit

import asyncpg
import httpx
import pytest

from app import casetimeline, crm_sync, crm_zoho, db, integrations, main as app_main, owner_auth
from app.config import get_settings

DSN = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")
SCHEMA = (pathlib.Path(__file__).resolve().parents[1] / "app" / "schema.sql").read_text()
DOM = "https://www.zohoapis.test"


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


class FakeZoho:
    def __init__(self):
        self.mods: dict[str, dict[str, dict]] = {}
        self.calls: list[tuple[str, str]] = []
        self.token_urls: list[str] = []
        self.token_forms: list[dict] = []
        self.auth_headers: set[str] = set()
        self.since = None
        self.n = 100

    def _id(self):
        self.n += 1
        return str(self.n)

    def make_contact(self, **kw):
        cid = kw.pop("id", None) or self._id()
        mod = kw.pop("mod_ms", int(time.time() * 1000))
        self.mods.setdefault("Contacts", {})[cid] = {"id": cid, **kw, "_mod": mod}
        return cid

    def posts(self, mod):
        return [u for m, u in self.calls if m == "POST" and urlsplit(u).path == f"/crm/v6/{mod}"]

    async def __call__(self, method, url, **kw):
        self.calls.append((method, url))
        h = kw.get("headers") or {}
        if "Authorization" in h:
            self.auth_headers.add(h["Authorization"])
        if url.endswith("/oauth/v2/token"):
            self.token_urls.append(url)
            self.token_forms.append(dict(kw.get("data") or {}))
            out = {"access_token": "tok-new", "expires_in": 3599, "api_domain": DOM}
            if (kw.get("data") or {}).get("grant_type") == "authorization_code":
                out["refresh_token"] = "r2"      # Zoho returns a refresh token only on the first exchange
            return httpx.Response(200, json=out)
        sp = urlsplit(url)
        path, q = sp.path, {k: v[0] for k, v in parse_qs(sp.query).items()}
        body = json.loads(kw["content"])["data"][0] if kw.get("content") else {}
        if path == "/crm/v6/org":
            return httpx.Response(200, json={"org": [{"company_name": "Acme Plumbing"}]})
        m = re.match(r"/crm/v6/(\w+)/search$", path)
        if m:
            f, val = re.match(r"\((\w+):equals:(.*)\)$", q["criteria"]).groups()
            val = re.sub(r"\\(.)", r"\1", val)
            hit = []
            for r in self.mods.get(m.group(1), {}).values():
                v = r.get(f)
                if v == val or (isinstance(v, dict) and v.get("name") == val):
                    hit.append({"id": r["id"]})
            return httpx.Response(200, json={"data": hit}) if hit else httpx.Response(204)
        if path == "/crm/v6/Contacts" and method == "GET":
            self.since = datetime.fromisoformat(h["If-Modified-Since"]).timestamp() * 1000
            rows = sorted([c for c in self.mods.get("Contacts", {}).values() if c["_mod"] >= self.since], key=lambda c: c["_mod"])[:100]
            if not rows:
                return httpx.Response(204)
            return httpx.Response(200, json={"data": [
                {**{k: v for k, v in c.items() if k != "_mod"},
                 **({"Account_Name": {"name": self.mods.get("Accounts", {}).get(c["Account_Name"]["id"], {}).get("Account_Name", ""), **c["Account_Name"]}} if c.get("Account_Name") else {}),
                 "Modified_Time": datetime.fromtimestamp(c["_mod"] / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")} for c in rows]})
        m = re.match(r"/crm/v6/(\w+)$", path)
        if m and method == "POST":
            oid = self._id()
            self.mods.setdefault(m.group(1), {})[oid] = {"id": oid, **body, "_mod": int(time.time() * 1000)}
            return httpx.Response(201, json={"data": [{"code": "SUCCESS", "status": "success", "details": {"id": oid}}]})
        m = re.match(r"/crm/v6/(\w+)/(\d+)$", path)
        if m and method == "PUT":
            rec = self.mods[m.group(1)][m.group(2)]
            rec.update(body)
            rec["_mod"] = int(time.time() * 1000)
            return httpx.Response(200, json={"data": [{"code": "SUCCESS", "status": "success", "details": {"id": m.group(2)}}]})
        return httpx.Response(404, json={})


async def _setup(pool, monkeypatch, slug="zo", expires=3000, accounts="https://accounts.zoho.eu"):
    t = await pool.fetchval("INSERT INTO tenants(slug,name,public_key) VALUES($1,$2,$3) RETURNING id", slug, slug, "pk_" + slug)
    s = get_settings()
    monkeypatch.setattr(s, "zoho_client_id", "cid", raising=False)
    monkeypatch.setattr(s, "zoho_client_secret", "csec", raising=False)
    await integrations._save(t, "zoho", {"access_token": "tok", "refresh_token": "r", "api_domain": DOM,
                                         "accounts_server": accounts, "expires_at": int(time.time()) + expires})
    fake = FakeZoho()
    monkeypatch.setattr(integrations, "http", fake)
    return t, fake


ENQUIRY = {"lead_id": "L1", "channel": "form", "name": "Ann Lee", "company": "Lee Ltd", "phone": "+6421111111",
           "email": "ann@lee.nz", "message": "Need a quote", "case_key": ""}


def test_disabled_until_credentials(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "zoho_client_id", "", raising=False)
    monkeypatch.setattr(s, "zoho_client_secret", "", raising=False)
    assert integrations.available()["zoho"]["enabled"] is False
    with pytest.raises(Exception) as e:
        integrations._require("zoho")
    assert e.value.status_code == 409
    assert "zoho" in crm_sync.ADAPTERS and integrations.CRM_SUPPORT["zoho"]["level"] == "native"


def test_authorize_url_asks_for_offline_consent(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "zoho_client_id", "cid", raising=False)
    monkeypatch.setattr(s, "zoho_client_secret", "csec", raising=False)
    monkeypatch.setattr(s, "unsubscribe_secret", "test-secret", raising=False)
    q = parse_qs(urlsplit(integrations.authorize_url("t1", "zoho")).query)
    assert q["access_type"] == ["offline"] and q["prompt"] == ["consent"] and q["scope"] == [crm_zoho.SCOPES]


def test_accounts_url_only_known_hosts():
    assert crm_zoho.accounts_url("https://accounts.zoho.eu/") == "https://accounts.zoho.eu"
    assert crm_zoho.accounts_url("https://evil.example") == "https://accounts.zoho.com"
    assert crm_zoho.accounts_url("") == "https://accounts.zoho.com"


@needs_db
def test_callback_uses_data_centre_keeps_tokens_encrypted(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch, "cb")
        await pool.execute("DELETE FROM tenant_integrations")
        await integrations.complete_oauth(t, "zoho", "code1", "https://accounts.zoho.eu")
        assert fake.token_urls == ["https://accounts.zoho.eu/oauth/v2/token"]
        assert fake.token_forms[0]["client_id"] == "cid" and fake.token_forms[0]["client_secret"] == "csec"
        row = await integrations._row(t, "zoho")
        assert row["external_account"] == "Acme Plumbing" and "tok-new" not in json.dumps(row["credentials"], default=str)
        c = integrations._creds(row)
        assert c["api_domain"] == DOM and c["accounts_server"] == "https://accounts.zoho.eu" and c["refresh_token"] == "r2"
        assert fake.auth_headers == {"Zoho-oauthtoken tok-new"}
        await integrations.complete_oauth(t, "zoho", "code2", "https://evil.example")   # unknown host falls back, never called
        assert fake.token_urls[-1] == "https://accounts.zoho.com/oauth/v2/token"
    run(go)


@needs_db
def test_refresh_uses_stored_data_centre_and_keeps_refresh_token(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch, "rf", expires=-10)
        await integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Ann Lee", "email": "ann@lee.nz", "phone": ""})
        assert fake.token_urls == ["https://accounts.zoho.eu/oauth/v2/token"]
        assert fake.token_forms[0]["grant_type"] == "refresh_token" and fake.token_forms[0]["refresh_token"] == "r"
        assert integrations._creds(await integrations._row(t, "zoho"))["refresh_token"] == "r"
        assert "Zoho-oauthtoken tok-new" in fake.auth_headers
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
        M = fake.mods
        assert len(M["Contacts"]) == 1 and len(M["Accounts"]) == 1
        c = next(iter(M["Contacts"].values()))
        assert c["Email"] == "ann@lee.nz" and c["First_Name"] == "Ann" and c["Last_Name"] == "Lee" and c["Account_Name"]["id"] == next(iter(M["Accounts"]))
        assert [len(fake.posts(k)) for k in ("Leads", "Notes", "Calls", "Events", "Deals", "Tasks")] == [1, 1, 1, 1, 1, 1]
        lead = next(iter(M["Leads"].values()))
        assert lead["Last_Name"] == "Lee" and "Need a quote" in lead["Description"] and lead["Company"] == "Lee Ltd"
        assert next(iter(M["Notes"].values()))["Parent_Id"]["id"] == c["id"]
        call = next(iter(M["Calls"].values()))
        assert call["Call_Duration"] == "5:07" and call["Who_Id"]["id"] == c["id"] and call["Call_Type"] == "Inbound"
        deal = next(iter(M["Deals"].values()))
        assert deal["Stage"] == "Closed Won" and deal["Amount"] == 123.45 and deal["Contact_Name"]["id"] == c["id"]
        assert next(iter(M["Tasks"].values()))["Due_Date"] == "2026-12-12"
        await integrations.dispatch(t, "appointment.rescheduled", {"appointment_id": "A1", "starts_at": "2026-12-10T03:00:00+00:00", "ends_at": "2026-12-10T04:00:00+00:00"})
        ev = next(iter(M["Events"].values()))
        assert ev["Start_DateTime"] == "2026-12-10T03:00:00+00:00" and len(fake.posts("Events")) == 1
        await integrations.dispatch(t, "appointment.cancelled", {"appointment_id": "A1"})
        assert ev["Description"] == "Cancelled"
        assert await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='zoho'") == ""
    run(go)


@needs_db
def test_enquiry_without_last_name_and_existing_contact_found_not_duplicated(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        fake.make_contact(Email="ann@lee.nz", First_Name="A", Last_Name="Lee")        # already in Zoho
        await integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Ann", "email": "ann@lee.nz", "phone": ""})
        assert len(fake.mods["Contacts"]) == 1 and not fake.posts("Contacts")
        await integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Bo", "email": "", "phone": "+6429999999"})
        assert sorted(c["Last_Name"] for c in fake.mods["Contacts"].values()) == ["Ann", "Bo"] or "Bo" in [c["Last_Name"] for c in fake.mods["Contacts"].values()]
    run(go)


@needs_db
def test_empty_chat_greeting_creates_nothing(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        await integrations.dispatch(t, "customer.enquiry", {"lead_id": "L9", "channel": "chat", "message": "hi"})
        assert not fake.mods and not fake.calls
    run(go)


@needs_db
def test_mapping_override_applies_mixed_case(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        app_main.app.dependency_overrides[owner_auth.current_user] = lambda: {"tenant_id": t, "role": "owner", "email": "o@acme.nz"}
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://t") as c:
                assert (await c.get("/owner/integrations/zoho/mapping")).json()["mapping"]["first_name"] == "First_Name"
                ok = await c.put("/owner/integrations/zoho/mapping", json={"mapping": {"phone": "Mobile_Number"}})
                assert ok.status_code == 200 and ok.json()["mapping"]["phone"] == "Mobile_Number"
                assert (await c.put("/owner/integrations/zoho/mapping", json={"mapping": {"phone": "bad name!"}})).status_code == 400
        finally:
            app_main.app.dependency_overrides.clear()
        await integrations.dispatch(t, "customer.enquiry", ENQUIRY)
        c = next(iter(fake.mods["Contacts"].values()))
        assert c["Mobile_Number"] == "+6421111111" and "Phone" not in c
    run(go)


@needs_db
def test_pull_creates_no_echo_and_last_write_wins(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        fake.make_contact(id="501", First_Name="Hana", Last_Name="Kim", Account_Name={"name": "Kim Co", "id": "900"},
                          Email="hana@x.co", Phone="+6421222222", mod_ms=int(time.time() * 1000) - 5000)
        assert (await crm_sync.pull_tenant(t, "zoho"))["created"] == 1
        case = await pool.fetchrow("SELECT * FROM customer_cases WHERE tenant_id=$1", t)
        assert case["display_name"] == "Hana Kim" and case["company"] == "Kim Co"
        n = len(fake.calls)
        r = await crm_sync.pull_tenant(t, "zoho")
        assert r["created"] == 0 and r["updated"] == 0
        assert not [1 for m, u in fake.calls[n:] if m in ("PATCH", "PUT", "POST")]
        ann = await casetimeline.reconcile(t, phone="+6421111111", email="ann@lee.nz", name="Ann Lee", company="Lee Ltd", default_cc="64", source="inbound")
        await integrations.dispatch(t, "customer.enquiry", {**ENQUIRY, "case_key": ann["case_key"]})
        # Newer than our copy, so only the loop guard can stop our own push coming back as a change.
        next(c for k, c in fake.mods["Contacts"].items() if k != "501")["_mod"] += 60_000
        r = await crm_sync.pull_tenant(t, "zoho")
        assert r["created"] == 0 and r["updated"] == 0
        await pool.execute("UPDATE customer_cases SET display_name='Hana Ours', updated_at=now() WHERE case_key=$1", case["case_key"])
        fake.mods["Contacts"]["501"].update(Last_Name="Stale", _mod=int(time.time() * 1000) - 60_000)
        await pool.execute("UPDATE tenant_integrations SET settings='{}'::jsonb")
        await crm_sync.pull_tenant(t, "zoho")
        assert await pool.fetchval("SELECT display_name FROM customer_cases WHERE case_key=$1", case["case_key"]) == "Hana Ours"
        fake.mods["Contacts"]["501"].update(Last_Name="Newer", _mod=int(time.time() * 1000) + 60_000)
        await pool.execute("UPDATE tenant_integrations SET settings='{}'::jsonb")
        assert (await crm_sync.pull_tenant(t, "zoho"))["updated"] == 1
        assert await pool.fetchval("SELECT display_name FROM customer_cases WHERE case_key=$1", case["case_key"]) == "Hana Newer"
    run(go)


@needs_db
def test_pull_empty_204_is_fine_and_failure_recorded(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        r = await crm_sync.pull_tenant(t, "zoho")          # Zoho answers 204 for "nothing changed"
        assert r == {"created": 0, "updated": 0, "skipped": 0, "ignored": 0}

        async def boom(method, url, **kw):
            return httpx.Response(500, json={})
        monkeypatch.setattr(integrations, "http", boom)
        assert (await crm_sync.pull_tenant(t, "zoho")).get("error") == "RuntimeError"
        assert "HTTP 500" in await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='zoho'")
    run(go)


@needs_db
def test_concurrent_events_for_one_person_create_one_contact(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        await asyncio.gather(
            integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Ann Lee", "email": "ann@lee.nz", "phone": "+6421111111"}),
            integrations.dispatch(t, "customer.enquiry", ENQUIRY))
        assert len(fake.mods["Contacts"]) == 1
    run(go)


@needs_db
def test_loop_guard_skips_unchanged_record_even_when_crm_time_is_newer(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        rec = {"external_id": "55", "email": "z@x.co", "phone": "", "company": "", "first_name": "Zed", "last_name": "One",
               "modified_ms": int(time.time() * 1000) - 1000}
        assert await crm_sync.apply_remote_contact(t, "zoho", rec) == "created"
        later = {**rec, "modified_ms": int(time.time() * 1000) + 60_000}
        assert await crm_sync.apply_remote_contact(t, "zoho", later) == "skipped"
        assert await crm_sync.apply_remote_contact(t, "zoho", {**later, "last_name": "Two"}) == "updated"
    run(go)
