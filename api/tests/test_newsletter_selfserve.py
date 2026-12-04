"""Newsletters: owner self-serve switch with a consent attestation, an operator lock that sticks, and a newsletter cooldown (6 days)
that is separate from the 30-day reactivation cooldown."""
import asyncio

import pytest

from app import campaigns, tenants
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant
from tests.test_newsletter import BODY

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def test_self_serve_enable_attestation_and_operator_lock(monkeypatch):
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            async with _client(a) as c:
                assert (await c.get("/owner/newsletters")).json()["enabled"] is False
                assert (await c.post("/owner/newsletters/enable", json={})).status_code == 400                       # no attestation
                assert (await c.post("/owner/newsletters/enable", json={"i_hold_marketing_consent": False})).status_code == 400
                assert await pool.fetchval("SELECT campaigns_enabled FROM tenants WHERE id=$1", a) is False
                assert (await c.post("/owner/newsletters/enable", json={"i_hold_marketing_consent": True})).json()["enabled"] is True
                row = await pool.fetchrow("SELECT campaigns_enabled, campaigns_attested_at, campaigns_attested_by FROM tenants WHERE id=$1", a)
                assert row["campaigns_enabled"] and row["campaigns_attested_at"] and row["campaigns_attested_by"]    # who and when recorded
                assert await pool.fetchval("SELECT campaigns_enabled FROM tenants WHERE id=$1", b) is False          # other tenant untouched
                assert (await c.post("/owner/newsletters/disable")).json()["enabled"] is False
                slug = await pool.fetchval("SELECT slug FROM tenants WHERE id=$1", a)
                await tenants.update(slug, {"campaigns_enabled": False})                                             # operator switches it off: locked
                assert (await c.post("/owner/newsletters/enable", json={"i_hold_marketing_consent": True})).status_code == 409
                assert (await c.get("/owner/newsletters")).json()["locked"] is True
                await tenants.update(slug, {"campaigns_enabled": True})                                              # operator switches it on: lifts the lock
                assert await pool.fetchval("SELECT campaigns_locked FROM tenants WHERE id=$1", a) is False
            async with _client(a, role="editor") as e:                                                               # separate block: _client swaps the user globally
                assert (await e.post("/owner/newsletters/enable", json={"i_hold_marketing_consent": True})).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_newsletter_cooldown_is_six_days_and_separate_from_campaigns():
    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            await pool.execute("UPDATE tenants SET campaigns_enabled=true WHERE id=$1", a)
            await pool.execute("INSERT INTO leads(tenant_id,name,email,message,source_key,consent_marketing,status) VALUES($1,'Ann','ann@example.com','hi','k',true,'won')", a)
            t = dict(await pool.fetchrow("SELECT * FROM tenants WHERE id=$1", a))
            nl = dict(await pool.fetchrow("INSERT INTO campaigns(tenant_id,name,channel,subject,body,filters,blocks) VALUES($1,'n','email','s','b','{\"statuses\":[\"won\"],\"older_than_days\":0,\"min_score\":0,\"max_recipients\":100}'::jsonb,'[{\"type\":\"text\",\"text\":\"x\"}]'::jsonb) RETURNING *", a))
            rc = dict(await pool.fetchrow("INSERT INTO campaigns(tenant_id,name,channel,subject,body,filters) VALUES($1,'r','email','s','b','{\"statuses\":[\"won\"],\"older_than_days\":0,\"min_score\":0,\"max_recipients\":100}'::jsonb) RETURNING *", a))

            async def sent(campaign_id, days_ago):
                await pool.execute("INSERT INTO outbox(tenant_id,channel,to_addr,subject,body,kind,campaign_id,status,created_at) "
                                   "VALUES($1,'email','ann@example.com','s','b','campaign',$2,'sent',now()-make_interval(days=>$3))", a, campaign_id, days_ago)
            aud = lambda c: campaigns.audience(t, c)
            assert len((await aud(nl))["eligible"]) == 1
            await sent(nl["id"], 7)
            assert len((await aud(nl))["eligible"]) == 1                      # 7 days ago: outside the 6-day newsletter window
            await pool.execute("DELETE FROM outbox")
            await sent(nl["id"], 3)
            a1 = await aud(nl)
            assert a1["eligible"] == [] and a1["skipped"]["cooldown"] == 1     # 3 days ago: blocked
            assert len((await aud(rc))["eligible"]) == 1                      # a recent newsletter does not block a reactivation campaign
            await pool.execute("DELETE FROM outbox")
            await sent(rc["id"], 3)
            assert len((await aud(nl))["eligible"]) == 1                      # nor the other way round
            assert (await aud(rc))["eligible"] == []                          # reactivation keeps its 30-day cooldown
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
