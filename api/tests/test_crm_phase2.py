"""CRM as source of truth (Phase 2) against a FAKE HubSpot. No live vendor call was made."""
from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from app import casetimeline, crm_sync, integrations, suppressions
from app.config import get_settings
from tests.test_crm_hubspot import FakeHubSpot, _setup, needs_db, run

class Fake(FakeHubSpot):
    """FakeHubSpot + GET contact by id, failure injection and latency."""

    def __init__(self):
        super().__init__()
        self.fail = 0          # HTTP status to return for every call, 0 = healthy
        self.delay = 0.0
        self.gets = 0

    async def __call__(self, method, url, **kw):
        path = url.replace("https://api.hubapi.com", "")
        if "/oauth/" not in url:
            if self.delay:
                await asyncio.sleep(self.delay)
            if self.fail:
                return httpx.Response(self.fail, json={})
            if method == "GET" and path.startswith("/crm/v3/objects/contacts/"):
                self.gets += 1
                cid = path.split("?")[0].rsplit("/", 1)[1]
                c = self.contacts.get(cid)
                if not c:
                    return httpx.Response(404, json={})
                return httpx.Response(200, json={"id": cid, "properties": c["properties"]})
        return await super().__call__(method, url, **kw)

    def writes(self):
        return [(m, u) for m, u in self.calls if m in ("PATCH", "PUT", "DELETE") or
                (m == "POST" and "/contacts" in u and "search" not in u)]


async def _opt_in(pool, t):
    await crm_sync._save_settings(t, "hubspot", source_of_truth=True)
    crm_sync.reset_sot_state()


async def _setup2(pool, monkeypatch):
    crm_sync.reset_sot_state()
    t, _ = await _setup(pool, monkeypatch)
    fake = Fake()
    monkeypatch.setattr(integrations, "http", fake)
    return t, fake


def _crm(fake, cid, **props):
    base = {"email": "", "phone": "", "firstname": "", "lastname": "", "company": ""}
    fake.contacts[cid] = {"id": cid, "_mod": int(time.time() * 1000), "properties": {**base, **props}}


async def _linked_case(pool, t, fake, cid="7", email="bo@x.co", phone="+6421000111"):
    """A customer both sides know, linked, then the CRM edits it."""
    _crm(fake, cid, email=email, phone=phone, firstname="Bo", lastname="Old", company="Old Co")
    await crm_sync.pull_tenant(t, "hubspot")
    return await pool.fetchrow("SELECT * FROM customer_cases WHERE tenant_id=$1", t)


@needs_db
def test_opt_in_off_keeps_last_write_wins_and_makes_no_live_reads(monkeypatch):
    async def go(pool):
        t, fake = await _setup2(pool, monkeypatch)
        await _linked_case(pool, t, fake)
        await pool.execute("UPDATE customer_cases SET display_name='Bo Ours', updated_at=now() WHERE tenant_id=$1", t)
        fake.contacts["7"]["properties"]["lastname"] = "Stale"
        fake.contacts["7"]["_mod"] = int(time.time() * 1000) - 60_000
        await pool.execute("UPDATE tenant_integrations SET settings='{}'::jsonb")
        assert (await crm_sync.pull_tenant(t, "hubspot"))["skipped"] == 1
        assert await pool.fetchval("SELECT display_name FROM customer_cases WHERE tenant_id=$1", t) == "Bo Ours"
        await casetimeline.reconcile(t, email="bo@x.co", name="Bo", default_cc="64", source="chat")
        assert fake.gets == 0
    run(go)


@needs_db
def test_opt_in_crm_edit_older_than_ours_still_wins_and_old_phone_stays_alias(monkeypatch):
    async def go(pool):
        t, fake = await _setup2(pool, monkeypatch)
        case = await _linked_case(pool, t, fake)
        await _opt_in(pool, t)
        await pool.execute("UPDATE customer_cases SET display_name='Bo Ours', updated_at=now() WHERE tenant_id=$1", t)
        fake.contacts["7"]["properties"].update(lastname="Crm", phone="+6421999888", email="bo2@x.co", company="New Co")
        fake.contacts["7"]["_mod"] = int(time.time() * 1000) - 60_000      # older than our edit
        await pool.execute("UPDATE tenant_integrations SET settings=settings-'pull_cursor'")
        assert (await crm_sync.pull_tenant(t, "hubspot"))["updated"] == 1
        row = await pool.fetchrow("SELECT * FROM customer_cases WHERE id=$1", case["id"])
        assert row["display_name"] == "Bo Crm" and row["company"] == "New Co"
        assert row["primary_email"] == "bo2@x.co" and row["primary_phone"] == "+6421999888"
        vals = {r["value"] for r in await pool.fetch("SELECT value FROM customer_addresses WHERE case_id=$1", case["id"])}
        assert {"+6421000111", "bo@x.co", "+6421999888", "bo2@x.co"} <= vals       # old ones kept as aliases
    run(go)


