"""Contacts: tags, bulk tag add/remove, tag filter, saved views (GoHighLevel smart-list core)."""
import asyncio

import pytest

from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def test_tags_filter_and_saved_views_are_per_business():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            for t, k in ((a, "ann"), (a, "bob"), (b, "zed")):
                await pool.execute("INSERT INTO customer_cases(tenant_id,case_key,display_name) VALUES($1,$2,$2)", t, k)
            async with _client(a) as c:
                r = await c.post("/owner/contacts/bulk-tags", json={"case_keys": ["ann", "bob", "zed"], "add": [" VIP ", "vip", "Hot"]})
                assert r.json()["updated"] == 2           # zed belongs to another business
                await c.post("/owner/contacts/bulk-tags", json={"case_keys": ["bob"], "remove": ["hot"]})
                assert (await c.post("/owner/contacts/bulk-tags", json={"case_keys": ["ann"]})).status_code == 400
                rows = (await c.get("/owner/contacts?tag=hot")).json()["contacts"]
                assert [x["case_key"] for x in rows] == ["ann"]
                assert {x["tag"]: x["count"] for x in (await c.get("/owner/contacts/tags")).json()["tags"]} == {"hot": 1, "vip": 2}
                await c.post("/owner/saved-views", json={"name": "Hot leads", "filters": {"tag": "hot", "evil": "x"}})
                v = (await c.get("/owner/saved-views")).json()["views"]
                assert v[0]["name"] == "Hot leads" and v[0]["filters"] == {"tag": "hot"}
                await c.delete("/owner/saved-views/" + v[0]["id"])
                assert (await c.get("/owner/saved-views")).json()["views"] == []
            async with _client(b) as c:
                assert (await c.get("/owner/contacts?tag=vip")).json()["contacts"] == []
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_starring_a_conversation_is_kept_per_business():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            async with _client(a) as c:
                await c.put("/owner/starred", json={"item_key": "sms:1"})
                await c.put("/owner/starred", json={"item_key": "sms:1"})
                await c.put("/owner/starred", json={"item_key": "chat:2"})
                await c.put("/owner/starred", json={"item_key": "chat:2", "starred": False})
                assert (await c.get("/owner/starred")).json()["keys"] == ["sms:1"]
            async with _client(b) as c:
                assert (await c.get("/owner/starred")).json()["keys"] == []
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
