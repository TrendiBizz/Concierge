"""Demo sample data (Jo, 2026-12-04): a fresh test business shows a busy CRM; real data is never touched."""
from __future__ import annotations

import asyncio
import os
import pathlib

import asyncpg
import pytest

from app import dashboard, db, demo_data

DSN = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")
SCHEMA = (pathlib.Path(__file__).resolve().parents[1] / "app" / "schema.sql").read_text()


def test_only_test_slugs_are_allowed():
    demo_data.check_slug("test-acme-construction")
    for bad in ("trendibizz", "pukeko-construction", "", "acme-test"):
        with pytest.raises(ValueError):
            demo_data.check_slug(bad)


@needs_db
def test_seed_fills_every_crm_table_keeps_real_rows_and_is_repeatable():
    async def run():
        pool = await asyncpg.create_pool(DSN, min_size=1, max_size=4)
        async with pool.acquire() as c:
            await c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            await c.execute("CREATE EXTENSION IF NOT EXISTS vector")
            await c.execute(SCHEMA.replace("__DIM__", "1536"))
        db._pool = pool
        try:
            t = dict(await pool.fetchrow(
                "INSERT INTO tenants(slug,name,public_key) VALUES('test-demo','Demo Co','pk-demo') RETURNING *"))
            real = await pool.fetchval(
                "INSERT INTO leads(tenant_id,name,message,source_key) VALUES($1,'Real Person','hi','real:1') RETURNING id", t["id"])
            first = await demo_data.seed(t)
            second = await demo_data.seed(t)
            assert first == second
            n = lambda q: pool.fetchval(q, t["id"])
            for table, want in {"leads": 25, "customer_cases": 24, "companies": 6, "appointments": 12, "quotations": 10,
                                "invoices": 5, "invoice_payments": 3, "tasks": 5, "products": 8, "gbp_reviews": 6,
                                "csat_responses": 10, "phone_calls": 8, "missed_call_recoveries": 4, "call_insights": 4,
                                "email_templates": 4, "contact_tags": 32}.items():
                got = await n(f"SELECT count(*) FROM {table} WHERE tenant_id=$1")
                assert got == want, (table, got, want)
            assert await pool.fetchval("SELECT count(DISTINCT status) FROM appointments WHERE tenant_id=$1", t["id"]) == 4
            assert await pool.fetchval("SELECT count(DISTINCT status) FROM leads WHERE tenant_id=$1", t["id"]) == 5
            assert await pool.fetchval("SELECT count(*) FROM social_posts WHERE customer_slug='test-demo'") == 5
            assert await demo_data.has_sample_data(t["id"])
            d = await dashboard.build(t["id"], 30)
            o = d["opportunities"]
            assert o["total"] >= 20 and o["previous_total"] > 0 and o["avg_sales_days"] > 0 and o["won"] > 0 and o["lost"] > 0 and o["conversion_rate"] > 0 and o["open_value_cents"] > 0
            assert o["lost_reasons"] and o["sources"] and len(o["stages"]) == 5
            assert set(d["appointments"]["by_status"]) == {"booked", "completed", "no_show", "cancelled"}
            assert d["appointments"]["no_show_rate"] > 0 and d["calls"]["missed"] == 4 and d["calls"]["texted_back"] > 0
            assert d["money"]["paid_cents"] > 0 and d["money"]["overdue_invoices"] > 0 and d["money"]["trend"]
            assert d["reputation"]["reviews"] == 6 and d["tasks"]["open"] == 5 and d["conversations"]["unanswered"] > 0
            await demo_data.clear(t)
            assert not await demo_data.has_sample_data(t["id"])
            assert await n("SELECT count(*) FROM leads WHERE tenant_id=$1") == 1
            assert await n("SELECT count(*) FROM quotations WHERE tenant_id=$1") == 0
            assert await pool.fetchval("SELECT count(*) FROM social_posts WHERE customer_slug='test-demo'") == 0
            assert await pool.fetchval("SELECT id FROM leads WHERE id=$1", real) == real
        finally:
            await pool.close()
    asyncio.run(run())


@needs_db
def test_owner_can_load_sample_data_only_before_first_real_enquiry():
    async def run():
        pool = await asyncpg.create_pool(DSN, min_size=1, max_size=4)
        async with pool.acquire() as c:
            await c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            await c.execute("CREATE EXTENSION IF NOT EXISTS vector")
            await c.execute(SCHEMA.replace("__DIM__", "1536"))
        db._pool = pool
        try:
            t = dict(await pool.fetchrow(
                "INSERT INTO tenants(slug,name,public_key) VALUES('real-plumbing','Real Plumbing','pk-r') RETURNING *"))
            with pytest.raises(ValueError):
                await demo_data.seed(t)  # admin path still refuses a real business
            await demo_data.seed(t, own_empty_business=True)
            assert await demo_data.has_sample_data(t["id"])
            await demo_data.clear(t)
            await pool.execute("INSERT INTO leads(tenant_id,name,message,source_key) VALUES($1,'Real','hi','real:1')", t["id"])
            with pytest.raises(ValueError):
                await demo_data.seed(t, own_empty_business=True)
            assert not await demo_data.has_sample_data(t["id"])
        finally:
            await pool.close()
            db._pool = None
    asyncio.run(run())
