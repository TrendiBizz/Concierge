"""Starter packs: structure only, idempotent, never overwrite, never touch contacts, forms valid, tenant isolated."""
import asyncio

import pytest

from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def test_every_pack_is_valid_data():
    from app import starter_packs, form_builder
    assert set(starter_packs.PACKS) == {"plumber", "electrician", "builder", "cleaner", "dentist"}
    for pid, p in starter_packs.PACKS.items():
        form_builder.FormIn(**p["form"])                       # same validation a hand-made form gets
        form_builder._check_fields(form_builder.FormIn(**p["form"]).fields)
        assert len(p["stage_labels"]) == 5 and p["replies"] and p["products"] and p["custom_fields"], pid
        assert starter_packs.summary(pid)["workflows"]


def test_apply_pack_is_additive_idempotent_and_structure_only():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            await pool.execute("INSERT INTO customer_cases(tenant_id,case_key,display_name) VALUES($1,'email:keep@x.co','Keep Me')", a)
            await pool.execute("INSERT INTO email_templates(tenant_id,name,subject,body) VALUES($1,'Quote follow-up','MINE','my own words')", a)
            await pool.execute("INSERT INTO products(tenant_id,sku,name,sale_price_cents) VALUES($1,'LABOUR','My labour',9500)", a)
            async with _client(a) as c:
                assert len((await c.get("/owner/starter-packs")).json()["packs"]) == 5
                assert (await c.post("/owner/starter-packs/nope/apply")).status_code == 404
                r = (await c.post("/owner/starter-packs/plumber/apply")).json()
                assert r["added"]["workflows"] == 2 and r["added"]["forms"] == 1 and r["added"]["stages"] == 1 and r["added"]["reviews"] == 1
                assert r["added"]["saved_replies"] == 2 and r["already_had"]["saved_replies"] == 1      # the owner's own reply kept
                assert r["added"]["products"] == 2 and r["already_had"]["products"] == 1
                # owner's own data untouched
                assert await pool.fetchval("SELECT body FROM email_templates WHERE tenant_id=$1 AND name='Quote follow-up'", a) == "my own words"
                assert await pool.fetchval("SELECT sale_price_cents FROM products WHERE tenant_id=$1 AND sku='LABOUR'", a) == 9500
                # placeholder products are off and free: they can never reach a quote by accident
                assert await pool.fetchval("SELECT count(*) FROM products WHERE tenant_id=$1 AND sku IN ('CALLOUT','PARTS') AND active=false AND sale_price_cents=0", a) == 2
                # no contacts added, nothing queued to send
                assert await pool.fetchval("SELECT count(*) FROM customer_cases WHERE tenant_id=$1", a) == 1
                assert await pool.fetchval("SELECT count(*) FROM outbox WHERE tenant_id=$1", a) == 0
                # stage names reach the board
                assert (await c.get("/owner/crm/pipeline")).json()["labels"]["new"] == "New call"
                # second apply and a different pack: nothing duplicated, stage names not overwritten
                again = (await c.post("/owner/starter-packs/plumber/apply")).json()
                assert sum(again["added"].values()) == 0
                other = (await c.post("/owner/starter-packs/dentist/apply")).json()
                assert other["already_had"]["stages"] == 1 and other["added"]["forms"] == 1
                assert (await c.get("/owner/crm/pipeline")).json()["labels"]["new"] == "New call"
                assert (await pool.fetchval("SELECT count(*) FROM forms WHERE tenant_id=$1", a)) == 2
            async with _client(b) as c:
                assert (await c.get("/owner/starter-packs")).json()["applied"] == ""
            assert await pool.fetchval("SELECT count(*) FROM workflows WHERE tenant_id=$1", b) == 0
            async with _client(a, role="editor") as c:
                assert (await c.post("/owner/starter-packs/builder/apply")).status_code == 403
        finally:
            _reset()
    asyncio.run(run())
