"""Every inbound call leaves a record, whatever the hour and whatever is broken. Real Postgres, no real calls.

The clock is moved inside the database (a now() that shadows the built-in one), so "after hours" and
"public holiday" are what the running queries really see.
"""
import asyncio
import os
import time
import wave
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import asyncpg
import pytest

from app import (asterisk_ami, asterisk_bridge as bridge, call_control, channel_authorization, db, licensing, missed_calls,
                 owner_notifications, phone_relay, portability, voicemail_fallback as vf, voicemail_text)
from test_owner_alert_postgres import _dsn, _true, dbname  # noqa: F401 - dbname is a fixture

NZ = ZoneInfo("Pacific/Auckland")
LINE = "+6495550001"
CALLER = "+64215551234"
ROUTE = bridge.Route("acme", LINE, 9510)
UUID = "00000000-0000-4000-8000-{:012x}"

MOMENTS = {
    "weekday 10am": datetime(2026, 12, 23, 10, 0, tzinfo=NZ),
    "weeknight 11pm": datetime(2026, 12, 22, 23, 0, tzinfo=NZ),
    "Sunday 3am": datetime(2026, 12, 20, 3, 0, tzinfo=NZ),
    "Christmas Day": datetime(2026, 12, 25, 11, 0, tzinfo=NZ),
    "Boxing Day observed": datetime(2026, 12, 28, 11, 0, tzinfo=NZ),
    "New Year's midnight": datetime(2027, 1, 1, 0, 0, tzinfo=NZ),
    "Waitangi Day": datetime(2027, 2, 6, 14, 0, tzinfo=NZ),
}


async def _shift_clock(dbname, at):
    """Make now(), in queries and in column defaults, mean ``at`` (or the real time when it is None)."""
    c = await asyncpg.connect(_dsn(dbname))
    try:
        if not await c.fetchval("SELECT to_regnamespace('clock')"):
            await c.execute("""CREATE SCHEMA clock; CREATE TABLE clock.at(t timestamptz);
                CREATE FUNCTION clock.now() RETURNS timestamptz LANGUAGE sql STABLE
                AS $$ SELECT coalesce((SELECT t FROM clock.at), pg_catalog.now()) $$""")
            for r in await c.fetch("SELECT table_name, column_name, column_default FROM information_schema.columns "
                                   "WHERE table_schema='public' AND column_default LIKE '%now()%'"):
                default = r["column_default"].replace("now()", "clock.now()")
                await c.execute(f'ALTER TABLE "{r["table_name"]}" ALTER COLUMN "{r["column_name"]}" SET DEFAULT {default}')
        await c.execute("DELETE FROM clock.at")
        if at:
            await c.execute("INSERT INTO clock.at VALUES($1)", at)
    finally:
        await c.close()


def scenario(dbname, monkeypatch, body, at=None):
    async def go():
        await _shift_clock(dbname, at)
        pool = await asyncpg.create_pool(_dsn(dbname), min_size=1, max_size=4,
                                         server_settings={"search_path": "clock, public, pg_catalog"})
        try:
            await pool.execute("TRUNCATE outbox, leads, conversations, tenants CASCADE")
            # licence_allowed checks statement_timestamp(), independent of the simulated call date.
            tenant = dict(await pool.fetchrow(
                "INSERT INTO tenants(slug,name,public_key,notify_email,phone_enabled,default_country_code,missed_call_textback,licence_until) "
                "VALUES('acme','Acme','pk','owner@example.co.nz',true,'64',false,statement_timestamp()+interval '168 hours') RETURNING *"))
            await pool.execute("INSERT INTO phone_numbers(e164,tenant_id,enabled) VALUES($1,$2,true)", LINE, tenant["id"])
            monkeypatch.setattr(db, "pool", lambda: pool)
            monkeypatch.setattr(channel_authorization, "is_authorized", _true)
            monkeypatch.setattr(owner_notifications, "spawn_push", lambda *a: None)
            monkeypatch.setattr(portability, "emit", _true)
            monkeypatch.setattr(licensing, "require", _true)
            monkeypatch.setattr(bridge, "phone_voice_ready", lambda cfg: True)
            monkeypatch.setattr(bridge, "_summarise_alert", _true)
            monkeypatch.setattr(phone_relay, "configured", lambda: True)

            async def number(*a):
                return CALLER
            monkeypatch.setattr(bridge, "caller_number", number)
            await body(pool, tenant)
        finally:
            await pool.close()
    asyncio.run(go())


