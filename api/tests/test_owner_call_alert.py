"""End of a phone call -> the owner's one alert, against a real Postgres (2026-12-23, PR #22).

Summary first, both sides of the call, no leaked model markup, and a call with no words says so.
"""
import asyncio
import json
import time
from types import SimpleNamespace

import asyncpg
import pytest

from app import asterisk_bridge as bridge, call_insights, channel_authorization, db, owner_notifications, portability
from app.speech_text import strip_control_tags
from test_owner_alert_postgres import _dsn, _true, dbname  # noqa: F401 - dbname is a fixture

TAG = "<response_segment_0_already_spoken>"
CALL = [("assistant", TAG + "Hello, how can I help?"), ("user", "Um, I need a deck quoted, 4 by 6 metres."),
        ("assistant", "Can I take your name?"), ("user", "Sam. Please text me, don't ring.")]


async def model(*a, **k):
    return SimpleNamespace(content=json.dumps({
        "summary": "Sam wants a 4 by 6 metre deck quoted and asked for a text.", "outcome": "quote_requested",
        "sentiment": "positive", "next_step": "Text Sam a quote."}))


def play(dbname, monkeypatch, turns, complete=model, number="+64211234567", during=None):
    """Run finish() on one stored call. Returns (alerts, pushes, seconds finish() took)."""
    async def go():
        pool = await asyncpg.create_pool(_dsn(dbname), min_size=1, max_size=4)
        pushes = []
        try:
            await pool.execute("TRUNCATE outbox, leads, conversations, tenants CASCADE")
            tenant = dict(await pool.fetchrow(
                "INSERT INTO tenants(slug,name,public_key,notify_email) "
                "VALUES('t','Harbour Dental','pk','owner@example.co.nz') RETURNING *"))
            monkeypatch.setattr(db, "pool", lambda: pool)
            monkeypatch.setattr(channel_authorization, "is_authorized", _true)
            monkeypatch.setattr(owner_notifications, "spawn_push", lambda t, subject, body, key: pushes.append(body))
            monkeypatch.setattr(portability, "emit", _true)
            monkeypatch.setattr(call_insights.llm, "complete", complete)
            conv = await pool.fetchval(
                "INSERT INTO conversations(tenant_id,session_id,channel) VALUES($1,'ast:1','phone') RETURNING id", tenant["id"])
            await pool.execute(
                "INSERT INTO phone_calls(tenant_id,call_sid,session_id,from_number,to_number,status) "
                "VALUES($1,'ast:1','ast:1',$2,'+6490000000','in_progress')", tenant["id"], number)
            await bridge.enquiries.capture(tenant, "phone", "ast:1", "Inbound telephone enquiry",
                                           conversation_id=conv, phone=number, alert_push=False)
            assert pushes == []                                   # nothing blank is pushed as the call starts
            for role, text in turns:
                await pool.execute("INSERT INTO messages(conversation_id,role,content) VALUES($1,$2,$3)", conv, role, text)
            began = time.monotonic()
            await bridge.finish(tenant, "ast:1", conv, "completed")
            took = time.monotonic() - began
            if during:
                await during(pool)
            await asyncio.gather(*bridge._summary_tasks)
            await bridge.finish(tenant, "ast:1", conv, "completed")          # a retry adds nothing
            assert not bridge._summary_tasks
            return [dict(r) for r in await pool.fetch(
                "SELECT *, extract(epoch FROM send_at - now()) AS wait FROM outbox WHERE kind='owner_alert'")], pushes, took
        finally:
            await pool.close()
    return asyncio.run(go())


def test_one_alert_leads_with_the_summary_then_both_sides_of_the_call(dbname, monkeypatch):  # noqa: F811
    alerts, pushes, _ = play(dbname, monkeypatch, CALL)
    assert len(alerts) == 1 and len(pushes) == 1
    body = alerts[0]["body"]
    order = ["Summary: Sam wants a 4 by 6", "Next step: Text Sam a quote.", "Full transcript:",
             "Concierge: Hello, how can I help?", "Caller: I need a deck quoted", "Concierge: Can I take", "Caller: Sam."]
    assert [body.find(x) for x in order] == sorted(body.find(x) for x in order) and body.find(order[0]) > 0
    assert all(x in body for x in order) and "already_spoken" not in body
    assert "Sam wants a 4 by 6" in alerts[0]["subject"] and "Summary: Sam" in pushes[0]
    assert alerts[0]["wait"] <= 45                                # the summary did not postpone the alert


def test_a_failed_model_still_sends_the_transcript_and_one_push(dbname, monkeypatch):  # noqa: F811
    async def down(*a, **k):
        raise RuntimeError("model down")
    alerts, pushes, _ = play(dbname, monkeypatch, CALL, down)
    assert len(alerts) == 1 and len(pushes) == 1
    assert "Caller: I need a deck quoted" in alerts[0]["body"]
    assert "Summary:" not in alerts[0]["body"] and "no automatic summary" not in alerts[0]["body"]


def test_a_slow_model_holds_up_neither_the_call_nor_the_alert(dbname, monkeypatch):  # noqa: F811
    async def slow(*a, **k):
        await asyncio.sleep(30)
    monkeypatch.setattr(bridge, "SUMMARY_SECONDS", 1)
    alerts, pushes, took = play(dbname, monkeypatch, CALL, slow)
    assert took < 1                                              # the voice shell gives finish() 10 seconds
    assert len(alerts) == 1 and len(pushes) == 1 and "Caller: Sam." in alerts[0]["body"]


def test_an_alert_that_already_left_is_never_sent_twice(dbname, monkeypatch):  # noqa: F811
    async def sent(pool):
        await pool.execute("UPDATE outbox SET status='sent', sent_at=now()")
    async def later(*a, **k):
        await asyncio.sleep(.5)
        return await model()
    alerts, _, _ = play(dbname, monkeypatch, CALL, later, during=sent)
    assert len(alerts) == 1 and alerts[0]["status"] == "sent" and "Summary:" not in alerts[0]["body"]


@pytest.mark.parametrize("turns", [[], [("assistant", "Hello?")], [("assistant", "Hello?"), ("user", "<noise>")]])
def test_a_call_with_no_words_is_one_clear_missed_call(dbname, monkeypatch, turns):  # noqa: F811
    alerts, pushes, _ = play(dbname, monkeypatch, turns)
    assert len(alerts) == 1 and len(pushes) == 1 and alerts[0]["wait"] <= 45
    assert "Missed call, no message left." in alerts[0]["body"] and "+64211234567" in alerts[0]["body"]
    assert "Inbound telephone enquiry" not in alerts[0]["body"] + alerts[0]["subject"]


def test_a_withheld_number_is_said_plainly(dbname, monkeypatch):  # noqa: F811
    alerts, _, _ = play(dbname, monkeypatch, [], number="")
    assert "The number was withheld." in alerts[0]["body"]


def test_the_summary_window_fits_inside_the_alert_delay():
    from app.config import Settings
    assert bridge.SUMMARY_SECONDS < Settings.model_fields["owner_alert_debounce_seconds"].default


@pytest.mark.parametrize("raw,clean", [
    (TAG + " Hello there</response_segment_0_already_spoken>", "Hello there"),
    ("under <5 metres and > 3", "under <5 metres and > 3"), ("two  spaces stay", "two  spaces stay"),
    (TAG, ""), (None, "")])
def test_only_markup_is_removed(raw, clean):
    assert strip_control_tags(raw) == clean
