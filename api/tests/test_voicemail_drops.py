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
        return drop_id

    async def fake_stage(*a, **k):
        return None
    monkeypatch.setattr(vd, "_stage", fake_stage)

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


def test_asterisk_dial_stage_and_machine_only_callback(monkeypatch, tmp_path):
    """Whole Asterisk path with no real call: AMI originate is captured, the PBX callback is simulated."""
    from types import SimpleNamespace
    sent = {}

    async def fake_originate(config, channel, application, data, **kw):
        sent.update(config=config, channel=channel, application=application, data=data, **kw)
    monkeypatch.setattr(vd.asterisk_ami, "originate", fake_originate)
    s = SimpleNamespace(voicemail_drops_enabled=True, ami_host="pbx", ami_user="u", ami_secret="s" * 30, ami_port=5038,
                        asterisk_channel_dial="PJSIP/<number>@concierge-reg", vmdrop_spool_dir=str(tmp_path))
    monkeypatch.setattr(vd, "get_settings", lambda: s)
    assert vd.delivery_ready()
    for off in ({"voicemail_drops_enabled": False}, {"ami_host": ""}, {"vmdrop_spool_dir": ""}):
        monkeypatch.setattr(vd, "get_settings", lambda off=off: SimpleNamespace(**{**vars(s), **off}))
        assert not vd.delivery_ready()                                           # any missing piece = nothing dials
    monkeypatch.setattr(vd, "get_settings", lambda: s)

    async def run():
        import httpx
        from app import main as app_main
        pool = await _pool()
        try:
            a = await _setup(pool)
            lid = await _lead(pool, a, "k1")
            rid = await pool.fetchval("INSERT INTO voicemail_recordings(tenant_id,name,script) VALUES($1,'h','Quote ready.') RETURNING id", a)
            ids = [str(await pool.fetchval("INSERT INTO voicemail_drops(tenant_id,lead_id,recording_id,to_number,status,scheduled_for) "
                                           "VALUES($1,$2::uuid,$3,$4,'queued',now()) RETURNING id", a, lid, rid, n)) for n in ("+64211234567", "+64211234568")]
            monkeypatch.setattr(vd, "START_HOUR", 0)
            monkeypatch.setattr(vd, "END_HOUR", 24)
            assert await vd.deliver_due(limit=1) == 1
            first = ids[0] if sent["variables"]["DROP_ID"] == ids[0] else ids[1]
            other = ids[1] if first == ids[0] else ids[0]
            assert sent["channel"] == "PJSIP/" + ("64211234567" if first == ids[0] else "64211234568") + "@concierge-reg"
            assert (sent["application"], sent["data"]) == ("Goto", "concierge-vmdrop,s,1") and sent["caller_id"] == "+6495550100"
            assert sent["variables"]["VMSIG"] == vd.drop_sig(first)
            txt = (tmp_path / f"{first}.txt").read_text()
            assert "Quote ready." in txt and "text STOP" in txt and "message from" in txt   # business named + opt-out added
            await pool.execute("UPDATE voicemail_drops SET status='placed' WHERE id=$1::uuid", other)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://test") as p:
                url = lambda i: f"/api/v1/phone/asterisk/vmdrop/{i}/result"
                assert (await p.post(url(first), data={"answered_by": "MACHINE", "sig": "bad"})).status_code == 403
                assert (await p.post(url(first), data={"answered_by": "MACHINE", "sig": vd.drop_sig(other)})).status_code == 403   # sig is per drop
                assert (await p.post(url(first), data={"answered_by": "HUMAN", "sig": vd.drop_sig(first)})).json() == {"ok": True}
                assert (await p.post(url(first), data={"answered_by": "MACHINE", "sig": vd.drop_sig(first)})).json() == {"ok": False}   # no second report
                assert (await p.post(url(other), data={"answered_by": "MACHINE", "sig": vd.drop_sig(other)})).json() == {"ok": True}
            st = {str(r["id"]): r["status"] for r in await pool.fetch("SELECT id,status FROM voicemail_drops")}
            assert st[first] == "skipped" and st[other] == "delivered"          # a human never gets the message
            await pool.execute("UPDATE voicemail_drops SET status='placed', placed_at=now()-interval '20 minutes' WHERE id=$1::uuid", first)
            await vd.deliver_due()
            assert await pool.fetchval("SELECT reason FROM voicemail_drops WHERE id=$1::uuid", first) == "no_answer"
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_dialplan_context_machine_only():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("render_routes", Path(__file__).resolve().parents[2] / "scripts/asterisk/render_routes.py")
    rr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rr)
    trunk = {"server": "sip.example.net", "port": 5060, "username": "6495550101", "password": "password12"}
    rows = [{"tenant": "acme", "number": "+6495550100", "port": 9001}]
    off, _ = rr.render(rows, "bridge", trunk=trunk)
    assert "concierge-vmdrop" not in off                                         # off unless asked for
    on, _ = rr.render(rows, "bridge", trunk=trunk, vmdrop_dir="/var/spool/concierge-vmdrop", vmdrop_callback="http://api:8000/api/v1/phone/asterisk/vmdrop")
    ctx = on.split("[concierge-vmdrop]")[1].split("\n[")[0]
    assert "AMD(" in ctx and 'GotoIf($["${AMDSTATUS}"="MACHINE"]?machine)' in ctx
    before_machine = ctx.split("(machine)")[0]
    assert "Playback" not in before_machine and "Hangup()" in before_machine     # human/unsure path hangs up before any audio
    assert ctx.index("Playback") > ctx.index("(machine)") and "http://api:8000/api/v1/phone/asterisk/vmdrop/${DROP_ID}/result" in ctx
    good = {"vmdrop_dir": "/var/spool/v", "vmdrop_callback": "http://api:8000/x"}
    for bad in ({"vmdrop_dir": "/x;rm"}, {"vmdrop_callback": "http://a b"}, {"vmdrop_callback": None}, {"vmdrop_dir": None}):
        with pytest.raises(ValueError):
            rr.render(rows, "bridge", trunk=trunk, **{**good, **bad})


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