async def saved(pool, sid):
    """The call row, its enquiry and the owner's alert, as the owner would find them."""
    call = await pool.fetchrow("SELECT * FROM phone_calls WHERE call_sid=$1", sid)
    lead = await pool.fetchrow("SELECT l.* FROM leads l JOIN conversations c ON c.id=l.conversation_id WHERE c.session_id=$1", sid)
    alerts = await pool.fetch("SELECT * FROM outbox WHERE kind='owner_alert' AND lead_id=$1", lead["id"]) if lead else []
    return call, lead, alerts


@pytest.mark.parametrize("moment", MOMENTS)
@pytest.mark.parametrize("words", [True, False])
def test_an_answered_call_is_saved_at_any_hour(dbname, monkeypatch, moment, words):  # noqa: F811
    async def body(pool, tenant):
        # Office hours saved in Studio must never cost a call.
        await pool.execute("INSERT INTO tenant_voice_routing(tenant_id,business_hours) VALUES($1,'{\"mon\":[\"09:00\",\"17:00\"]}')",
                           tenant["id"])
        sid = "ast:" + UUID.format(1)
        ready = await bridge.prepare(ROUTE, sid)
        if words:
            await pool.execute("INSERT INTO messages(conversation_id,role,content) VALUES($1,'user','My hot water has burst')",
                               ready["conversation"])
        await bridge.finish(ready["tenant"], sid, ready["conversation"], "completed", ready["record_session"])
        call, lead, alerts = await saved(pool, sid)
        assert call["started_at"] == MOMENTS[moment] and call["ended_at"] and call["from_number"] == CALLER
        assert lead["phone"] == CALLER and len(alerts) == 1
        assert ("hot water" if words else "Missed call, no message left.") in alerts[0]["body"]
    scenario(dbname, monkeypatch, body, MOMENTS[moment])


async def _refuse_paused(pool, tenant, mp):
    await pool.execute("UPDATE tenants SET paused_at=now() WHERE id=$1", tenant["id"])


async def _refuse_off(pool, tenant, mp):
    await pool.execute("UPDATE tenants SET phone_enabled=false WHERE id=$1", tenant["id"])


async def _refuse_number(pool, tenant, mp):
    await pool.execute("UPDATE phone_numbers SET enabled=false")


async def _refuse_limit(pool, tenant, mp):
    await pool.execute("UPDATE tenants SET phone_daily_limit=0 WHERE id=$1", tenant["id"])


async def _refuse_consent(pool, tenant, mp):
    async def no(*a):
        return False
    mp.setattr(channel_authorization, "is_authorized", no)


async def _refuse_provider(pool, tenant, mp):
    mp.setattr(bridge, "phone_voice_ready", lambda cfg: False)


async def _break_setup(pool, tenant, mp):
    async def boom(*a, **k):
        raise RuntimeError("recording store down")
    mp.setattr(bridge.voice_records, "start", boom)


@pytest.mark.parametrize("cause", [_refuse_paused, _refuse_off, _refuse_number, _refuse_limit, _refuse_consent,
                                   _refuse_provider, _break_setup])
def test_a_call_concierge_does_not_answer_is_still_saved(dbname, monkeypatch, cause):  # noqa: F811
    async def body(pool, tenant):
        await cause(pool, tenant, monkeypatch)
        sid = "ast:" + UUID.format(2)
        with pytest.raises((ValueError, RuntimeError)):
            await bridge.prepare(ROUTE, sid)
        call, lead, alerts = await saved(pool, sid)
        assert call["status"] == "missed" and call["ended_at"] and call["failure_reason"] and call["from_number"] == CALLER
        assert lead["phone"] == CALLER and not lead["name"] and len(alerts) == 1
        assert "Missed call" in alerts[0]["body"] and "did not answer" in alerts[0]["body"]
        assert (alerts[0]["send_at"] - alerts[0]["created_at"]).total_seconds() <= 60    # not held for ten minutes
    scenario(dbname, monkeypatch, body, MOMENTS["Christmas Day"] if cause is _refuse_off else None)


