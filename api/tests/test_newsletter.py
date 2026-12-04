"""Newsletter builder: blocks only (no raw HTML), consent-gated through the campaign engine, owner-only send, HTML with tracked
buttons + unsubscribe, per-campaign stats (clicks per link, unique clickers, soft opens), tenant isolation."""
import asyncio

import pytest

from app import campaigns, engagement, newsletter, outbox
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")

BLOCKS = [{"type": "heading", "text": "Hello {first}"}, {"type": "text", "text": "News from {business}: <b>spring</b> offers & more."},
          {"type": "image", "text": "Our van", "url": "https://img.example.com/van.png"},
          {"type": "button", "text": "Book now", "url": "https://acme.example.com/book"}, {"type": "divider"}]
BODY = {"name": "Spring", "subject": "News from {business}", "blocks": BLOCKS}


def test_validation_rejects_unsafe_blocks():
    bad = [[{"type": "button", "text": "Go", "url": "http://x.example.com"}], [{"type": "button", "text": "Go", "url": "javascript:alert(1)"}],
           [{"type": "image", "url": "http://x.example.com/a.png"}], [{"type": "text", "text": ""}], [{"type": "text", "text": "Hi {name}"}],
           [{"type": "text", "text": "Hi {"}]]
    for blocks in bad:
        full = [{"text": "", "url": "", **b} for b in blocks]
        with pytest.raises(campaigns.CampaignError):
            newsletter.validate_blocks(full)
    assert "Book now: https://acme.example.com/book" in newsletter.plain_text([{"text": "", "url": "", **b} for b in BLOCKS])


def test_newsletter_flow(monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "unsubscribe_secret", "test-secret", raising=False)
    monkeypatch.setattr(engagement, "tracking_base", lambda: "https://track.example.com")

    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            await pool.execute("UPDATE tenants SET campaigns_enabled=true WHERE id=$1", a)
            for i, (consent, email) in enumerate([(True, "ann@example.com"), (True, "bo@example.com"), (False, "cy@example.com")]):
                await pool.execute("INSERT INTO leads(tenant_id,name,email,message,source_key,consent_marketing,status) VALUES($1,$2,$3,'hi',$4,$5,'won')",
                                   a, ["Ann Lee", "Bo Chan", "Cy Dee"][i], email, f"k{i}", consent)
            async with _client(a) as c:
                assert (await c.post("/owner/newsletters", json={**BODY, "blocks": []})).status_code == 422
                assert (await c.post("/owner/newsletters", json={**BODY, "blocks": [{"type": "button", "text": "x", "url": "http://x.example.com"}]})).status_code == 400
                made = (await c.post("/owner/newsletters", json=BODY)).json()
                nid = made["newsletter"]["id"]
                assert made["preview"]["recipients"] == 2                                    # no marketing consent: Cy is left out
                pv = (await c.get(f"/owner/newsletters/{nid}/preview")).json()
                assert "&lt;b&gt;spring&lt;/b&gt;" in pv["html"] and "<b>spring" not in pv["html"] and "Hello Alex" in pv["html"]   # escaped, personalised
                monkeypatch.setattr(campaigns, "readiness", lambda t, ch: [])
                assert (await c.post(f"/owner/newsletters/{nid}/send", json={"expected_recipients": 5})).status_code == 409   # must match the preview
                sent = await c.post(f"/owner/newsletters/{nid}/send", json={"expected_recipients": 2})
                assert sent.status_code == 200 and sent.json()["queued"] == 2
            async with _client(a, role="editor") as e:
                assert (await e.post(f"/owner/newsletters/{nid}/send", json={"expected_recipients": 2})).status_code == 403
            rows = [dict(r) for r in await pool.fetch("SELECT * FROM outbox WHERE tenant_id=$1 AND kind='campaign' ORDER BY id", a)]
            assert len(rows) == 2 and all("Unsubscribe:" in r["body"] for r in rows)
            tenant = dict(await pool.fetchrow("SELECT * FROM tenants WHERE id=$1", a))
            rows.sort(key=lambda r: r["to_addr"])                                              # ann@ first, bo@ second
            html = await newsletter.html_for_outbox_row(rows[0], tenant)
            assert "Hello Ann" in html and "https://track.example.com/studio/l/" in html and "Unsubscribe" in html and "acme.example.com/book\"" not in html
            token = await pool.fetchval("SELECT token FROM email_link WHERE outbox_id=$1", rows[0]["id"])
            assert await engagement.record_click(token) == "https://acme.example.com/book"
            await engagement.record_click(token)                                           # a re-click is not a second click
            await pool.execute("INSERT INTO email_engagement(tenant_id,outbox_id,kind,message_id) VALUES($1,$2,'open','m1')", a, rows[1]["id"])
            await pool.execute("UPDATE outbox SET status='sent' WHERE campaign_id=$1", rows[0]["campaign_id"])
            async with _client(a) as c:
                st = (await c.get(f"/owner/newsletters/{nid}/stats")).json()
                assert st["sent"] == 2 and st["unique_clicks"] == 1 and st["click_rate"] == 0.5 and st["soft_opens"] == 1
                assert st["links"] == [{"url": "https://acme.example.com/book", "clicks": 1}] and st["click_tracking"] is True
                assert (await c.get("/owner/newsletters")).json()["newsletters"][0]["stats"]["sent"] == 2
                assert (await c.post(f"/owner/newsletters/{nid}/cancel")).status_code == 200
            async with _client(b) as c:
                assert (await c.get("/owner/newsletters")).json()["newsletters"] == []
                for path in (f"/owner/newsletters/{nid}/stats", f"/owner/newsletters/{nid}/preview"):
                    assert (await c.get(path)).status_code == 404
                assert (await c.post(f"/owner/newsletters/{nid}/cancel")).status_code == 404
            # a plain text campaign (no blocks) is never rendered as a newsletter
            plain = await pool.fetchval("INSERT INTO campaigns(tenant_id,name,channel,subject,body) VALUES($1,'p','email','s','b') RETURNING id", a)
            assert await newsletter.html_for_outbox_row({"campaign_id": plain, "lead_id": None, "to_addr": "x@example.com", "id": 1}, tenant) is None
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
