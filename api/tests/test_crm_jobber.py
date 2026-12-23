"""Jobber native connector against a FAKE Jobber (GraphQL) (no live account used)."""
from __future__ import annotations

import asyncio
import json
import os
import pathlib
import re
import time
from datetime import datetime, timezone

import asyncpg
import httpx
import pytest

from app import casetimeline, crm_jobber, crm_sync, db, integrations, main as app_main, owner_auth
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


class FakeJobber:
    def __init__(self):
        self.clients: dict[str, dict] = {}
        self.objs: dict[str, dict[str, dict]] = {}
        self.ops: list[str] = []
        self.token_forms: list[dict] = []
        self.auth_headers: set[str] = set()
        self.versions: set[str] = set()
        self.n = 100
        self.throttle = False

    def _id(self):
        self.n += 1
        return f"Z2lkOi8v{self.n}"

    def make_client(self, **kw):
        cid = kw.pop("id", None) or self._id()
        mod = kw.pop("mod_ms", int(time.time() * 1000))
        self.clients[cid] = {"id": cid, "firstName": "", "lastName": "", "companyName": "", "emails": [], "phones": [], **kw, "_mod": mod}
        return cid

    def count(self, op):
        return self.ops.count(op)

    async def __call__(self, method, url, **kw):
        h = kw.get("headers") or {}
        if "Authorization" in h:
            self.auth_headers.add(h["Authorization"])
        if url.endswith("/oauth/token"):
            self.token_forms.append(dict(kw.get("data") or {}))
            out = {"access_token": "tok-new"}
            if kw["data"]["grant_type"] == "authorization_code":
                out["refresh_token"] = "r2"
            else:
                out["refresh_token"] = "r3"       # Jobber rotates the refresh token on every refresh
            return httpx.Response(200, json=out)
        assert url == "https://api.getjobber.com/api/graphql"
        self.versions.add(h.get("X-JOBBER-GRAPHQL-VERSION", ""))
        req = json.loads(kw["content"])
        op = re.match(r"\s*(?:query|mutation) (\w+)", req["query"]).group(1)
        v = req["variables"]
        self.ops.append(op)
        if self.throttle:
            return httpx.Response(200, json={"errors": [{"message": "Throttled"}]})
        if op == "AccountName":
            return httpx.Response(200, json={"data": {"account": {"name": "Acme Plumbing"}}})
        if op == "ClientSearch":
            term = v["term"].lower()
            hit = [c for c in self.clients.values() if any(term in e["address"].lower() for e in c["emails"]) or any(term in x["number"] for x in c["phones"])]
            return httpx.Response(200, json={"data": {"clients": {"nodes": hit[:5]}}})
        if op == "ClientCreate":
            cid = self._id()
            self.make_client(id=cid, **v["input"])
            return httpx.Response(200, json={"data": {"clientCreate": {"client": {"id": cid}, "userErrors": []}}})
        if op == "ClientEdit":
            self.clients[v["clientId"]].update(v["input"])
            self.clients[v["clientId"]]["_mod"] = int(time.time() * 1000)
            return httpx.Response(200, json={"data": {"clientEdit": {"client": {"id": v["clientId"]}, "userErrors": []}}})
        for opn, root, field, store in (("ClientNote", "clientCreateNote", "clientNote", "ClientNote"), ("RequestNote", "requestCreateNote", "requestNote", "RequestNote"),
                                        ("RequestCreate", "requestCreate", "request", "Request")):
            if op == opn:
                oid = self._id()
                parent = v.get("clientId") or v.get("requestId") or ""
                self.objs.setdefault(store, {})[oid] = {"id": oid, "parent": parent, **v["input"]}
                if self.fail_next(opn):
                    return httpx.Response(200, json={"data": {root: {field: None, "userErrors": [{"message": "Nope"}]}}})
                return httpx.Response(200, json={"data": {root: {field: {"id": oid}, "userErrors": []}}})
        if op == "ClientsChanged":
            since = datetime.fromisoformat(v["after"].replace("Z", "+00:00")).timestamp() * 1000
            rows = sorted([c for c in self.clients.values() if c["_mod"] >= since], key=lambda c: c["_mod"])[:100]
            return httpx.Response(200, json={"data": {"clients": {"nodes": [
                {**{k: x for k, x in c.items() if k != "_mod"},
                 "updatedAt": datetime.fromtimestamp(c["_mod"] / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")} for c in rows]}}})
        return httpx.Response(404, json={})

    reject: set = set()

    def fail_next(self, op):
        return op in self.reject


async def _setup(pool, monkeypatch, slug="jb", expires=3000):
    t = await pool.fetchval("INSERT INTO tenants(slug,name,public_key) VALUES($1,$2,$3) RETURNING id", slug, slug, "pk_" + slug)
    s = get_settings()
    monkeypatch.setattr(s, "jobber_client_id", "cid", raising=False)
    monkeypatch.setattr(s, "jobber_client_secret", "csec", raising=False)
    await integrations._save(t, "jobber", {"access_token": "tok", "refresh_token": "r", "expires_at": int(time.time()) + expires})
    fake = FakeJobber()
    monkeypatch.setattr(integrations, "http", fake)
    return t, fake


ENQUIRY = {"lead_id": "L1", "channel": "form", "name": "Ann Lee", "company": "Lee Ltd", "phone": "+6421111111",
           "email": "ann@lee.nz", "message": "Need a quote", "case_key": ""}


def test_disabled_until_credentials(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "jobber_client_id", "", raising=False)
    monkeypatch.setattr(s, "jobber_client_secret", "", raising=False)
    assert integrations.available()["jobber"]["enabled"] is False
    with pytest.raises(Exception) as e:
        integrations._require("jobber")
    assert e.value.status_code == 409
    assert "jobber" in crm_sync.ADAPTERS and integrations.CRM_SUPPORT["jobber"]["level"] == "native"


@needs_db
def test_callback_names_account_and_encrypts_tokens(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch, "cb")
        await pool.execute("DELETE FROM tenant_integrations")
        await integrations.complete_oauth(t, "jobber", "code1")
        assert fake.token_forms[0]["client_id"] == "cid" and fake.token_forms[0]["client_secret"] == "csec"
        row = await integrations._row(t, "jobber")
        assert row["external_account"] == "Acme Plumbing" and "tok-new" not in json.dumps(row["credentials"], default=str)
        assert integrations._creds(row)["refresh_token"] == "r2"
        assert fake.versions == {crm_jobber.VERSION}
    run(go)


@needs_db
def test_refresh_stores_the_rotated_refresh_token(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch, "rf", expires=-10)
        await integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Ann Lee", "email": "ann@lee.nz", "phone": ""})
        assert fake.token_forms[0]["grant_type"] == "refresh_token" and fake.token_forms[0]["refresh_token"] == "r"
        assert integrations._creds(await integrations._row(t, "jobber"))["refresh_token"] == "r3"
        assert len(fake.clients) == 1
    run(go)


@needs_db
def test_push_every_event_kind_once_and_idempotent(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        await casetimeline.reconcile(t, phone="+6421111111", email="ann@lee.nz", name="Ann Lee", company="Lee Ltd", default_cc="64", source="inbound")
        for _ in range(2):
            await integrations.dispatch(t, "customer.enquiry", ENQUIRY)
            await integrations.dispatch(t, "customer.enquiry", {"lead_id": "L2", "channel": "chat", "name": "Ann Lee", "email": "ann@lee.nz", "message": "hi there"})
            await integrations.dispatch(t, "call.completed", {"call_sid": "CA1", "from": "+6421111111", "started_at": "2026-12-05T01:00:00+00:00", "ended_at": "2026-12-05T01:05:07+00:00", "transcript": "hello"})
            await integrations.dispatch(t, "appointment.booked", {"appointment_id": "A1", "starts_at": "2026-12-09T01:00:00+00:00", "ends_at": "2026-12-09T02:00:00+00:00", "name": "Ann Lee", "phone": "+6421111111", "email": "ann@lee.nz", "notes": "n"})
            await integrations.dispatch(t, "appointment.rescheduled", {"appointment_id": "A1", "starts_at": "2026-12-10T03:00:00+00:00", "ends_at": "2026-12-10T04:00:00+00:00"})
            await integrations.dispatch(t, "appointment.cancelled", {"appointment_id": "A1"})
            await integrations.dispatch(t, "quote.accepted", {"quote_id": "Q1", "number": "Q-7", "total_cents": 12345, "currency": "NZD", "contact": {"name": "Ann Lee", "email": "ann@lee.nz"}})
            ann = await pool.fetchval("SELECT id FROM customer_cases WHERE tenant_id=$1 LIMIT 1", t)
            await integrations.dispatch(t, "task.created", {"task_id": "7", "title": "Call Ann", "notes": "", "due_at": "2026-12-12T00:00:00+00:00", "case_id": ann})
        assert len(fake.clients) == 1 and fake.count("ClientEdit") == 0     # replays re-send nothing (field hash)
        c = next(iter(fake.clients.values()))
        assert c["firstName"] == "Ann" and c["lastName"] == "Lee" and c["companyName"] == "Lee Ltd"
        assert c["emails"][0]["address"] == "ann@lee.nz" and c["phones"][0]["number"] == "+6421111111"
        assert fake.count("RequestCreate") == 2            # the form enquiry + the booking
        reqs = list(fake.objs["Request"].values())
        booking = next(r for r in reqs if r["title"].startswith("Appointment"))
        assert booking["assessment"]["startAt"] == "2026-12-09T01:00:00Z" and booking["assessment"]["endAt"] == "2026-12-09T02:00:00Z"
        rnotes = [n["message"] for n in fake.objs["RequestNote"].values()]
        assert sorted(rnotes) == sorted(["[form] Need a quote", "Rescheduled to 2026-12-10T03:00:00+00:00", "Cancelled"])
        cnotes = [n["message"] for n in fake.objs["ClientNote"].values()]
        assert len(cnotes) == 4
        assert any(m.startswith("[chat] hi there") for m in cnotes) and any("(5:07)" in m and "hello" in m for m in cnotes)
        assert any("Quote Q-7 accepted: 123.45 NZD" in m for m in cnotes) and any(m.startswith("To-do: Call Ann (due 2026-12-12)") for m in cnotes)
        assert await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='jobber'") == ""
    run(go)


@needs_db
def test_existing_client_matched_exactly_not_fuzzily(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        fake.make_client(id="C2", lastName="Other", emails=[{"address": "joann@lee.nz.au", "primary": True}])   # fuzzy search hit, not the same person
        await integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Ann Lee", "email": "ann@lee.nz", "phone": ""})
        assert fake.count("ClientSearch") == 1 and fake.count("ClientCreate") == 1 and len(fake.clients) == 2
        fake.make_client(id="C1", lastName="Zed", emails=[{"address": "z@lee.nz", "primary": True}])
        await integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Zed", "email": "z@lee.nz", "phone": ""})
        assert fake.count("ClientCreate") == 1 and len(fake.clients) == 3      # exact match reused
    run(go)


@needs_db
def test_graphql_errors_and_user_errors_are_recorded(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        fake.throttle = True
        await integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Ann Lee", "email": "ann@lee.nz", "phone": ""})
        assert "Throttled" in await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='jobber'")
        assert not fake.clients
        fake.throttle = False
        FakeJobber.reject = {"RequestCreate"}
        try:
            await integrations.dispatch(t, "customer.enquiry", ENQUIRY)
        finally:
            FakeJobber.reject = set()
        assert "Nope" in await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='jobber'")
        assert await crm_sync.link_get(t, "jobber", "lead", "L1") is None
    run(go)


@needs_db
def test_empty_chat_greeting_and_task_without_customer_create_nothing(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        await integrations.dispatch(t, "customer.enquiry", {"lead_id": "L9", "channel": "chat", "message": "hi"})
        await integrations.dispatch(t, "task.created", {"task_id": "8", "title": "x", "case_id": ""})
        assert not fake.ops
    run(go)


@needs_db
def test_pull_creates_no_echo_and_last_write_wins(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        fake.make_client(id="C501", firstName="Hana", lastName="Kim", companyName="Kim Co",
                         emails=[{"address": "hana@x.co", "primary": True}], phones=[{"number": "+6421222222", "primary": True}],
                         mod_ms=int(time.time() * 1000) - 5000)
        assert (await crm_sync.pull_tenant(t, "jobber"))["created"] == 1
        case = await pool.fetchrow("SELECT * FROM customer_cases WHERE tenant_id=$1", t)
        assert case["display_name"] == "Hana Kim" and case["company"] == "Kim Co"
        n = len(fake.ops)
        r = await crm_sync.pull_tenant(t, "jobber")
        assert r["created"] == 0 and r["updated"] == 0
        assert [o for o in fake.ops[n:] if o != "ClientsChanged"] == []
        ann = await casetimeline.reconcile(t, phone="+6421111111", email="ann@lee.nz", name="Ann Lee", company="Lee Ltd", default_cc="64", source="inbound")
        await integrations.dispatch(t, "customer.enquiry", {**ENQUIRY, "case_key": ann["case_key"]})
        # Newer than our copy, so only the loop guard can stop our own push coming back as a change.
        next(c for k, c in fake.clients.items() if k != "C501")["_mod"] += 60_000
        r = await crm_sync.pull_tenant(t, "jobber")
        assert r["created"] == 0 and r["updated"] == 0
        await pool.execute("UPDATE customer_cases SET display_name='Hana Ours', updated_at=now() WHERE case_key=$1", case["case_key"])
        fake.clients["C501"].update(lastName="Stale", _mod=int(time.time() * 1000) - 60_000)
        await pool.execute("UPDATE tenant_integrations SET settings='{}'::jsonb")
        await crm_sync.pull_tenant(t, "jobber")
        assert await pool.fetchval("SELECT display_name FROM customer_cases WHERE case_key=$1", case["case_key"]) == "Hana Ours"
        fake.clients["C501"].update(lastName="Newer", _mod=int(time.time() * 1000) + 60_000)
        await pool.execute("UPDATE tenant_integrations SET settings='{}'::jsonb")
        assert (await crm_sync.pull_tenant(t, "jobber"))["updated"] == 1
        assert await pool.fetchval("SELECT display_name FROM customer_cases WHERE case_key=$1", case["case_key"]) == "Hana Newer"
    run(go)


@needs_db
def test_pull_failure_recorded_never_raises(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)

        async def boom(method, url, **kw):
            return httpx.Response(500, json={})
        monkeypatch.setattr(integrations, "http", boom)
        assert (await crm_sync.pull_tenant(t, "jobber")).get("error") == "RuntimeError"
        assert "HTTP 500" in await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='jobber'")
    run(go)


@needs_db
def test_concurrent_events_for_one_person_create_one_client(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        await asyncio.gather(
            integrations.dispatch(t, "customer.created", {"case_key": "", "name": "Ann Lee", "email": "ann@lee.nz", "phone": "+6421111111"}),
            integrations.dispatch(t, "customer.enquiry", ENQUIRY))
        assert len(fake.clients) == 1
    run(go)


@needs_db
def test_loop_guard_skips_unchanged_record_even_when_crm_time_is_newer(monkeypatch):
    async def go(pool):
        t, fake = await _setup(pool, monkeypatch)
        rec = {"external_id": "55", "email": "z@x.co", "phone": "", "company": "", "first_name": "Zed", "last_name": "One",
               "modified_ms": int(time.time() * 1000) - 1000}
        assert await crm_sync.apply_remote_contact(t, "jobber", rec) == "created"
        later = {**rec, "modified_ms": int(time.time() * 1000) + 60_000}
        assert await crm_sync.apply_remote_contact(t, "jobber", later) == "skipped"
        assert await crm_sync.apply_remote_contact(t, "jobber", {**later, "last_name": "Two"}) == "updated"
    run(go)