def test_the_other_phone_path_saves_refused_calls_too(dbname, monkeypatch):  # noqa: F811
    async def body(pool, tenant):
        await _refuse_off(pool, tenant, monkeypatch)
        sid = "CA" + "1" * 32
        form = {"CallSid": sid, "To": LINE, "From": CALLER}
        for _ in range(2):                                              # the provider retries its webhook
            with pytest.raises(phone_relay.PhoneError):
                await phone_relay.register_inbound(form)
        call, lead, alerts = await saved(pool, sid)
        assert call["status"] == "missed" and lead["phone"] == CALLER and len(alerts) == 1
    scenario(dbname, monkeypatch, body)


def test_refused_calls_do_not_use_up_the_daily_limit_and_a_redialler_is_one_alert(dbname, monkeypatch):  # noqa: F811
    async def body(pool, tenant):
        await pool.execute("UPDATE tenants SET phone_daily_limit=1 WHERE id=$1", tenant["id"])
        await _refuse_paused(pool, tenant, monkeypatch)
        for n in range(3):
            with pytest.raises(ValueError):
                await bridge.prepare(ROUTE, "ast:" + UUID.format(n))
        assert await pool.fetchval("SELECT count(*) FROM phone_calls WHERE status='missed'") == 3
        assert await pool.fetchval("SELECT count(*) FROM outbox WHERE kind='owner_alert'") == 1
        await pool.execute("UPDATE tenants SET paused_at=NULL")
        await bridge.prepare(ROUTE, "ast:" + UUID.format(9))            # the one allowed call still gets through
    scenario(dbname, monkeypatch, body)


def test_a_replayed_call_id_does_not_close_the_live_call(dbname, monkeypatch):  # noqa: F811
    async def body(pool, tenant):
        sid = "ast:" + UUID.format(3)
        await bridge.prepare(ROUTE, sid)
        with pytest.raises(asyncpg.UniqueViolationError):
            await bridge.prepare(ROUTE, sid)
        assert (await saved(pool, sid))[0]["status"] == "in_progress"
    scenario(dbname, monkeypatch, body)


@pytest.mark.parametrize("captured", [True, False])
def test_a_call_cut_off_by_a_restart_is_closed_later(dbname, monkeypatch, captured):  # noqa: F811
    async def body(pool, tenant):
        sid = "ast:" + UUID.format(4)
        if captured:
            ready = await bridge.prepare(ROUTE, sid)
            await pool.execute("INSERT INTO messages(conversation_id,role,content) VALUES($1,'user','Please ring me back')",
                               ready["conversation"])
        else:                                                           # stopped between the call row and the enquiry
            await bridge.register(ROUTE, sid)
        assert await bridge.reconcile_unfinished() == 0                 # it may still be in progress
        await pool.execute("UPDATE phone_calls SET started_at=now() - interval '20 minutes'")
        assert await bridge.reconcile_unfinished() == 1
        call, lead, alerts = await saved(pool, sid)
        assert call["ended_at"] and lead["phone"] == CALLER and len(alerts) == 1
        assert ("ring me back" if captured else "Missed call") in alerts[0]["body"]
        assert await bridge.reconcile_unfinished() == 0
    scenario(dbname, monkeypatch, body)


def note(folder, n, state, age, num="0215551234"):
    path = folder / f"acme__{UUID.format(n)}__{num}.{state}"
    if state == "wav":
        with wave.open(str(path), "wb") as audio:
            audio.setnchannels(1), audio.setsampwidth(2), audio.setframerate(8000)
            audio.writeframes(b"\0\0" * 16000)
    else:
        path.touch()
    os.utime(path, (time.time() - age,) * 2)
    return path


