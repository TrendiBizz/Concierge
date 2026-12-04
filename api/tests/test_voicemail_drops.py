"""Voicemail drops: consent/opt-out/frequency/authorisation gates, queue-only unless explicitly enabled, re-check at dial time,
machine-only playback, workflow action, tenant isolation. No real calls: the dialler is a fake."""
import asyncio

import pytest

from app import voicemail_drops as vd
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


async def _setup(pool, name="acme", pk=None):
    t = await (_tenant(name, pk) if pk else _tenant(name))
    await pool.execute("INSERT INTO tenant_channel_authorizations(tenant_id,channel,authorized,actor_id) VALUES($1,'telephone',true,gen_random_uuid()) "
                       "ON CONFLICT (tenant_id,channel) DO UPDATE SET authorized=true", t)
    await pool.execute("INSERT INTO managed_phone_setups(tenant_id,designated_number,connection,answer_mode,owner_number) "
                       "VALUES($1,'+6495550100','existing_twilio','all_calls','+64215550199')", t)
    return t


async def _lead(pool, t, key, consent=True, phone="+64211234567"):
    return str(await pool.fetchval("INSERT INTO leads(tenant_id,name,phone,message,source_key,consent_contact) VALUES($1,'Ann',$2,'hi',$3,$4) RETURNING id",
                                   t, phone, key, consent))


