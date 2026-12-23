"""Pipedrive native connector against a FAKE Pipedrive (no live account used)."""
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

from app import casetimeline, crm_pipedrive, crm_sync, db, integrations, main as app_main, owner_auth
from app.config import get_settings

DSN = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")
SCHEMA = (pathlib.Path(__file__).resolve().parents[1] / "app" / "schema.sql").read_text()
DOM = "https://acme.pipedrive.test"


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


class FakePipedrive:
    def __init__(self):
        self.persons: dict[str, dict] = {}
        self.orgs: dict[str, dict] = {}
        self.objs: dict[str, dict[str, dict]] = {}
        self.calls: list[tuple[str, str]] = []
        self.n = 100
        self.basic_auth = None

    def _id(self):
        self.n += 1
        return str(self.n)

    def make_person(self, **kw):
        pid = kw.pop("id", None) or self._id()
        mod = kw.pop("mod_ms", int(time.time() * 1000))
        self.persons[pid] = {"id": int(pid), **kw, "_mod": mod}
        return pid

    async def __call__(self, method, url, **kw):
        self.calls.append((method, url))
        body = json.loads(kw["content"]) if kw.get("content") else {}
        if url.endswith("/oauth/token"):
            self.basic_auth = kw.get("auth")
            return httpx.Response(200, json={"access_token": "tok-new", "refresh_token": "r2", "expires_in": 3599, "api_domain": DOM})
        if url.endswith("/v1/users/me"):
            return httpx.Response(200, json={"data": {"company_name": "Acme Plumbing"}})
        sp = urlsplit(url)
        path, q = sp.path, {k: v[0] for k, v in parse_qs(sp.query).items()}
        if path == "/api/v2/persons/search":
            term, field = q["term"], q["fields"]
            hit = [p for p in self.persons.values() if any(e["value"] == term for e in p.get(field, []) or [])]
            return httpx.Response(200, json={"data": {"items": [{"item": {"id": hit[0]["id"]}}] if hit else []}})
        if path == "/api/v2/organizations/search":
            hit = [o for o in self.orgs.values() if o["name"] == q["term"]]
            return httpx.Response(200, json={"data": {"items": [{"item": {"id": hit[0]["id"]}}] if hit else []}})
        if path == "/api/v2/organizations" and method == "POST":
            oid = self._id()
            self.orgs[oid] = {"id": int(oid), "name": body["name"]}
            return httpx.Response(201, json={"data": {"id": int(oid)}})
        m = re.match(r"/api/v2/organizations/(\d+)$", path)
        if m:
            return httpx.Response(200, json={"data": self.orgs[m.group(1)]})
        if path == "/api/v2/persons" and method == "GET":
            since = datetime.fromisoformat(q["updated_since"].replace("Z", "+00:00")).timestamp() * 1000
            rows = sorted([p for p in self.persons.values() if p["_mod"] >= since], key=lambda p: p["_mod"])[:100]
            return httpx.Response(200, json={"data": [
                {**{k: v for k, v in p.items() if k != "_mod"},
                 "update_time": datetime.fromtimestamp(p["_mod"] / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")} for p in rows]})
        if path == "/api/v2/persons" and method == "POST":
            pid = self._id()
            self.persons[pid] = {"id": int(pid), **body, "_mod": int(time.time() * 1000)}
            return httpx.Response(201, json={"data": {"id": int(pid)}})
        m = re.match(r"/api/v2/persons/(\d+)$", path)
        if m and method == "PATCH":
            self.persons[m.group(1)].update(body)
            self.persons[m.group(1)]["_mod"] = int(time.time() * 1000)
            return httpx.Response(200, json={"data": {"id": int(m.group(1))}})
        m = re.match(r"/(?:api/v2|v1)/(notes|activities|deals|leads)$", path)
        if m and method == "POST":
            oid = self._id()
            self.objs.setdefault(m.group(1), {})[oid] = dict(body)
            return httpx.Response(201, json={"data": {"id": oid if m.group(1) == "leads" else int(oid)}})
        m = re.match(r"/api/v2/(activities)/(\d+)$", path)
        if m and method == "PATCH":
            self.objs[m.group(1)][m.group(2)].update(body)
            return httpx.Response(200, json={"data": {"id": int(m.group(2))}})
        return httpx.Response(404, json={})

    def posts(self, kind):
        return [u for m, u in self.calls if m == "POST" and re.search(r"/(?:api/v2|v1)/%s$" % kind, u)]


async def _setup(pool, monkeypatch, slug="pd"):
    t = await pool.fetchval("INSERT INTO tenants(slug,name,public_key) VALUES($1,$2,$3) RETURNING id", slug, slug, "pk_" + slug)
    s = get_settings()
    monkeypatch.setattr(s, "pipedrive_client_id", "cid", raising=False)
    monkeypatch.setattr(s, "pipedrive_client_secret", "csec", raising=False)
    await integrations._save(t, "pipedrive", {"access_token": "tok", "refresh_token": "r", "api_domain": DOM, "expires_at": int(time.time()) + 3000})
    fake = FakePipedrive()
    monkeypatch.setattr(integrations, "http", fake)
    return t, fake


ENQUIRY = {"lead_id": "L1", "channel": "form", "name": "Ann Lee", "company": "Lee Ltd", "phone": "+6421111111",
           "email": "ann@lee.nz", "message": "Need a quote", "case_key": ""}


def test_disabled_until_credentials(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "pipedrive_client_id", "", raising=False)
    monkeypatch.setattr(s, "pipedrive_client_secret", "", raising=False)
    assert integrations.available()["pipedrive"]["enabled"] is False
    with pytest.raises(Exception) as e:
        integrations._require("pipedrive")
    assert e.value.status_code == 409
    assert "pipedrive" in crm_sync.ADAPTERS and integrations.CRM_SUPPORT["pipedrive"]["level"] == "native"


@needs_db
def test_callback_uses_basic_auth_keeps_api_domain_encrypted(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch, "cb")
        await pool.execute("DELETE FROM tenant_integrations")
        await integrations.complete_oauth(t, "pipedrive", "code1")
        assert fake.basic_auth == ("cid", "csec")
        row = await integrations._row(t, "pipedrive")
        assert row["external_account"] == "Acme Plumbing" and "tok-new" not in json.dumps(row["credentials"], default=str)
        assert integrations._creds(row)["api_domain"] == DOM
    run(go)


@needs_db
def test_push_every_event_kind_once_and_idempotent(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        for _ in range(2):
            await integrations.dispatch(t, "customer.enquiry", ENQUIRY)
            await integrations.dispatch(t, "customer.enquiry", {"lead_id": "L2", "channel": "chat", "name": "Ann Lee", "email": "ann@lee.nz", "message": "hi there"})
            await integrations.dispatch(t, "call.completed", {"call_sid": "CA1", "from": "+6421111111", "started_at": "2026-12-05T01:00:00+00:00", "ended_at": "2026-12-05T01:05:00+00:00", "transcript": "hello"})
            await integrations.dispatch(t, "appointment.booked", {"appointment_id": "A1", "starts_at": "2026-12-09T01:00:00+00:00", "ends_at": "2026-12-09T02:00:00+00:00", "name": "Ann Lee", "phone": "+6421111111", "email": "ann@lee.nz", "notes": "n"})
            await integrations.dispatch(t, "quote.accepted", {"quote_id": "Q1", "number": "Q-7", "total_cents": 12345, "contact": {"name": "Ann Lee", "email": "ann@lee.nz"}})
            await integrations.dispatch(t, "task.created", {"task_id": "7", "title": "Call Ann", "notes": "", "due_at": None, "case_id": ""})
        assert len(fake.persons) == 1 and len(fake.orgs) == 1
        person = next(iter(fake.persons.values()))
        assert person["email"][0]["value"] == "ann@lee.nz" and person["first_name"] == "Ann" and person["org_id"]
        assert [len(fake.posts(k)) for k in ("leads", "notes", "activities", "deals")] == [1, 2, 3, 1]
        assert sorted(a["type"] for a in fake.objs["activities"].values()) == ["call", "meeting", "task"]
        assert next(a for a in fake.objs["activities"].values() if a["type"] == "call")["duration"] == "00:05"
        assert next(iter(fake.objs["deals"].values()))["status"] == "won" and next(iter(fake.objs["deals"].values()))["value"] == 123.45
        await integrations.dispatch(t, "appointment.rescheduled", {"appointment_id": "A1", "starts_at": "2026-12-10T03:00:00+00:00", "ends_at": "2026-12-10T04:00:00+00:00"})
        meet = next(a for a in fake.objs["activities"].values() if a["type"] == "meeting")
        assert meet["due_date"] == "2026-12-10" and meet["due_time"] == "03:00" and len(fake.posts("activities")) == 3
        assert await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='pipedrive'") == ""
    run(go)


@needs_db
def test_empty_chat_greeting_creates_nothing(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        await integrations.dispatch(t, "customer.enquiry", {"lead_id": "L9", "channel": "chat", "message": "hi"})
        assert not fake.persons and not fake.calls
    run(go)


@needs_db
def test_mapping_override_applies(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        app_main.app.dependency_overrides[owner_auth.current_user] = lambda: {"tenant_id": t, "role": "owner", "email": "o@acme.nz"}
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://t") as c:
                assert (await c.get("/owner/integrations/pipedrive/mapping")).json()["mapping"]["first_name"] == "first_name"
                ok = await c.put("/owner/integrations/pipedrive/mapping", json={"mapping": {"phone": "abc123def_phone"}})
                assert ok.status_code == 200
        finally:
            app_main.app.dependency_overrides.clear()
        await integrations.dispatch(t, "customer.enquiry", ENQUIRY)
        p = next(iter(fake.persons.values()))
        assert p["abc123def_phone"][0]["value"] == "+6421111111" and "phone" not in p
    run(go)


@needs_db
def test_pull_creates_no_echo_and_last_write_wins(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        oid = "900"
        fake.orgs[oid] = {"id": 900, "name": "Kim Co"}
        fake.make_person(id="501", name="Hana Kim", first_name="Hana", last_name="Kim", org_id=900,
                         email=[{"value": "hana@x.co", "primary": True}], phone=[{"value": "+6421222222", "primary": True}],
                         mod_ms=int(time.time() * 1000) - 5000)
        assert (await crm_sync.pull_tenant(t, "pipedrive"))["created"] == 1
        case = await pool.fetchrow("SELECT * FROM customer_cases WHERE tenant_id=$1", t)
        assert case["display_name"] == "Hana Kim" and case["company"] == "Kim Co"
        n = len(fake.calls)
        r = await crm_sync.pull_tenant(t, "pipedrive")
        assert r["created"] == 0 and r["updated"] == 0
        assert not [1 for m, u in fake.calls[n:] if m in ("PATCH", "PUT") or (m == "POST" and "search" not in u)]
        # our own push is not re-imported
        ann = await casetimeline.reconcile(t, phone="+6421111111", email="ann@lee.nz", name="Ann Lee", company="Lee Ltd", default_cc="64", source="inbound")
        await integrations.dispatch(t, "customer.enquiry", {**ENQUIRY, "case_key": ann["case_key"]})
        # Newer than our copy, so only the loop guard can stop our own push coming back as a change.
        next(c for k, c in fake.persons.items() if k != "501")["_mod"] += 60_000
        r = await crm_sync.pull_tenant(t, "pipedrive")
        assert r["created"] == 0 and r["updated"] == 0
        # LWW: stale CRM edit loses, newer wins
        await pool.execute("UPDATE customer_cases SET display_name='Hana Ours', updated_at=now() WHERE case_key=$1", case["case_key"])
        fake.persons["501"].update(first_name="Hana", last_name="Stale", _mod=int(time.time() * 1000) - 60_000)
        await pool.execute("UPDATE tenant_integrations SET settings='{}'::jsonb")
        await crm_sync.pull_tenant(t, "pipedrive")
        assert await pool.fetchval("SELECT display_name FROM customer_cases WHERE case_key=$1", case["case_key"]) == "Hana Ours"
        fake.persons["501"].update(last_name="Newer", _mod=int(time.time() * 1000) + 60_000)
        await pool.execute("UPDATE tenant_integrations SET settings='{}'::jsonb")
        assert (await crm_sync.pull_tenant(t, "pipedrive"))["updated"] == 1
        assert await pool.fetchval("SELECT display_name FROM customer_cases WHERE case_key=$1", case["case_key"]) == "Hana Newer"
    run(go)


@needs_db
def test_pull_failure_recorded_never_raises(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)

        async def boom(method, url, **kw):
            return httpx.Response(500, json={})
        monkeypatch.setattr(integrations, "http", boom)
        assert (await crm_sync.pull_tenant(t, "pipedrive")).get("error") == "RuntimeError"
        assert "HTTP 500" in await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='pipedrive'")
    run(go)


@needs_db
def test_concurrent_events_for_one_person_create_one_person(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        await asyncio.gather(
            integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Ann Lee", "email": "ann@lee.nz", "phone": "+6421111111"}),
            integrations.dispatch(t, "customer.enquiry", ENQUIRY))
        assert len(fake.persons) == 1
    run(go)


@needs_db
def test_loop_guard_skips_unchanged_record_even_when_crm_time_is_newer(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        rec = {"external_id": "55", "email": "z@x.co", "phone": "", "company": "", "first_name": "Zed", "last_name": "One",
               "modified_ms": int(time.time() * 1000) - 1000}
        assert await crm_sync.apply_remote_contact(t, "pipedrive", rec) == "created"
        later = {**rec, "modified_ms": int(time.time() * 1000) + 60_000}      # newer clock, same fields = our own echo
        assert await crm_sync.apply_remote_contact(t, "pipedrive", later) == "skipped"
        assert await crm_sync.apply_remote_contact(t, "pipedrive", {**later, "last_name": "Two"}) == "updated"
    run(go)
