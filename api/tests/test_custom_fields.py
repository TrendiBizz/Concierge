"""Custom fields: typed validation, per-contact values, contact-list filter, isolation, delete cleans values."""
import asyncio

import pytest

from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def test_custom_fields_flow():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            for t, key in ((a, "ann"), (a, "bo"), (b, "ann")):
                await pool.execute("INSERT INTO customer_cases(tenant_id,case_key,display_name) VALUES($1,$2,$2)", t, key)
            async with _client(a) as c:
                assert (await c.post("/owner/custom-fields", json={"label": "Plan", "type": "select"})).status_code == 400
                for body in ({"label": "Plan", "type": "select", "options": ["Gold", "Basic"]},
                             {"label": "Seats", "type": "number"}, {"label": "Renewal", "type": "date"},
                             {"label": "VIP", "type": "checkbox"}):
                    assert (await c.post("/owner/custom-fields", json=body)).status_code == 200
                assert (await c.post("/owner/custom-fields", json={"label": "Plan", "type": "text"})).status_code == 409
                put = lambda k, v: c.put("/owner/contacts/ann/custom", json={"values": {k: v}})
                assert (await put("plan", "Silver")).status_code == 422       # not a choice
                assert (await put("seats", "lots")).status_code == 422        # not a number
                assert (await put("renewal", "31/12/2026")).status_code == 422
                assert (await put("nope", "x")).status_code == 422            # undefined field
                assert (await put("plan", "Gold")).status_code == 200
                assert (await put("seats", "5")).status_code == 200
                assert (await put("vip", "yes")).status_code == 200
                assert (await put("renewal", "2026-12-31")).status_code == 200
                await c.put("/owner/contacts/bo/custom", json={"values": {"plan": "Basic", "vip": False}})
                got = (await c.get("/owner/contacts/ann/custom")).json()["values"]
                assert got == {"plan": "Gold", "seats": 5, "vip": True, "renewal": "2026-12-31"}
                f = lambda k, v: c.get(f"/owner/contacts?cf_key={k}&cf_value={v}")
                assert [x["case_key"] for x in (await f("plan", "Gold")).json()["contacts"]] == ["ann"]
                assert [x["case_key"] for x in (await f("vip", "false")).json()["contacts"]] == ["bo"]
                assert [x["case_key"] for x in (await f("seats", "5.0")).json()["contacts"]] == ["ann"]
                assert (await f("zzz", "1")).status_code == 404
                assert (await c.get("/owner/contacts")).json()["contacts"][0]["custom"] is not None
                assert (await c.delete("/owner/custom-fields/plan")).status_code == 200
                assert "plan" not in (await c.get("/owner/contacts/ann/custom")).json()["values"]
            async with _client(b) as c:                                  # isolation
                assert (await c.get("/owner/custom-fields")).json()["fields"] == []
                assert (await c.put("/owner/contacts/ann/custom", json={"values": {"seats": 1}})).status_code == 422
                assert (await c.get("/owner/contacts/bo/custom")).status_code == 404
            async with _client(a, role="viewer") as c:
                assert (await c.post("/owner/custom-fields", json={"label": "X", "type": "text"})).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