def test_gates_and_validation():
    async def run():
        pool = await _pool()
        try:
            a, b = await _setup(pool), await _setup(pool, "other", "pk2")
            async with _client(a) as c:
                say = (await c.post("/owner/voicemail-drops/recordings", json={"name": "Hello", "script": "We would love to quote your job."})).json()["id"]
                bad = [{"name": "x"}, {"name": "x", "script": "a", "audio_url": "https://a.test/x.mp3"},
                       {"name": "x", "audio_url": "http://a.test/x.mp3", "confirm_audio_names_business_and_opt_out": True},
                       {"name": "x", "audio_url": "https://a.test/x.mp3"}]
                for body in bad:
                    assert (await c.post("/owner/voicemail-drops/recordings", json=body)).status_code == 400
                assert (await c.post("/owner/voicemail-drops/recordings", json={"name": "Audio", "audio_url": "https://a.test/x.mp3",
                                                                                 "confirm_audio_names_business_and_opt_out": True})).status_code == 200
                ok_lead = await _lead(pool, a, "k1")
                no_consent = await _lead(pool, a, "k2", consent=False)
                opted = await _lead(pool, a, "k3", phone="+64219999999")
                await pool.execute("INSERT INTO opt_outs(tenant_id,contact) VALUES($1,'+64219999999')", a)
                post = lambda lid, rid=say: c.post("/owner/voicemail-drops", json={"lead_id": lid, "recording_id": rid})
                assert (await post(no_consent)).status_code == 409
                assert (await post(opted)).status_code == 409
                q = await post(ok_lead)
                assert q.status_code == 200 and q.json()["delivery_enabled"] is False      # queued only; nothing dials
                assert (await post(ok_lead)).status_code == 409                              # frequency cap
                assert (await post("00000000-0000-0000-0000-000000000000")).status_code == 404
                assert (await c.get("/owner/voicemail-drops")).json()["drops"][0]["status"] == "queued"
                await pool.execute("UPDATE tenant_channel_authorizations SET authorized=false WHERE tenant_id=$1", a)
                assert (await post(await _lead(pool, a, "k4", phone="+64211111111"))).status_code == 409   # telephone not authorised
            async with _client(b) as c:
                assert (await c.get("/owner/voicemail-drops")).json()["drops"] == []
                assert (await c.post("/owner/voicemail-drops", json={"lead_id": ok_lead, "recording_id": say})).status_code == 404
                assert (await c.delete(f"/owner/voicemail-drops/recordings/{say}")).status_code == 404
            async with _client(a, role="viewer") as c:
                assert (await c.post("/owner/voicemail-drops/recordings", json={"name": "x", "script": "y"})).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_delivery_off_by_default_then_rechecked_at_dial_time(monkeypatch):
    calls = []

    async def fake_place(frm, to, drop_id):
        calls.append((frm, to, drop_id))
        return "CA" + "0" * 32

    async def run():
        pool = await _pool()
        try:
            a = await _setup(pool)
            async with _client(a) as c:
                rec = (await c.post("/owner/voicemail-drops/recordings", json={"name": "Hello", "script": "Quote ready."})).json()["id"]
                l1, l2 = await _lead(pool, a, "k1"), await _lead(pool, a, "k2", phone="+64212222222")
                for lid in (l1, l2):
                    assert (await c.post("/owner/voicemail-drops", json={"lead_id": lid, "recording_id": rec})).status_code == 200
            await pool.execute("UPDATE voicemail_drops SET scheduled_for=now()-interval '1 minute'")
            assert await vd.deliver_due(fake_place) == 0 and calls == []                    # disabled: nothing dialled
            monkeypatch.setattr(vd, "delivery_ready", lambda *a, **k: True)
            monkeypatch.setattr(vd, "START_HOUR", 0)
            monkeypatch.setattr(vd, "END_HOUR", 0)
            assert await vd.deliver_due(fake_place) == 0 and calls == []                    # outside calling hours: stays queued
            assert await pool.fetchval("SELECT count(*) FROM voicemail_drops WHERE status='queued'") == 2
            monkeypatch.setattr(vd, "END_HOUR", 24)
            await pool.execute("UPDATE leads SET consent_contact=false WHERE id=$1::uuid", l2)   # withdrew consent after queueing
            assert await vd.deliver_due(fake_place) == 1
            assert calls[0][:2] == ("+6495550100", "+64211234567")
            assert await vd.deliver_due(fake_place) == 0                                     # replay places nothing twice
            rows = {r["to_number"]: (r["status"], r["reason"]) for r in await pool.fetch("SELECT * FROM voicemail_drops")}
            assert rows["+64211234567"][0] == "placed" and rows["+64212222222"] == ("skipped", "no_consent")
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_machine_only_playback(monkeypatch):
    from app import phone_relay
    rec = {"script": "Your quote is ready.", "audio_url": ""}
    human = vd.twiml_for("Acme", rec, "human")
    assert "<Hangup/>" in human and "Say" not in human and "Play" not in human
    for by in ("", "unknown", "fax"):
        assert "<Say>" not in vd.twiml_for("Acme", rec, by)
    machine = vd.twiml_for("Acme & Co", rec, "machine_end_beep")
    assert "Acme &amp; Co" in machine and "Your quote is ready." in machine and "text STOP" in machine
    assert "<Play>https://a.test/x.mp3</Play>" in vd.twiml_for("Acme", {"script": "", "audio_url": "https://a.test/x.mp3"}, "machine_end_silence")

    async def run():
        import httpx
        from app import main as app_main
        pool = await _pool()
        try:
            a = await _setup(pool)
            lid = await _lead(pool, a, "k1")
            rid = await pool.fetchval("INSERT INTO voicemail_recordings(tenant_id,name,script) VALUES($1,'h','Quote ready.') RETURNING id", a)
            ids = [str(await pool.fetchval("INSERT INTO voicemail_drops(tenant_id,lead_id,recording_id,to_number,status,scheduled_for) "
                                           "VALUES($1,$2::uuid,$3,$4,'placed',now()) RETURNING id", a, lid, rid, n)) for n in ("+64211234567", "+64211234568")]
            monkeypatch.setattr(phone_relay, "external_url", lambda p, websocket=False: "https://x.test" + p)
            monkeypatch.setattr(phone_relay, "signed", lambda url, params, sig: sig == "good")
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://test") as p:
                assert (await p.post(f"/api/v1/phone/twilio/vmdrop/{ids[0]}", data={"AnsweredBy": "machine_end_beep"})).status_code == 403
                h = await p.post(f"/api/v1/phone/twilio/vmdrop/{ids[0]}", data={"AnsweredBy": "human"}, headers={"x-twilio-signature": "good"})
                assert "<Hangup/>" in h.text and "Say" not in h.text
                m = await p.post(f"/api/v1/phone/twilio/vmdrop/{ids[1]}", data={"AnsweredBy": "machine_end_beep"}, headers={"x-twilio-signature": "good"})
                assert "Quote ready." in m.text
            st = {str(r["id"]): r["status"] for r in await pool.fetch("SELECT id,status FROM voicemail_drops")}
            assert st[ids[0]] == "skipped" and st[ids[1]] == "delivered"
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_workflow_action_queues_through_same_gates():
    async def run():
        from app import workflows
        pool = await _pool()
        try:
            a = await _setup(pool)
            await pool.execute("INSERT INTO voicemail_recordings(tenant_id,name,script) VALUES($1,'Quote ready','Your quote is ready.')", a)
            async with _client(a) as c:
                r = await c.post("/owner/workflows", json={"name": "vm", "trigger": "lead_created",
                                                          "actions": [{"type": "voicemail_drop", "text": "quote ready"}]})
                assert r.status_code == 200
            tenant = dict(await pool.fetchrow("SELECT * FROM tenants WHERE id=$1", a))
            good = {"id": await _lead(pool, a, "k1"), "name": "Ann", "phone": "+64211234567", "consent_contact": True}
            bad = {"id": await _lead(pool, a, "k2", consent=False), "name": "Bo", "phone": "+64212222222", "consent_contact": False}
            assert await workflows.run(tenant, "lead_created", good) == 1
            assert await workflows.run(tenant, "lead_created", good) == 0       # replay: no second drop
            assert await workflows.run(tenant, "lead_created", bad) == 0        # no consent: skipped quietly
            assert await pool.fetchval("SELECT count(*) FROM voicemail_drops") == 1
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
