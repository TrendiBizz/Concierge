"""Jobs: quote accepted -> one job; status moves; photos; done -> invoice offer -> invoice once; tenant isolation."""
import httpx
import pytest

from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")

QUOTE = {"title": "Fix tap", "currency": "NZD", "tax_basis_points": 1500,
         "customer": {"name": "Ann Lee", "email": "ann@example.com", "phone": "+6421111222", "address": "5 Rata St, Napier"},
         "lines": [{"description": "Labour", "quantity": "2", "unit": "hr", "unit_price_cents": 9000}]}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


def _public():
    from app import main as app_main
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://test")


async def _quote(c):
    q = (await c.post("/owner/crm/quotations", json=QUOTE)).json()
    q = (await c.post(f"/owner/crm/quotations/{q['id']}/status", json={"status": "reviewed", "version": q["version"]})).json()
    return q


def test_owner_accept_creates_one_job_with_links_and_full_lifecycle():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            async with _client(a) as c:
                q = await _quote(c)
                assert (await c.get("/owner/jobs")).json()["jobs"] == []
                acc = await c.post(f"/owner/crm/quotations/{q['id']}/status", json={"status": "accepted", "version": q["version"]})
                assert acc.status_code == 200
                jobs = (await c.get("/owner/jobs")).json()["jobs"]
                assert len(jobs) == 1
                j = jobs[0]
                assert (j["title"], j["status"], j["address"], j["quotation_id"]) == ("Fix tap", "scheduled", "5 Rata St, Napier", q["id"])
                assert j["contact"]["name"] == "Ann Lee" and j["case_id"]
                jid = j["id"]
                # not done yet -> no invoice offer, and cannot be invoiced
                assert j["invoice_offer"] is False
                assert (await c.post(f"/owner/jobs/{jid}/invoice")).status_code == 409
                # edit crew / notes / time, move through statuses
                p = await c.patch(f"/owner/jobs/{jid}", json={"assignee": "sam@acme.test", "notes": "bring fittings", "scheduled_at": "2026-12-10T09:00:00+13:00", "status": "in_progress"})
                assert p.status_code == 200 and p.json()["assignee"] == "sam@acme.test" and p.json()["status"] == "in_progress"
                assert (await c.patch(f"/owner/jobs/{jid}", json={"status": "bogus"})).status_code == 422
                # photos: type + size checked, stored, listed, served
                assert (await c.post(f"/owner/jobs/{jid}/photos", content=b"hi", headers={"content-type": "text/plain"})).status_code == 415
                ok = await c.post(f"/owner/jobs/{jid}/photos", content=PNG, headers={"content-type": "image/png"}, params={"caption": "before"})
                assert ok.status_code == 200
                lst = (await c.get(f"/owner/jobs/{jid}/photos")).json()["photos"]
                assert [x["caption"] for x in lst] == ["before"]
                got = await c.get(f"/owner/jobs/{jid}/photos/{lst[0]['id']}")
                assert got.content == PNG and got.headers["content-type"] == "image/png"
                # done -> offer, invoice issued once
                d = (await c.patch(f"/owner/jobs/{jid}", json={"status": "done"})).json()
                assert d["status"] == "done" and d["invoice_offer"] is True and d["done_at"]
                inv = (await c.post(f"/owner/jobs/{jid}/invoice")).json()
                again = (await c.post(f"/owner/jobs/{jid}/invoice")).json()
                assert inv["number"] == again["number"] and inv["link"].startswith("/invoice/")
                assert await pool.fetchval("SELECT count(*) FROM invoices WHERE tenant_id=$1", a) == 1
                full = (await c.get(f"/owner/jobs/{jid}")).json()
                assert full["invoice_offer"] is False and full["invoice"]["number"] == inv["number"] and full["photos"] == 1
                # accepting the same quote again never makes a second job
                from app import jobs as jobs_mod
                await jobs_mod.create_from_quote(a, dict(await pool.fetchrow("SELECT * FROM quotations WHERE id=$1::uuid", q["id"])))
                assert await pool.fetchval("SELECT count(*) FROM jobs WHERE tenant_id=$1", a) == 1
            # other tenant sees and touches nothing
            async with _client(b) as c:
                assert (await c.get("/owner/jobs")).json()["jobs"] == []
                assert (await c.get(f"/owner/jobs/{jid}")).status_code == 404
                assert (await c.patch(f"/owner/jobs/{jid}", json={"notes": "x"})).status_code == 404
                assert (await c.get(f"/owner/jobs/{jid}/photos/{lst[0]['id']}")).status_code == 404
                assert (await c.post("/owner/jobs", json={"title": "x", "quotation_id": q["id"]})).status_code == 404
            async with _client(a, role="viewer") as c:
                assert (await c.get("/owner/jobs")).status_code == 200
                assert (await c.patch(f"/owner/jobs/{jid}", json={"notes": "x"})).status_code == 403
        finally:
            _reset()
    import asyncio
    asyncio.run(run())


def test_customer_accepting_online_also_creates_the_job_and_manual_job_works():
    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            async with _client(a) as c:
                q = await _quote(c)
                token = await pool.fetchval("SELECT public_token FROM quotations WHERE id=$1::uuid", q["id"])
                async with _public() as p:
                    r = await p.post(f"/quote/{token}/accept", data={"accepted_by": "Ann Lee"})
                    assert r.status_code == 200
                jobs = (await c.get("/owner/jobs")).json()["jobs"]
                assert len(jobs) == 1 and jobs[0]["quotation_id"] == q["id"]
                m = await c.post("/owner/jobs", json={"title": "Walk-in repair", "address": "1 High St", "contact_name": "Bo"})
                assert m.status_code == 200 and m.json()["number"] == 2
                assert (await c.post("/owner/jobs", json={"title": "dup", "quotation_id": q["id"]})).status_code == 409
                done = (await c.patch(f"/owner/jobs/{m.json()['id']}", json={"status": "done"})).json()
                assert done["invoice_offer"] is False        # no quote: nothing to invoice
                assert (await c.post(f"/owner/jobs/{m.json()['id']}/invoice")).status_code == 409
        finally:
            _reset()
    import asyncio
    asyncio.run(run())
