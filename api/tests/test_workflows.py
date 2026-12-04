"""Workflows: consent-gated, outbox-only, deduped per (workflow, subject, step), conditioned, tenant isolated."""
import asyncio

import pytest

from app import workflows
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")

BODY = {"name": "Thanks", "trigger": "lead_created", "actions": [
    {"type": "sms", "text": "Hi {first_name}, {business} got your message.", "delay_minutes": 5},
    {"type": "email", "text": "Thanks {first_name}", "subject": "Hello"},
    {"type": "task", "text": "Call {first_name}", "delay_minutes": 60}]}


def test_workflow_flow():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            await pool.execute("UPDATE tenants SET sms_enabled=true WHERE id=$1", a)
            async with _client(a) as c:
                assert (await c.post("/owner/workflows", json={**BODY, "trigger": "x"})).status_code == 422
                assert (await c.post("/owner/workflows", json={**BODY, "actions": []})).status_code == 422
                assert (await c.post("/owner/workflows", json={**BODY, "trigger": "appointment_completed", "score_labels": ["hot"]})).status_code == 400
                wid = (await c.post("/owner/workflows", json=BODY)).json()["id"]
            tenant = dict(await pool.fetchrow("SELECT * FROM tenants WHERE id=$1", a))
            lead = lambda consent, label="warm": {"id": None, "name": "Ann Smith", "phone": "021 555 0100", "email": "ann@example.com",
                                                   "consent_contact": consent, "score_label": label}
            lid = await pool.fetchval("INSERT INTO leads(tenant_id,name,message,source_key) VALUES($1,'Ann','hi','k1') RETURNING id", a)
            l1 = {**lead(True), "id": lid}
            assert await workflows.run(tenant, "lead_created", l1) == 3
            assert await workflows.run(tenant, "lead_created", l1) == 0                      # replay: nothing doubled
            rows = await pool.fetch("SELECT channel,body FROM outbox WHERE tenant_id=$1 ORDER BY channel", a)
            assert [r["channel"] for r in rows] == ["email", "sms"]
            assert "Hi Ann, Acme got your message." in [r["body"] for r in rows if r["channel"] == "sms"][0]
            assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1 AND title='Call Ann'", a) == 1
            lid2 = await pool.fetchval("INSERT INTO leads(tenant_id,name,message,source_key) VALUES($1,'Bo','hi','k2') RETURNING id", a)
            assert await workflows.run(tenant, "lead_created", {**lead(False), "id": lid2}) == 1   # no consent: task only, no sms/email
            assert await pool.fetchval("SELECT count(*) FROM outbox WHERE tenant_id=$1", a) == 2
            async with _client(a) as c:                                                      # condition: hot only
                await c.put(f"/owner/workflows/{wid}/active?active=false")
                hot = (await c.post("/owner/workflows", json={**BODY, "score_labels": ["hot"], "actions": [BODY["actions"][2]]})).json()["id"]
            lid3 = await pool.fetchval("INSERT INTO leads(tenant_id,name,message,source_key) VALUES($1,'Cy','hi','k3') RETURNING id", a)
            assert await workflows.run(tenant, "lead_created", {**lead(True, "cold"), "id": lid3}) == 0
            assert await workflows.run(tenant, "lead_created", {**lead(True, "hot"), "id": lid3}) == 1
            async with _client(b) as c:
                assert (await c.get("/owner/workflows")).json()["workflows"] == []
                assert (await c.delete(f"/owner/workflows/{hot}")).status_code == 404
            async with _client(a, role="viewer") as c:
                assert (await c.post("/owner/workflows", json=BODY)).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