def test_the_pbx_note_saves_a_call_that_reached_nothing_else(dbname, monkeypatch, tmp_path):  # noqa: F811
    async def body(pool, tenant):
        async def silent(_):
            return ""
        monkeypatch.setattr(voicemail_text, "transcribe", silent)
        await bridge.prepare(ROUTE, "ast:" + UUID.format(10))           # the bridge has this one
        note(tmp_path, 10, "ai", 400)
        note(tmp_path, 11, "ai", 400, "0215550011")                     # bridge down, caller hung up
        fresh = note(tmp_path, 12, "ai", 60)                            # may still reach the bridge
        note(tmp_path, 13, "missed", 60, "0215550013")                  # hung up while the owner's phone rang
        note(tmp_path, 14, "owner", 900, "0215550014")
        note(tmp_path, 15, "blocked", 60, "0215550015")
        talking = note(tmp_path, 16, "ring", 1800)                      # the owner is still on the call
        note(tmp_path, 17, "ai", 400, "0215550017")                     # bridge down, voicemail left
        note(tmp_path, 17, "wav", 60, "0215550017")
        speaking = [note(tmp_path, 18, "ai", 400), note(tmp_path, 18, "wav", 1)]     # still leaving a voicemail
        for _ in range(2):
            assert (await vf.sweep(str(tmp_path)))["errors"] == 0
        assert sorted(p.name for p in tmp_path.iterdir()) == sorted(p.name for p in [fresh, talking, *speaking])
        rows = {r["call_sid"]: r for r in await pool.fetch("SELECT * FROM phone_calls")}
        states = {n: rows["ast:" + UUID.format(n)]["status"] for n in (10, 11, 13, 14, 15)}
        assert states == {10: "in_progress", 11: "missed", 13: "missed", 14: "answered", 15: "blocked"}
        assert rows["vm:" + UUID.format(17)]["status"] == "voicemail" and "ast:" + UUID.format(17) not in rows
        assert "ast:" + UUID.format(18) not in rows
        missed = rows["ast:" + UUID.format(11)]
        assert missed["from_number"] == "+64215550011" and abs(time.time() - 400 - missed["started_at"].timestamp()) < 5
        for n, alerts in ((11, 1), (13, 1), (14, 0), (15, 0)):          # nobody is alerted about a call they took or blocked
            assert len((await saved(pool, "ast:" + UUID.format(n)))[2]) == alerts, n
        for status in ("answered", "blocked"):                          # and those callers are not texted "sorry we missed you"
            assert missed_calls.decide(tenant={"missed_call_textback": True, "sms_enabled": True}, caller_turns=0, sms_authorized=True,
                                       call={"from_number": "1", "status": status, "ended_at": 1, "started_at": 1},
                                       has_appointment=False, recovered_recently=False)[0] == "skip"
    scenario(dbname, monkeypatch, body)


def test_a_note_waits_when_the_database_is_down(monkeypatch, tmp_path):
    async def down(_):
        raise OSError("no database")
    monkeypatch.setattr(vf.tenants, "get_by_slug", down)
    path = note(tmp_path, 20, "ai", 400)
    assert asyncio.run(vf.sweep(str(tmp_path)))["errors"] == 1 and path.exists()


# --- who is calling -----------------------------------------------------------------------------
def _pbx(monkeypatch):
    monkeypatch.setattr(bridge, "get_settings", lambda: SimpleNamespace(
        ami_host="pbx", ami_user="u", ami_secret="s", voicemail_spool_dir="/spool"))
    monkeypatch.setattr(call_control, "_config", lambda: object())
    monkeypatch.setattr(asterisk_ami, "from_settings", lambda s: object())

    async def channels(_config, timeout=None):       # as a live PBX reports it: the UUID appears nowhere
        return [{"Channel": "PJSIP/concierge-reg-00000001", "Uniqueid": "1795420000.1", "CallerIDNum": "0215550001"},
                {"Channel": "PJSIP/concierge-reg-00000002", "Uniqueid": "1795420000.2", "CallerIDNum": "0215551234"}]

    async def variable(_config, channel, name, timeout=None):
        assert name == "CONCIERGE_CALL"
        return UUID.format(1 if channel.endswith("1") else 2)
    monkeypatch.setattr(asterisk_ami, "channels", channels)
    monkeypatch.setattr(asterisk_ami, "get_variable", variable)


def test_the_caller_number_is_found_by_the_id_the_dialplan_gave_the_call(monkeypatch):
    _pbx(monkeypatch)
    assert asyncio.run(bridge.caller_number("ast:" + UUID.format(2), "64")) == CALLER
    assert asyncio.run(bridge.caller_number("ast:" + UUID.format(7), "64")) == ""


def test_a_finished_call_is_hung_up_so_no_voicemail_greeting_follows(monkeypatch):
    _pbx(monkeypatch)
    ended = []

    async def hangup(_config, channel, timeout=None):
        ended.append(channel)
    monkeypatch.setattr(asterisk_ami, "hangup", hangup)
    asyncio.run(bridge.hang_up_finished("ast:" + UUID.format(2)))
    assert ended == ["PJSIP/concierge-reg-00000002"]
