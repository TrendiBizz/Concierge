"""Workflows v2: more triggers (booked/cancelled/no-show/missed call/quote accepted/tag added), add_tag action,
tag condition, AI draft (never saves), tenant isolation, no tag loops."""
import asyncio
from types import SimpleNamespace

import pytest

from app import llm, workflows
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")

TASK = {"type": "task", "text": "Follow up {first_name}"}


async def _wf(c, trigger, actions=None, **extra):
    r = await c.post("/owner/workflows", json={"name": trigger, "trigger": trigger, "actions": actions or [TASK], **extra})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_new_triggers_and_validation():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            async with _client(a) as c:
                for t in workflows.TRIGGERS:
                    await c.delete(f"/owner/workflows/{await _wf(c, t)}")
                assert (await c.post("/owner/workflows", json={"name": "x", "trigger": "nope", "actions": [TASK]})).status_code == 422
                assert (await c.post("/owner/workflows", json={"name": "x", "trigger": "lead_created", "tag": "vip", "actions": [TASK]})).status_code == 400
                for t in ("appointment_booked", "appointment_cancelled", "appointment_no_show", "missed_call", "quote_accepted"):
                    await _wf(c, t)
            tenant = dict(await pool.fetchrow("SELECT * FROM tenants WHERE id=$1", a))
            appt = {"id": await pool.fetchval(
                "INSERT INTO appointments(tenant_id,starts_at,ends_at,name) VALUES($1,now(),now(),'Ann Lee') RETURNING id", a),
                "name": "Ann Lee", "phone": "", "email": "", "consent_contact": False}
            for t in ("appointment_booked", "appointment_cancelled", "appointment_no_show"):
                assert await workflows.run(tenant, t, appt) == 1
                assert await workflows.run(tenant, t, appt) == 0        # replay never doubles
            lead = {"id": await pool.fetchval("INSERT INTO leads(tenant_id,name,message,source_key) VALUES($1,'Ann','hi','m1') RETURNING id", a),
                    "name": "Ann", "phone": "", "email": "", "consent_contact": False}
            assert await workflows.run(tenant, "missed_call", lead) == 1
            assert await workflows.run(tenant, "lead_created", lead) == 0    # a missed-call workflow is not a lead_created one
            assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1 AND source='workflow'", a) == 4
            tb = dict(await pool.fetchrow("SELECT * FROM tenants WHERE id=$1", b))
            assert await workflows.run(tb, "missed_call", lead) == 0         # other tenant has none
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_cancel_trigger_through_real_status_path():
    """The real automation hook: a cancelled booking runs its workflow AFTER outbox cancel, so its own SMS survives."""
    async def run():
        from app import automation
        pool = await _pool()
        try:
            a = await _tenant("acme")
            await pool.execute("UPDATE tenants SET sms_enabled=true WHERE id=$1", a)
            async with _client(a) as c:
                await _wf(c, "appointment_cancelled", [{"type": "sms", "text": "Sorry to miss you {first_name}", "delay_minutes": 10}])
            tenant = dict(await pool.fetchrow("SELECT * FROM tenants WHERE id=$1", a))
            appt = dict(await pool.fetchrow(
                "INSERT INTO appointments(tenant_id,starts_at,ends_at,name,phone,consent_contact,status) "
                "VALUES($1,now(),now(),'Ann Lee','021 555 0100',true,'cancelled') RETURNING *", a))
            await automation.on_appointment_status(tenant, appt, "cancelled")
            rows = await pool.fetch("SELECT body,status FROM outbox WHERE tenant_id=$1 AND kind='workflow'", a)
            assert len(rows) == 1 and "Sorry to miss you Ann" in rows[0]["body"] and rows[0]["status"] != "cancelled"
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_tag_added_condition_add_tag_and_no_loop():
    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            async with _client(a) as c:
                await _wf(c, "tag_added", [{"type": "add_tag", "text": "Nurture"}, TASK], tag="VIP")
                case = await pool.fetchval(
                    "INSERT INTO customer_cases(tenant_id,case_key,display_name,primary_phone) VALUES($1,'p:+64215550100','Ann Lee','+64215550100') RETURNING id", a)
                assert (await c.post(f"/owner/contacts/{case}/tags", json={"tag": "other"})).status_code == 201
                assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1", a) == 0       # wrong tag: nothing
                assert (await c.post(f"/owner/contacts/{case}/tags", json={"tag": "vip"})).status_code == 201
                assert sorted(r["tag"] for r in await pool.fetch("SELECT tag FROM contact_tags WHERE case_id=$1", case)) == ["nurture", "other", "vip"]
                assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1 AND title='Follow up Ann'", a) == 1
                await c.post(f"/owner/contacts/{case}/tags", json={"tag": "vip"})                          # same tag again: not new, no re-run
                assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1", a) == 1
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_quote_accepted_subject():
    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            await pool.execute("UPDATE tenants SET sms_enabled=true WHERE id=$1", a)
            async with _client(a) as c:
                await _wf(c, "quote_accepted", [{"type": "sms", "text": "Thanks {first_name}, see you soon"}, TASK])
            tenant = dict(await pool.fetchrow("SELECT * FROM tenants WHERE id=$1", a))
            lid = await pool.fetchval("INSERT INTO leads(tenant_id,name,phone,message,source_key,consent_contact) VALUES($1,'Ann Lee','021 555 0100','hi','q1',true) RETURNING id", a)
            quote = {"id": lid, "lead_id": lid, "contact": {}}                                             # id only used for dedupe
            assert await workflows.fire_quote_accepted(tenant, quote) == 2
            assert await workflows.fire_quote_accepted(tenant, quote) == 0
            assert "Thanks Ann" in await pool.fetchval("SELECT body FROM outbox WHERE tenant_id=$1 AND kind='workflow'", a)
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_ai_draft_never_saves(monkeypatch):
    good = ('Sure: {"name":"VIP thanks","trigger":"quote_accepted","actions":'
            '[{"type":"sms","text":"Thanks {first_name}!","delay_minutes":5}]} ok')
    reply = {"v": good}

    async def fake(messages, **kw):
        return SimpleNamespace(content=reply["v"])
    monkeypatch.setattr(llm, "complete", fake)

    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            async with _client(a) as c:
                r = await c.post("/owner/workflows/draft", json={"description": "thank customers when they accept a quote"})
                assert r.status_code == 200 and r.json()["draft"]["trigger"] == "quote_accepted"
                reply["v"] = '{"name":"x","trigger":"launch_rockets","actions":[]}'
                assert (await c.post("/owner/workflows/draft", json={"description": "do something odd please"})).status_code == 502
                reply["v"] = "no json at all"
                assert (await c.post("/owner/workflows/draft", json={"description": "do something odd please"})).status_code == 502
                assert (await c.post("/owner/workflows/draft", json={"description": "hi"})).status_code == 422
            assert await pool.fetchval("SELECT count(*) FROM workflows WHERE tenant_id=$1", a) == 0
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
