"""Form builder: owner defines fields, public form makes a lead; honeypot + rate limits; tenant isolated."""
import asyncio

import httpx
import pytest

from app import form_builder as forms
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")

BODY = {"name": "Contact us", "fields": [
    {"key": "name", "label": "Your name", "type": "text", "required": True},
    {"key": "email", "label": "Email", "type": "email", "required": True},
    {"key": "kind", "label": "Job type", "type": "select", "options": ["Repair", "Quote"]},
    {"key": "details", "label": "Details", "type": "textarea"},
    {"key": "ok", "label": "OK to contact me", "type": "consent"}]}


def _public():
    from app import main as app_main
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://test")


def test_form_flow():
    async def run():
        pool = await _pool()
        forms.ip_limiter.__init__(3, 60)
        forms.form_limiter.__init__(60, 3600)
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            async with _client(a) as c:
                bad = {**BODY, "fields": [BODY["fields"][0]]}
                assert (await c.post("/owner/forms", json=bad)).status_code == 400            # no email/phone field
                dup = {**BODY, "fields": BODY["fields"] + [BODY["fields"][0]]}
                assert (await c.post("/owner/forms", json=dup)).status_code == 400
                fid = (await c.post("/owner/forms", json=BODY)).json()["id"]
            async with _client(a, role="viewer") as c:
                assert (await c.post("/owner/forms", json=BODY)).status_code == 403
            async with _public() as p:
                assert (await p.get(f"/api/v1/forms/{fid}")).json()["honeypot"] == forms.HONEYPOT
                ok = {"name": "Ann", "email": "ann@example.com", "kind": "Quote", "details": "Fence", "ok": True}
                assert (await p.post(f"/api/v1/forms/{fid}/submit", json={**ok, "email": "nope"})).status_code == 422
                assert (await p.post(f"/api/v1/forms/{fid}/submit", json={**ok, "kind": "Other"})).status_code == 422
                r = await p.post(f"/api/v1/forms/{fid}/submit", json=ok)
                assert r.status_code == 200 and r.json()["ok"]
                lead = await pool.fetchrow("SELECT * FROM leads WHERE tenant_id=$1", a)
                assert lead["channel"] == "form" and lead["name"] == "Ann" and lead["email"] == "ann@example.com"
                assert lead["consent_contact"] is True and "Job type: Quote" in lead["message"]
                # honeypot: fake success, nothing stored (and it does not use up a rate-limit slot
                # that matters: it is counted, but the lead count must stay put)
                forms.ip_limiter.__init__(50, 60)
                r = await p.post(f"/api/v1/forms/{fid}/submit", json={**ok, "email": "bot@example.com", forms.HONEYPOT: "http://spam"})
                assert r.status_code == 200 and r.json()["ok"]
                assert await pool.fetchval("SELECT count(*) FROM leads WHERE tenant_id=$1", a) == 1
                forms.ip_limiter.__init__(2, 60)                                             # rate limit
                codes = [(await p.post(f"/api/v1/forms/{fid}/submit", json={**ok, "email": f"x{i}@example.com"})).status_code for i in range(4)]
                assert codes == [200, 200, 429, 429]
                assert (await p.get("/api/v1/forms/not-a-uuid")).status_code == 404
                assert "document.createElement" in (await p.get(f"/api/v1/forms/{fid}/embed.js")).text
            async with _client(a) as c:
                assert (await c.get("/owner/forms")).json()["forms"][0]["submissions"] == 3
                await c.put(f"/owner/forms/{fid}/active?active=false")
            forms.ip_limiter.__init__(50, 60)
            async with _public() as p:
                assert (await p.post(f"/api/v1/forms/{fid}/submit", json=ok)).status_code == 404   # switched off
            async with _client(b) as c:
                assert (await c.get("/owner/forms")).json()["forms"] == []
                assert (await c.delete(f"/owner/forms/{fid}")).status_code == 404
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
