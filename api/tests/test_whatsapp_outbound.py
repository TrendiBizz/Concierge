"""WhatsApp outbound templates: opt-in required, opt-outs and STOP honoured, template-only, frequency cap, re-check at send time,
Meta payload shape, workflow action, tenant isolation. The Graph API is a fake: nothing is sent to Meta."""
import asyncio

import pytest

from app import crypto_vault, meta_inbound, whatsapp_outbound as wo
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


async def _connect(pool, t):
    await pool.execute("INSERT INTO tenant_meta_channels(tenant_id,channel,external_id,waba_id,access_token_enc) VALUES($1,'whatsapp',$2,'waba1',$3)",
                       t, "pn" + str(t)[:6], crypto_vault.encrypt_text("tok", aad=f"meta:{t}:whatsapp"))


async def _lead(pool, t, key, phone="+64211234567", consent=True):
    return str(await pool.fetchval("INSERT INTO leads(tenant_id,name,phone,message,source_key,consent_whatsapp) VALUES($1,'Ann',$2,'hi',$3,$4) RETURNING id", t, phone, key, consent))


def test_gates_consent_and_stop(monkeypatch):
    monkeypatch.setattr(meta_inbound, "is_enabled", lambda: True)

    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            await _connect(pool, a)
            async with _client(a) as c:
                ok, no = await _lead(pool, a, "k1"), await _lead(pool, a, "k2", "+64212222222", consent=False)
                send = lambda lid, **kw: c.post("/owner/whatsapp/send", json={"lead_id": lid, "template_name": "quote_ready", "variables": ["Ann"], **kw})
                assert (await send(no)).status_code == 409                                       # no WhatsApp opt-in
                assert (await c.put(f"/owner/whatsapp/consent/{no}", json={"consent": True})).status_code == 400      # basis required
                assert (await c.put(f"/owner/whatsapp/consent/{no}", json={"consent": True, "basis": "Ticked WhatsApp box on web form"})).status_code == 200
                assert (await send(no)).status_code == 200
                assert (await send(ok, template_name="Bad Name")).status_code == 400
                assert (await send(ok, variables=[""])).status_code == 400
                assert (await send(ok, variables=["x\ny"])).status_code == 200                        # newline squashed, not rejected
                for _ in range(2):
                    await send(ok)
                assert (await send(ok)).status_code == 409                                           # 3 per week cap
                assert (await c.post("/owner/whatsapp/send", json={"lead_id": "00000000-0000-0000-0000-000000000000", "template_name": "t"})).status_code == 404
                await pool.execute("INSERT INTO opt_outs(tenant_id,contact) VALUES($1,'+64212222222')", a)
                assert (await send(no)).status_code == 409                                           # opted out
                # WhatsApp STOP withdraws consent + cancels queued sends
                assert await wo.handle_stop(a, "64211234567") == 1
                assert await pool.fetchval("SELECT consent_whatsapp FROM leads WHERE id=$1::uuid", ok) is False
                assert await pool.fetchval("SELECT count(*) FROM whatsapp_outbound WHERE to_number='64211234567' AND status='queued'") == 0
                assert (await send(ok)).status_code == 409
            async with _client(b) as c:
                assert (await c.get("/owner/whatsapp")).json()["messages"] == []
                assert (await c.post("/owner/whatsapp/send", json={"lead_id": ok, "template_name": "t"})).status_code == 404
            async with _client(a, role="viewer") as c:
                assert (await c.post("/owner/whatsapp/send", json={"lead_id": ok, "template_name": "t"})).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_delivery_payload_and_recheck(monkeypatch):
    monkeypatch.setattr(meta_inbound, "is_enabled", lambda: True)
    calls = []

    async def graph(method, path, **kw):
        calls.append((method, path, kw))
        return 200, {"messages": [{"id": "wamid.1"}]}

    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            await _connect(pool, a)
            l1, l2 = await _lead(pool, a, "k1"), await _lead(pool, a, "k2", "+64212222222")
            async with _client(a) as c:
                for lid in (l1, l2):
                    assert (await c.post("/owner/whatsapp/send", json={"lead_id": lid, "template_name": "quote_ready", "language": "en", "variables": ["Ann", "Tuesday"]})).status_code == 200
            await pool.execute("UPDATE whatsapp_outbound SET send_at=now()-interval '1 minute'")
            monkeypatch.setattr(wo, "START_HOUR", 0)
            monkeypatch.setattr(wo, "END_HOUR", 0)
            assert await wo.deliver_due(graph) == 0 and calls == []                                 # outside hours: waits
            monkeypatch.setattr(wo, "END_HOUR", 24)
            await pool.execute("UPDATE leads SET consent_whatsapp=false WHERE id=$1::uuid", l2)     # withdrew after queueing
            assert await wo.deliver_due(graph) == 1
            method, path, kw = calls[0]
            assert method == "POST" and path.endswith("/messages") and kw["token"] == "tok"
            body = kw["json_body"]
            assert body["type"] == "template" and body["to"] == "64211234567" and body["template"]["name"] == "quote_ready"
            assert body["template"]["components"][0]["parameters"] == [{"type": "text", "text": "Ann"}, {"type": "text", "text": "Tuesday"}]
            assert await wo.deliver_due(graph) == 0                                                  # replay sends nothing twice
            st = {r["to_number"]: (r["status"], r["reason"]) for r in await pool.fetch("SELECT * FROM whatsapp_outbound")}
            assert st["64211234567"][0] == "sent" and st["64212222222"] == ("skipped", "no_whatsapp_consent")
            assert await pool.fetchval("SELECT count(*) FROM meta_inbound_messages WHERE direction='out' AND template_name='quote_ready'") == 1
            # Meta rejecting a message marks it failed with Meta's reason, not sent
            async with _client(a) as c:
                l3 = await _lead(pool, a, "k3", "+64213333333")
                await c.post("/owner/whatsapp/send", json={"lead_id": l3, "template_name": "quote_ready"})
            await pool.execute("UPDATE whatsapp_outbound SET send_at=now()-interval '1 minute' WHERE status='queued'")

            async def reject(method, path, **kw):
                return 400, {"error": {"message": "Template not approved"}}
            assert await wo.deliver_due(reject) == 0
            assert await pool.fetchval("SELECT reason FROM whatsapp_outbound WHERE to_number='64213333333'") == "Template not approved"
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_workflow_action_uses_same_gates(monkeypatch):
    monkeypatch.setattr(meta_inbound, "is_enabled", lambda: True)

    async def run():
        from app import workflows
        pool = await _pool()
        try:
            a = await _tenant("acme")
            async with _client(a) as c:
                assert (await c.post("/owner/workflows", json={"name": "wa", "trigger": "lead_created",
                                                              "actions": [{"type": "whatsapp", "text": "welcome|Ann"}]})).status_code == 200
            tenant = dict(await pool.fetchrow("SELECT * FROM tenants WHERE id=$1", a))
            good = {"id": await _lead(pool, a, "k1"), "name": "Ann"}
            bad = {"id": await _lead(pool, a, "k2", "+64212222222", consent=False), "name": "Bo"}
            assert await workflows.run(tenant, "lead_created", good) == 1
            assert await workflows.run(tenant, "lead_created", good) == 0       # replay: not queued twice
            assert await workflows.run(tenant, "lead_created", bad) == 0        # no opt-in: skipped quietly
            assert await pool.fetchval("SELECT count(*) FROM whatsapp_outbound") == 1
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_stop_reply_through_the_real_webhook(monkeypatch):
    import hashlib
    import hmac
    import httpx
    from app import main as app_main
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "meta_messaging_enabled", True, raising=False)
    monkeypatch.setattr(get_settings(), "meta_app_secret", "testsecret", raising=False)
    monkeypatch.setattr(get_settings(), "meta_webhook_verify_token", "verifytoken", raising=False)

    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            await _connect(pool, a)
            ext = await pool.fetchval("SELECT external_id FROM tenant_meta_channels WHERE tenant_id=$1", a)
            lid = await _lead(pool, a, "k1")
            sent = lambda text, mid: __import__("json").dumps({"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {
                "metadata": {"phone_number_id": ext}, "contacts": [{"wa_id": "64211234567", "profile": {"name": "Ann"}}],
                "messages": [{"from": "64211234567", "id": mid, "text": {"body": text}}]}}]}]}).encode()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://test") as c:
                async def post(payload):
                    sig = "sha256=" + hmac.new(b"testsecret", payload, hashlib.sha256).hexdigest()
                    return await c.post("/webhooks/meta/messaging", content=payload, headers={"x-hub-signature-256": sig})
                assert (await post(sent("Thanks, sounds good", "m1"))).status_code == 200
                assert await pool.fetchval("SELECT consent_whatsapp FROM leads WHERE id=$1::uuid", lid) is True      # ordinary reply changes nothing
                assert (await post(sent("STOP", "m2"))).status_code == 200
            assert await pool.fetchval("SELECT consent_whatsapp FROM leads WHERE id=$1::uuid", lid) is False
            assert await pool.fetchval("SELECT count(*) FROM opt_outs WHERE tenant_id=$1", a) == 1
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
