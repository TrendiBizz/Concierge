"""E-sign contracts: draft is private, send locks text, typed-name + tick required, signing records audit data once,
tampering after send blocks signing, void stops it, other tenants see nothing, emails only via the outbox."""
import asyncio

import httpx
import pytest

from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")

BODY = {"title": "Service agreement", "signer_name": "Ann Lee", "signer_email": "ann@example.com",
        "body": "{business} agrees to supply services to {signer_name} on {date}. Payment due in 14 days."}


def _public():
    from app import main as app_main
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://test")


def test_contract_lifecycle():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            async with _client(a) as c:
                assert (await c.post("/owner/contracts", json={**BODY, "body": "short"})).status_code == 422
                assert (await c.post("/owner/contracts", json={**BODY, "signer_email": "nope"})).status_code == 400
                made = (await c.post("/owner/contracts", json=BODY)).json()
                cid, token = made["id"], made["link"].rsplit("/", 1)[1]
                assert "Acme agrees to supply services to Ann Lee" in made["body"] and "{" not in made["body"]
                async with _public() as p:
                    assert (await p.get(f"/contract/{token}")).status_code == 404           # draft is not public
                assert (await c.put(f"/owner/contracts/{cid}", json={**BODY, "title": "Edited"})).json()["title"] == "Edited"
                sent = await c.post(f"/owner/contracts/{cid}/send")
                assert sent.status_code == 200 and sent.json()["queued"]
                assert await pool.fetchval("SELECT count(*) FROM outbox WHERE tenant_id=$1 AND kind='contract'", a) == 1
                assert (await c.put(f"/owner/contracts/{cid}", json=BODY)).status_code == 409   # locked once sent
                await c.post(f"/owner/contracts/{cid}/send")                                    # resend: still one email
                assert await pool.fetchval("SELECT count(*) FROM outbox WHERE tenant_id=$1 AND kind='contract'", a) == 1
                async with _public() as p:
                    page = await p.get(f"/contract/{token}")
                    assert page.status_code == 200 and "Type your full name" in page.text
                    assert (await p.post(f"/contract/{token}/sign", data={"typed_name": "Ann Lee"})).status_code == 400   # no tick
                    assert (await p.post(f"/contract/{token}/sign", data={"typed_name": "A", "agree": "yes"})).status_code == 400
                    ok = await p.post(f"/contract/{token}/sign", data={"typed_name": "Ann  Lee", "agree": "yes"},
                                      headers={"x-forwarded-for": "203.0.113.9", "user-agent": "TestBrowser/1"})
                    assert ok.status_code == 200 and "Signed by Ann Lee" in ok.text
                    again = await p.post(f"/contract/{token}/sign", data={"typed_name": "Mallory", "agree": "yes"})
                    assert "Signed by Ann Lee" in again.text                                      # idempotent, name not overwritten
                row = await pool.fetchrow("SELECT * FROM contracts WHERE id=$1::uuid", cid)
                assert (row["status"], row["signed_name"], row["signed_ip"], row["signed_ua"]) == ("signed", "Ann Lee", "203.0.113.9", "TestBrowser/1")
                assert (await c.post(f"/owner/contracts/{cid}/void")).status_code == 409          # signed cannot be voided
            async with _client(b) as c:
                assert (await c.get("/owner/contracts")).json()["contracts"] == []
                assert (await c.post(f"/owner/contracts/{cid}/send")).status_code == 404
            async with _client(a, role="viewer") as c:
                assert (await c.post("/owner/contracts", json=BODY)).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_tamper_and_void_block_signing():
    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            async with _client(a) as c:
                ids = []
                for _ in range(2):
                    m = (await c.post("/owner/contracts", json=BODY)).json()
                    await c.post(f"/owner/contracts/{m['id']}/send")
                    ids.append((m["id"], m["link"].rsplit("/", 1)[1]))
                (t_id, t_tok), (v_id, v_tok) = ids
                await pool.execute("UPDATE contracts SET body=body||' Also you owe us $1m.' WHERE id=$1::uuid", t_id)
                assert (await c.post(f"/owner/contracts/{v_id}/void")).status_code == 200
                assert (await c.post(f"/owner/contracts/{v_id}/send")).status_code == 409
                async with _public() as p:
                    assert (await p.post(f"/contract/{t_tok}/sign", data={"typed_name": "Ann Lee", "agree": "yes"})).status_code == 409
                    assert (await p.post(f"/contract/{v_tok}/sign", data={"typed_name": "Ann Lee", "agree": "yes"})).status_code == 409
                    assert "withdrawn" in (await p.get(f"/contract/{v_tok}")).text
                    assert (await p.get("/contract/doesnotexist")).status_code == 404
                assert await pool.fetchval("SELECT count(*) FROM contracts WHERE status='signed'") == 0
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
