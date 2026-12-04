"""Caller ID capture on every call path, real DB, no real calls, texts or purchases.

Rows: Twilio inbound, Asterisk/PBX bridge, voicemail spool. Columns: a real number in each form, a repeat caller,
a caller who never speaks, and withheld IDs (must still log the call, never invent a number)."""
import asyncio
import hashlib
import types

import pytest

from app import asterisk_ami, asterisk_bridge, caller_id, channel_authorization, phone_relay
from app import voicemail_fallback as vf, voicemail_text
from tests.test_crm_owner_tools import DSN, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")

TO = "+6495550001"
WITHHELD = ["anonymous", "Anonymous", "private", "Unknown", "restricted", "<unknown>", "", "   ", "s",
            "+266696687", "266696687", "+86282452253525", "+7378742833", "+2562533", "+8656696"]


def test_clean_reads_every_form_and_never_invents():
    for raw, want in [("+64215551234", "+64215551234"), ("0215551234", "+64215551234"), ("021 555 1234", "+64215551234"),
                      ("(021) 555-1234", "+64215551234"), ("64215551234", "+64215551234"), ("+14155552671", "+14155552671")]:
        assert caller_id.clean(raw, "64") == want, raw
    for raw in WITHHELD + [None, "12345", "0000000000", "+0"]:
        assert caller_id.clean(raw, "64") == "", raw
    assert caller_id.clean("0215551234", "") == "0215551234"       # country unknown: keep the real digits as sent
    assert caller_id.clean("+266696687", "") == ""


async def _setup(monkeypatch, cc="64"):
    pool = await _pool()
    a = await _tenant("acme")
    await pool.execute("UPDATE tenants SET phone_enabled=true, default_country_code=$2, notify_email='boss@acme.test' WHERE id=$1", a, cc)
    await pool.execute("INSERT INTO phone_numbers(e164,tenant_id,enabled) VALUES($1,$2,true)", TO, a)

    async def yes(*_a, **_k):
        return True
    monkeypatch.setattr(channel_authorization, "is_authorized", yes)
    monkeypatch.setattr(phone_relay, "configured", lambda: True)
    return pool, a


async def _call(i, frm):
    await phone_relay.register_inbound({"CallSid": "CA" + f"{i:032x}", "To": TO, "From": frm})


def _key(sid):
    return hashlib.sha256(sid.encode()).hexdigest()


async def _lead_view(pool, a, i):
    sid = "CA" + f"{i:032x}"
    return await pool.fetchrow(
        "SELECT l.id, l.phone, l.case_id, c.from_number FROM leads l JOIN phone_calls c ON c.call_sid=$2 "
        "WHERE l.tenant_id=$1 AND l.source_key=$3", a, sid, _key(sid))


