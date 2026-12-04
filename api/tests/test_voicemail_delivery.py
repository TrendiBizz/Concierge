"""Voicemail becomes words in the CRM and goes to the owner as an email or a text, as the owner chose. No real audio, calls or sends."""
import asyncio
from pathlib import Path

import pytest

from app import owner_notifications, voicemail_fallback as vf, voicemail_text
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")
WORDS = "Hi it is Sam, please text me a quote for the front fence"


def test_voicemail_words_reach_crm_and_owner(tmp_path, monkeypatch):
    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            await pool.execute("UPDATE tenants SET notify_email='boss@acme.test', notify_phone='+6421000111' WHERE id=$1", a)

            async def says(_wav):
                return WORDS
            monkeypatch.setattr(voicemail_text, "transcribe", says)

            async def reliable(*_a, **_k):
                return ("sms", "+6421000111")
            monkeypatch.setattr(owner_notifications, "sms_reliable", reliable)

            def drop(call):
                f = tmp_path / f"acme__{call}__0215550100.wav"
                f.write_bytes(b"\0" * 9000)
                return f, vf.parse_name(f.name)
            tenant = lambda: pool.fetchrow("SELECT * FROM tenants WHERE id=$1", a)

            f, parts = drop("aaaaaaaa-0001")
            await vf._process(f, dict(await tenant()), parts)
            lead = await pool.fetchrow("SELECT message FROM leads WHERE tenant_id=$1", a)
            assert WORDS in lead["message"]                                           # the CRM has what they said
            alert = await pool.fetchrow("SELECT channel,body FROM outbox WHERE tenant_id=$1 AND kind='owner_alert'", a)
            assert alert["channel"] == "email" and WORDS in alert["body"]            # default: the usual route, with words

            async with _client(a) as c:
                assert (await c.put("/owner/call-tracking/voicemail/delivery", json={"delivery": "fax"})).status_code == 422
                assert (await c.put("/owner/call-tracking/voicemail/delivery", json={"delivery": "sms"})).json() == {"delivery": "sms"}
            f, parts = drop("aaaaaaaa-0002")
            await vf._process(f, dict(await tenant()), parts)
            rows = await pool.fetch("SELECT channel,body FROM outbox WHERE tenant_id=$1 AND kind='owner_alert' ORDER BY id", a)
            assert [r["channel"] for r in rows] == ["email", "sms"] and WORDS[:20] in rows[1]["body"]   # owner asked for texts
            async with _client(a, role="editor") as c:
                assert (await c.put("/owner/call-tracking/voicemail/delivery", json={"delivery": "auto"})).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_transcribe_never_raises(monkeypatch):
    monkeypatch.setattr(voicemail_text, "get_settings", lambda: type("S", (), {"effective_llm_key": "k", "chat_model": "m"})())

    class Boom:
        def __getattr__(self, _n):
            raise RuntimeError("provider down")
    monkeypatch.setattr(voicemail_text.llm, "complete_audio", lambda *a, **k: Boom().x)
    assert asyncio.run(voicemail_text.transcribe(b"x" * 10)) == ""
    monkeypatch.setattr(voicemail_text, "get_settings", lambda: type("S", (), {"effective_llm_key": "", "chat_model": "m"})())
    assert asyncio.run(voicemail_text.transcribe(b"x")) == ""
