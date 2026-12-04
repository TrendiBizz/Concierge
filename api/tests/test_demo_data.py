"""Demo sample data (Jo, 2026-12-04): a fresh test business shows a busy CRM; real data is never touched."""
from __future__ import annotations

import asyncio
import os
import pathlib

import asyncpg
import pytest

from app import db, demo_data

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
            assert await n("SELECT count(*) FROM leads WHERE tenant_id=$1") == 9   # 8 demo + 1 real
            assert await n("SELECT count(*) FROM customer_cases WHERE tenant_id=$1") == 8
            assert await n("SELECT count(*) FROM case_events WHERE tenant_id=$1") == 16
            assert await n("SELECT count(*) FROM companies WHERE tenant_id=$1") == 4
            assert await n("SELECT count(*) FROM appointments WHERE tenant_id=$1") == 4
            assert await n("SELECT count(*) FROM quotations WHERE tenant_id=$1") == 3
            assert await n("SELECT count(*) FROM invoices WHERE tenant_id=$1") == 1
            assert await n("SELECT count(*) FROM tasks WHERE tenant_id=$1") == 3
            assert await pool.fetchval("SELECT id FROM leads WHERE id=$1", real) == real
        finally:
            await pool.close()
    asyncio.run(run())