@needs_db
def test_read_through_on_identity_resolution_refreshes_and_caches(monkeypatch):
    async def go(pool):
        t, fake = await _setup2(pool, monkeypatch)
        case = await _linked_case(pool, t, fake)
        await _opt_in(pool, t)
        fake.contacts["7"]["properties"].update(firstname="Beau", company="Fresh Co")
        got = await casetimeline.reconcile(t, email="bo@x.co", name="Bo", default_cc="64", source="chat")
        assert got["display_name"] == "Beau Old" and got["company"] == "Fresh Co" and got["id"] == case["id"]
        n = fake.gets
        await casetimeline.reconcile(t, email="bo@x.co", name="Bo", default_cc="64", source="chat")
        assert fake.gets == n                   # 60 s TTL: one read per conversation
        assert not fake.writes()                # reading never writes to the CRM
    run(go)


@needs_db
def test_crm_down_slow_or_throttled_uses_cache_and_breaker_opens_then_closes(monkeypatch):
    async def go(pool):
        t, fake = await _setup2(pool, monkeypatch)
        case = await _linked_case(pool, t, fake)
        await _opt_in(pool, t)
        for status in (429, 500, 401):
            crm_sync._SOT_CACHE.clear()
            fake.fail = status
            got = await casetimeline.reconcile(t, email="bo@x.co", default_cc="64", source="call")
            assert got["id"] == case["id"] and got["display_name"] == "Bo Old"     # call goes on, cache used
        assert "crm_read_fallback" in await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='hubspot'")
        assert crm_sync._breaker_open(t, "hubspot")
        fake.fail = 0
        crm_sync._SOT_CACHE.clear()
        before = len(fake.calls)
        await casetimeline.reconcile(t, email="bo@x.co", default_cc="64", source="call")
        assert len(fake.calls) == before        # breaker open: cache only, no live call
        crm_sync._BREAKER[(str(t), "hubspot")]["open_until"] = 0     # 5 minutes pass
        fake.contacts["7"]["properties"]["firstname"] = "Back"
        got = await casetimeline.reconcile(t, email="bo@x.co", default_cc="64", source="call")
        assert got["display_name"].startswith("Back")
        # slow: over the voice budget -> cache, bounded wait
        crm_sync.reset_sot_state()
        fake.delay = 3
        t0 = time.monotonic()
        got = await casetimeline.reconcile(t, email="bo@x.co", default_cc="64", source="voice")
        assert time.monotonic() - t0 < 2 and got["display_name"].startswith("Back")
    run(go)


@needs_db
def test_do_not_contact_on_our_side_survives_crm_overwrite(monkeypatch):
    async def go(pool):
        t, fake = await _setup2(pool, monkeypatch)
        await _linked_case(pool, t, fake)
        await suppressions.add(t, "bo@x.co", "unsubscribe", "owner")
        await _opt_in(pool, t)
        fake.contacts["7"]["properties"].update(email="bo2@x.co")
        await casetimeline.reconcile(t, email="bo@x.co", default_cc="64", source="chat")
        assert await suppressions.is_suppressed(t, "bo@x.co")
    run(go)


@needs_db
def test_deleted_orphans_link_keeps_case_and_merged_follows_survivor(monkeypatch):
    async def go(pool):
        t, fake = await _setup2(pool, monkeypatch)
        case = await _linked_case(pool, t, fake)
        await _opt_in(pool, t)
        del fake.contacts["7"]
        got = await casetimeline.reconcile(t, email="bo@x.co", default_cc="64", source="chat")
        assert got["id"] == case["id"]
        assert await crm_sync.link_get(t, "hubspot", "orphan", case["case_key"]) == "7"
        assert await pool.fetchval("SELECT count(*) FROM customer_cases WHERE tenant_id=$1", t) == 1
        # merged: old id gone, survivor holds the same email
        crm_sync.reset_sot_state(); await _opt_in(pool, t)
        _crm(fake, "9", email="bo@x.co", firstname="Merged", lastname="Bo")
        await casetimeline.reconcile(t, email="bo@x.co", default_cc="64", source="chat")
        assert await crm_sync.link_get(t, "hubspot", "contact", case["case_key"]) == "9"
        assert (await pool.fetchrow("SELECT * FROM customer_cases WHERE id=$1", case["id"]))["display_name"] == "Merged Bo"
    run(go)


@needs_db
def test_ambiguous_match_email_wins_and_no_crm_write(monkeypatch):
    async def go(pool):
        t, fake = await _setup2(pool, monkeypatch)
        await casetimeline.reconcile(t, email="a@x.co", phone="+6421555000", name="Zed", default_cc="64", source="inbound")
        _crm(fake, "20", email="a@x.co", phone="+6421000001", firstname="ByEmail")
        _crm(fake, "21", email="b@x.co", phone="+6421555000", firstname="ByPhone")
        await _opt_in(pool, t)
        got = await casetimeline.reconcile(t, email="a@x.co", phone="+6421555000", default_cc="64", source="chat")
        assert got["display_name"] == "ByEmail" and not fake.writes()
    run(go)