def test_twilio_inbound_caller_id(monkeypatch):
    async def run():
        pool, a = await _setup(monkeypatch)
        try:
            # 1. real caller: lead, call row and contact (case) all carry the same E.164 number, with owner work queued
            await _call(1, "+64215551234")
            v = await _lead_view(pool, a, 1)
            assert v["phone"] == "+64215551234" and v["from_number"] == "+64215551234" and v["case_id"]
            assert await pool.fetchval("SELECT primary_phone FROM customer_cases WHERE id=$1", v["case_id"]) == "+64215551234"
            assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1", a) >= 1       # caller never spoke: still a to-do
            assert await pool.fetchval("SELECT count(*) FROM outbox WHERE tenant_id=$1 AND kind='owner_alert'", a) >= 1
            # 2. the same person again (another call, national form) is the SAME contact
            await _call(2, "+64215551234")
            v2 = await _lead_view(pool, a, 2)
            assert v2["case_id"] == v["case_id"]
            assert await pool.fetchval("SELECT count(*) FROM customer_cases WHERE tenant_id=$1", a) == 1
            # 3. withheld forms: logged as an enquiry, no number invented, no shared contact for strangers
            for n, raw in enumerate(WITHHELD, start=10):
                await _call(n, raw)
                v = await _lead_view(pool, a, n)
                assert v is not None, f"call with caller ID {raw!r} was not logged"
                assert v["phone"] == "" and v["from_number"] == "" and v["case_id"] is None, raw
                assert await pool.fetchval("SELECT count(*) FROM tasks WHERE lead_id=$1", v["id"]) >= 1, raw
            assert await pool.fetchval("SELECT count(*) FROM customer_cases WHERE tenant_id=$1", a) == 1
            assert await pool.fetchval("SELECT count(*) FROM leads WHERE tenant_id=$1", a) == 2 + len(WITHHELD)
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_pbx_bridge_caller_id(monkeypatch):
    async def run():
        pool, a = await _setup(monkeypatch)
        try:
            sent = {}
            real = asterisk_bridge.get_settings()

            class Cfg:
                ami_host, ami_user, ami_secret, voice_recording_enabled = "h", "u", "s", False

                def __getattr__(self, name):
                    return getattr(real, name)
            monkeypatch.setattr(asterisk_bridge, "get_settings", lambda: Cfg())
            monkeypatch.setattr(asterisk_bridge, "phone_voice_ready", lambda cfg: True)
            monkeypatch.setattr(asterisk_ami, "from_settings", lambda s: None)

            async def channels(_cfg):
                return [{"Uniqueid": "other", "Channel": "PJSIP/x-1", "CallerIDNum": "0999999999"},
                        {"Uniqueid": sent["uuid"], "Channel": "PJSIP/trunk-0001", "CallerIDNum": sent["id"]}]
            monkeypatch.setattr(asterisk_ami, "channels", channels)
            route = types.SimpleNamespace(tenant="acme", number=TO)
            monkeypatch.setattr(asterisk_bridge.voice, "build_session", lambda t, website=True: {"tools": []})

            async def sms_off(_t):
                return False
            monkeypatch.setattr(asterisk_bridge, "sms_copy_available", sms_off)
            monkeypatch.setattr(asterisk_bridge, "phone_instructions", lambda *a, **k: "")
            monkeypatch.setattr(asterisk_bridge, "build_system_prompt", lambda *a, **k: "")

            async def call(n, cid):
                sent["uuid"], sent["id"] = f"00000000-0000-0000-0000-{n:012x}", cid
                await asterisk_bridge.prepare(route, f"call:{sent['uuid']}")
                sid = f"call:{sent['uuid']}"
                return await pool.fetchrow(
                    "SELECT c.from_number, l.phone, l.case_id FROM phone_calls c JOIN leads l ON l.source_key=$2 "
                    "WHERE c.call_sid=$1", sid, _key(sid))
            # national form from the carrier -> normalised on the call, the lead and the contact
            r1 = await call(1, "0215551234")
            assert r1["from_number"] == "+64215551234" and r1["phone"] == "+64215551234" and r1["case_id"]
            assert await pool.fetchval("SELECT primary_phone FROM customer_cases WHERE id=$1", r1["case_id"]) == "+64215551234"
            r2 = await call(2, "+64 21 555 1234")                           # repeat caller, other form: same contact
            assert r2["case_id"] == r1["case_id"]
            for n, raw in enumerate(WITHHELD, start=10):
                r = await call(n, raw)
                assert r is not None and r["from_number"] == "" and r["phone"] == "" and r["case_id"] is None, raw
            assert await pool.fetchval("SELECT count(*) FROM customer_cases WHERE tenant_id=$1", a) == 1
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_voicemail_spool_caller_id(tmp_path, monkeypatch):
    async def run():
        pool, a = await _setup(monkeypatch)
        try:
            async def silent(_wav):
                return ""
            monkeypatch.setattr(voicemail_text, "transcribe", silent)
            tenant = dict(await pool.fetchrow("SELECT * FROM tenants WHERE id=$1", a))

            async def leave(n, digits):
                f = tmp_path / f"acme__aaaaaaaa-{n:04x}__{digits}.wav"
                f.write_bytes(b"\0" * 9000)
                parts = vf.parse_name(f.name)
                assert parts, f.name
                await vf._process(f, tenant, parts)
                sid = f"vm:aaaaaaaa-{n:04x}"
                return await pool.fetchrow(
                    "SELECT c.from_number, l.phone, l.case_id FROM phone_calls c JOIN leads l ON l.source_key=$2 "
                    "WHERE c.call_sid=$1", sid, _key(sid))
            for n, digits in enumerate(["0215551234", "64215551234"], start=1):          # 0 form and country-code form
                r = await leave(n, digits)
                assert r["from_number"] == "+64215551234" and r["phone"] == "+64215551234" and r["case_id"], digits
            assert await pool.fetchval("SELECT count(DISTINCT case_id) FROM leads WHERE tenant_id=$1", a) == 1
            # PBX stripped everything (anonymous / private): still a logged enquiry and an owner alert, no number
            for n, digits in enumerate(["", "266696687", "7378742833"], start=5):
                r = await leave(n, digits)
                assert r is not None and r["from_number"] == "" and r["phone"] == "" and r["case_id"] is None, digits
            assert await pool.fetchval("SELECT count(*) FROM outbox WHERE tenant_id=$1 AND kind='owner_alert' AND body LIKE '%number withheld%'", a) >= 3
            assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1", a) >= 5
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
