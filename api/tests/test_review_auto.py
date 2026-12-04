"""AI review replies v2: modes (manual/draft/auto_positive), low ratings always alert, auto never publishes offers/templates/negatives."""
import asyncio
from types import SimpleNamespace

import pytest

from app import llm
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def test_modes(monkeypatch):
    reply = {"v": "Thank you Ann, we loved working with you! - Acme"}

    async def fake(messages, **kw):
        if reply["v"] is None:
            raise RuntimeError("model down")
        return SimpleNamespace(content=reply["v"])
    monkeypatch.setattr(llm, "complete", fake)

    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            add = lambda c, n, r, t="ok": c.post("/owner/reviews", json={"author": n, "rating": r, "body": t})
            row = lambda rid: pool.fetchrow("SELECT ai_draft_reply,reply_status FROM gbp_reviews WHERE id=$1::uuid", rid)
            async with _client(a) as c:
                assert (await c.get("/owner/reviews/settings")).json()["mode"] == "manual"
                assert (await c.put("/owner/reviews/settings", json={"mode": "yolo"})).status_code == 400
                r = (await add(c, "Ann", 5)).json()
                assert r["auto"] == "manual" and (await row(r["id"]))["ai_draft_reply"] == ""            # manual: nothing drafted
                assert (await c.post("/owner/reviews/draft-pending")).json()["drafted"] == 1              # bulk draft, stays pending
                assert (await row(r["id"]))["reply_status"] == "pending"

                await c.put("/owner/reviews/settings", json={"mode": "draft"})
                d = (await add(c, "Bo", 5)).json()
                assert d["auto"] == "drafted" and (await row(d["id"]))["reply_status"] == "pending"        # drafted, not approved

                await c.put("/owner/reviews/settings", json={"mode": "auto_positive"})
                ok = (await add(c, "Cy", 5)).json()
                assert ok["auto"] == "approved" and (await row(ok["id"]))["reply_status"] == "approved"
                reply["v"] = "So sorry! We will give you a full refund."
                promise = (await add(c, "Di", 5)).json()
                assert promise["auto"] == "held" and (await row(promise["id"]))["reply_status"] == "pending"   # offers never auto-publish
                reply["v"] = None
                canned = (await add(c, "Ed", 4)).json()
                assert canned["auto"] == "held" and (await row(canned["id"]))["reply_status"] == "pending"     # template never auto-publishes
                reply["v"] = "Thanks for the feedback, we will do better. - Acme"
                bad = (await add(c, "Flo", 2, "Late and rude")).json()
                assert bad["auto"] == "drafted" and (await row(bad["id"]))["reply_status"] == "pending"        # low rating never auto
                assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1 AND title LIKE 'Reply to the 2-star%'", a) == 1
                assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1", a) == 1             # only the low one
            async with _client(a, role="editor") as c:
                assert (await c.put("/owner/reviews/settings", json={"mode": "draft"})).status_code == 403
            async with _client(b) as c:
                assert (await c.get("/owner/reviews/settings")).json()["mode"] == "manual"                      # other tenant unaffected
                assert (await add(c, "Zed", 5)).json()["auto"] == "manual"
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