@needs_db
def test_push_of_mapped_fields_stops_when_opted_in(monkeypatch):
    async def go(pool):
        t, fake = await _setup2(pool, monkeypatch)
        case = await _linked_case(pool, t, fake)
        await _opt_in(pool, t)
        await pool.execute("UPDATE customer_cases SET display_name='Bo Renamed' WHERE id=$1", case["id"])
        await pool.execute("DELETE FROM integration_links WHERE kind='hash'")
        before = len(fake.writes())
        await integrations.dispatch(t, "customer.enquiry", {"lead_id": "L9", "channel": "form", "name": "Bo Renamed",
                                    "email": "bo@x.co", "message": "hi", "case_key": case["case_key"]})
        assert len(fake.writes()) == before and fake.contacts["7"]["properties"]["lastname"] == "Old"
    run(go)


@needs_db
def test_owner_toggle_rules_and_kill_switch(monkeypatch):
    async def go(pool):
        t, fake = await _setup2(pool, monkeypatch)
        owner = {"tenant_id": t, "role": "owner"}
        await crm_sync.set_source_of_truth("hubspot", crm_sync.SotIn(enabled=True), user=owner)
        assert await crm_sync.sot_provider(t) == "hubspot"
        with pytest.raises(Exception) as e:
            await crm_sync.set_source_of_truth("jobber", crm_sync.SotIn(enabled=True), user=owner)
        assert e.value.status_code == 404                        # Jobber excluded
        monkeypatch.setattr(get_settings(), "crm_sot_enabled", False, raising=False)
        crm_sync.reset_sot_state()
        assert await crm_sync.sot_provider(t) is None            # kill switch, no deploy
        monkeypatch.setattr(get_settings(), "crm_sot_enabled", True, raising=False)
        await crm_sync.set_source_of_truth("hubspot", crm_sync.SotIn(enabled=False), user=owner)
        assert await crm_sync.sot_provider(t) is None
        await pool.execute("UPDATE tenant_integrations SET status='disconnected'")
        with pytest.raises(Exception) as e:
            await crm_sync.set_source_of_truth("hubspot", crm_sync.SotIn(enabled=True), user=owner)
        assert e.value.status_code == 409
    run(go)


@needs_db
def test_other_adapters_get_contact_normalise_and_report_gone(monkeypatch):
    """Pipedrive, Zoho, Salesforce: faked at the vendor-call layer (no live vendor)."""
    from app import crm_pipedrive, crm_salesforce, crm_zoho

    async def go(pool):
        t = await pool.fetchval("INSERT INTO tenants(slug,name,public_key) VALUES('o','o','pk_o') RETURNING id")

        async def pd(tenant, method, path, body=None, query=""):
            if "/persons/search" in path:
                return {"data": {"items": [{"item": {"id": 5}}]}}
            if path == "/api/v2/persons/5":
                return {"data": {"id": 5, "name": "Cy Dee", "email": [{"value": "c@d.co", "primary": True}],
                                 "phone": [{"value": "+6421333"}], "org_id": None, "update_time": "2026-12-01T00:00:00Z"}}
            raise RuntimeError("Pipedrive GET failed (HTTP 404)")
        monkeypatch.setattr(crm_pipedrive, "_call", pd)
        rec = await crm_pipedrive.get_contact(t, email="c@d.co")
        assert rec["external_id"] == "5" and rec["first_name"] == "Cy" and rec["email"] == "c@d.co"
        with pytest.raises(crm_sync.CrmGone):
            await crm_pipedrive.get_contact(t, external_id="99")

        async def zo(tenant, method, path, body=None, query="", headers=None):
            if "/search" in path:
                return {"data": [{"id": "z1"}]}
            if path.endswith("/z1"):
                return {"data": [{"id": "z1", "Email": "z@z.co", "Phone": "+6421444", "First_Name": "Zo", "Last_Name": "Ee",
                                  "Account_Name": {"name": "Zed"}, "Modified_Time": "2026-12-01T00:00:00+13:00"}]}
            return {}
        monkeypatch.setattr(crm_zoho, "_call", zo)
        rec = await crm_zoho.get_contact(t, email="z@z.co")
        assert rec["external_id"] == "z1" and rec["company"] == "Zed"
        with pytest.raises(crm_sync.CrmGone):
            await crm_zoho.get_contact(t, external_id="none")

        async def sf(tenant, q):
            if "Id = 'gone'" in q:
                return []
            if "FROM Contact WHERE Email" in q or "WHERE Email" in q:
                return [{"Id": "s1"}]
            return [{"Id": "s1", "Email": "s@s.co", "Phone": "+6421555", "FirstName": "Sa", "LastName": "Fi",
                     "Account": {"Name": "Sf Co"}, "SystemModstamp": "2026-12-01T00:00:00.000+0000"}]
        monkeypatch.setattr(crm_salesforce, "_soql", sf)
        rec = await crm_salesforce.get_contact(t, email="s@s.co")
        assert rec["external_id"] == "s1" and rec["company"] == "Sf Co"
        with pytest.raises(crm_sync.CrmGone):
            await crm_salesforce.get_contact(t, external_id="gone")
    run(go)
