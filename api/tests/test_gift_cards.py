"""Gift cards: unique unguessable codes, balance never below zero (even concurrently), void/expired refused, ledger, tenant isolation."""
import asyncio
from datetime import date, timedelta

import pytest

from app import gift_cards
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def test_code_shape():
    codes = {gift_cards.new_code() for _ in range(200)}
    assert len(codes) == 200 and all(len(c) == 14 and c[4] == "-" and not set(c) & set("01OI") for c in codes)


def test_gift_card_flow():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            async with _client(a) as c:
                assert (await c.post("/owner/gift-cards", json={"amount_cents": 0})).status_code == 422
                assert (await c.post("/owner/gift-cards", json={"amount_cents": 5000, "send_email": True})).status_code == 400
                assert (await c.post("/owner/gift-cards", json={"amount_cents": 5000, "expires_on": str(date.today())})).status_code == 400
                card = (await c.post("/owner/gift-cards", json={"amount_cents": 5000, "recipient_name": "Ann Lee", "recipient_email": "ann@example.com", "send_email": True})).json()
                cid = card["id"]
                mail = await pool.fetch("SELECT body FROM outbox WHERE tenant_id=$1 AND kind='gift_card'", a)
                assert len(mail) == 1 and card["code"] in mail[0]["body"]
                assert (await c.post(f"/owner/gift-cards/{cid}/use", json={"amount_cents": 6000})).status_code == 409        # more than the balance
                left = (await c.post(f"/owner/gift-cards/{cid}/use", json={"amount_cents": 2000, "reason": "Invoice A-0007"})).json()
                assert left["balance_cents"] == 3000
                # two redemptions racing for the last 3000: exactly one may win
                res = await asyncio.gather(c.post(f"/owner/gift-cards/{cid}/use", json={"amount_cents": 3000}),
                                           c.post(f"/owner/gift-cards/{cid}/use", json={"amount_cents": 3000}))
                assert sorted(r.status_code for r in res) == [200, 409]
                assert await pool.fetchval("SELECT balance_cents FROM gift_cards WHERE id=$1::uuid", cid) == 0
                assert (await c.post(f"/owner/gift-cards/{cid}/use", json={"amount_cents": 1})).status_code == 409           # empty
                led = (await c.get(f"/owner/gift-cards/{cid}/ledger")).json()["entries"]
                assert [e["change_cents"] for e in led] == [5000, -2000, -3000] and led[1]["reason"] == "Invoice A-0007"
                voided = (await c.post("/owner/gift-cards", json={"amount_cents": 1000})).json()["id"]
                assert (await c.post(f"/owner/gift-cards/{voided}/void")).status_code == 200
                assert (await c.post(f"/owner/gift-cards/{voided}/use", json={"amount_cents": 100})).status_code == 409
                old = (await c.post("/owner/gift-cards", json={"amount_cents": 1000, "expires_on": str(date.today() + timedelta(days=5))})).json()["id"]
                await pool.execute("UPDATE gift_cards SET expires_on=current_date-1 WHERE id=$1::uuid", old)
                assert (await c.post(f"/owner/gift-cards/{old}/use", json={"amount_cents": 100})).status_code == 409
            async with _client(b) as c:
                assert (await c.get("/owner/gift-cards")).json()["cards"] == []
                assert (await c.post(f"/owner/gift-cards/{cid}/use", json={"amount_cents": 1})).status_code == 404
                assert (await c.get(f"/owner/gift-cards/{cid}/ledger")).status_code == 404
            async with _client(a, role="viewer") as c:
                assert (await c.post(f"/owner/gift-cards/{cid}/use", json={"amount_cents": 1})).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
