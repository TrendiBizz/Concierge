"""Do our capture claims hold? Chat, SMS and email enquiries become CRM records with what the customer asked for
(callback, text/email back, complaint) as data and as owner work. Real DB, fake model, nothing sent to the customer."""
import asyncio
import json
import types

import pytest

from app import chat, enquiries, intent, llm
from tests.test_crm_owner_tools import DSN, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def test_detect_is_careful():
    assert intent.detect("please call me tomorrow after 3")["callback_requested"]
    assert intent.detect("please call me tomorrow after 3")["callback_when"].startswith("tomorrow")
    assert intent.detect("can you text me the price")["contact_preference"] == "sms"
    assert intent.detect("email me a quote please")["contact_preference"] == "email"
    assert intent.detect("I am very unhappy with the work")["category"] == "complaint"
    assert intent.detect("they never turned up")["category"] == "complaint"
    for harmless in ("do you repair storm damage?", "what is your refund policy?", "how much for a fence", "hello"):
        assert intent.detect(harmless) == {"category": "", "contact_preference": "", "callback_requested": False, "callback_when": ""}, harmless


def _reply(text, tool=None):
    tc = [types.SimpleNamespace(id="t1", function=types.SimpleNamespace(name=tool[0], arguments=json.dumps(tool[1])))] if tool else None
    return types.SimpleNamespace(content=text, tool_calls=tc)


def test_every_channel_logs_what_was_asked(monkeypatch):
    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            await pool.execute("UPDATE tenants SET notify_email='boss@acme.test', default_country_code='64' WHERE id=$1", a)
            tenant = dict(await pool.fetchrow("SELECT * FROM tenants WHERE id=$1", a))
            script = []

            async def none(*_a, **_k):
                return []

            async def fake(messages, tools=None, **_k):
                return script.pop(0)
            monkeypatch.setattr(chat, "retrieve", none)
            monkeypatch.setattr(llm, "complete", fake)

            async def turn(sess, msg, *replies):
                script.extend(replies)
                return await chat.run_turn(tenant, sess, "chat", msg)

            # 1. a basic question with no contact details is still logged, both sides
            await turn("s1", "What are your opening hours?", _reply("We are open 8 to 5 on weekdays."))
            lead = await pool.fetchrow("SELECT * FROM leads WHERE message LIKE 'What are your opening%'")
            assert lead and lead["category"] == ""
            assert await pool.fetchval("SELECT count(*) FROM messages WHERE conversation_id=$1", lead["conversation_id"]) == 2

            # 2. a complaint plus callback, in words only (the model did NOT call a tool)
            await turn("s2", "I am really unhappy, your plumber left a mess. I'm Dave, call me tomorrow after 3 on 021 555 0188.",
                       _reply("Sorry Dave, I have passed that on."))
            dave = await pool.fetchrow("SELECT * FROM leads WHERE name='Dave'")
            assert dave is not None, "name and number in the words must reach the lead"
            assert dave["category"] == "complaint" and dave["callback_requested"] and "tomorrow" in dave["callback_when"]
            titles = [r["title"] for r in await pool.fetch("SELECT title FROM tasks WHERE lead_id=$1 AND source='intent'", dave["id"])]
            assert any(t.startswith("Complaint from Dave") for t in titles) and any(t.startswith("Call back Dave") for t in titles)
            assert await pool.fetchval("SELECT count(*) FROM outbox WHERE dedupe_key LIKE 'complaint:%'") == 1
            events = await pool.fetch("SELECT direction FROM case_events WHERE case_id=$1 ORDER BY id", dave["case_id"])
            assert [e["direction"] for e in events] == ["inbound", "outbound"]          # the bot's answer is on the timeline too

            # 3. the model's own judgement is stored too (preference + category from capture_lead)
            await turn("s3", "Hi, I'm Ella, could you email me a quote for a deck? ella@example.com",
                       _reply(None, ("capture_lead", {"name": "Ella", "email": "ella@example.com", "message": "Quote for a deck",
                                                      "category": "quote", "contact_preference": "email", "consent_to_contact": True})),
                       _reply("Thanks Ella, we will email you a quote."))
            ella = await pool.fetchrow("SELECT * FROM leads WHERE name='Ella'")
            assert ella["category"] == "quote" and ella["contact_preference"] == "email" and ella["consent_contact"]
            assert await pool.fetchval("SELECT count(*) FROM tasks WHERE lead_id=$1 AND title LIKE 'Email Ella%'", ella["id"]) == 1

            # 4. SMS and email channels get the same treatment, and a repeat never doubles the work
            for _ in range(2):
                await enquiries.capture(tenant, "sms", "sms-1", "please text me back about my bin collection", phone="+64211112222")
            sms = await pool.fetchrow("SELECT * FROM leads WHERE phone='+64211112222'")
            assert sms["contact_preference"] == "sms"
            assert await pool.fetchval("SELECT count(*) FROM tasks WHERE lead_id=$1 AND title LIKE 'Text %'", sms["id"]) == 1
            await enquiries.capture(tenant, "email", "mail-1", "Please email me the invoice. I am not happy with the delay.", email="sam@example.com")
            mail = await pool.fetchrow("SELECT * FROM leads WHERE email='sam@example.com'")
            assert mail["contact_preference"] == "email" and mail["category"] == "complaint"

            # nothing is ever sent to a customer by capture: only the owner is told
            assert await pool.fetchval("SELECT count(*) FROM outbox WHERE kind NOT IN ('owner_alert')") == 0
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
