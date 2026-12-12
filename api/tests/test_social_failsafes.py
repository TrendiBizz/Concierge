"""Social failsafes (Jo, 2026-12-04): nothing posts live unless every guard says yes."""
from __future__ import annotations

import asyncio
import json
import os
import pathlib

import asyncpg
import pytest
from fastapi import HTTPException

from app import db
from app.social import config as social_config, publishers, scheduler, store

DSN = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")
SCHEMA = (pathlib.Path(__file__).resolve().parents[1] / "app" / "schema.sql").read_text()


def run(fn):
    async def wrapper():
        pool = await asyncpg.create_pool(DSN, min_size=1, max_size=4)
        async with pool.acquire() as c:
            await c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            await c.execute("CREATE EXTENSION IF NOT EXISTS vector")
            await c.execute(SCHEMA.replace("__DIM__", "1536"))
        db._pool = pool
        try:
            await fn(pool)
        finally:
            await pool.close()
            db._pool = None
    asyncio.run(wrapper())


async def _post(pool, slug, *, status="scheduled", when="now()", pid=None):
    await pool.execute("INSERT INTO tenants(slug,name,public_key) VALUES($1,$1,$1) ON CONFLICT DO NOTHING", slug)
    await store.ensure_customer(slug, slug)
    pid = pid or store.random_id()
    await pool.execute(
        f"""INSERT INTO social_posts(id,customer_slug,content,status,scheduled_at,revision,approved_revision,account_ids)
            VALUES($1,$2,'hello world',$3,{when} ,1,1,'["a1"]'::jsonb)""", pid, slug, status)
    return pid


@pytest.fixture
def live(monkeypatch):
    calls = []
    monkeypatch.setattr(social_config, "is_live_publishing_enabled", lambda: True)

    async def fresh(slug, aid):
        return {"id": aid, "network": "facebook", "external_id": "x", "access_token": "t"}

    async def publish(**kw):
        calls.append(kw["post"]["id"])
        return publishers.PublishOutcome(ok=True, external_post_id="e1", external_url="u")

    monkeypatch.setattr(scheduler, "_ensure_fresh_token", fresh)
    monkeypatch.setattr(publishers, "publish_to_account", publish)
    return calls


@needs_db
def test_test_and_demo_businesses_never_post_live(live):
    async def go(pool):
        t = await _post(pool, "test-acme")
        d = await _post(pool, "demo-acme")
        await scheduler.run_due()
        assert live == []
        for pid in (t, d):
            r = await pool.fetchrow("SELECT status,last_error FROM social_posts WHERE id=$1", pid)
            assert r["status"] == "failed" and "Test business" in r["last_error"]
        with pytest.raises(HTTPException) as e:
            await scheduler.publish_post_now("test-acme", await _post(pool, "test-acme", status="draft"))
        assert e.value.status_code == 409 and live == []
    run(go)


@needs_db
def test_pause_blocks_then_resume_posts(live):
    async def go(pool):
        pid = await _post(pool, "real-co")
        await store.set_paused("real-co", True)
        await scheduler.run_due()
        r = await pool.fetchrow("SELECT status,last_error FROM social_posts WHERE id=$1", pid)
        assert r["status"] == "failed" and "paused" in r["last_error"] and live == []
        await store.set_paused("real-co", False)
        pid2 = await _post(pool, "real-co")
        await scheduler.run_due()
        assert live == [pid2]
        assert await pool.fetchval("SELECT status FROM social_posts WHERE id=$1", pid2) == "published"
    run(go)


@needs_db
def test_daily_cap_stops_runaway_posting(live):
    async def go(pool):
        await store.ensure_customer("real-co", "r")
        await store.update_rules("real-co", {"daily_limit": 2})
        for _ in range(2):
            pid = await _post(pool, "real-co", status="published")
            await store.record_post_result(pid, "a1", ok=True, external_post_id="e")
        over = await _post(pool, "real-co")
        await scheduler.run_due()
        r = await pool.fetchrow("SELECT status,last_error FROM social_posts WHERE id=$1", over)
        assert r["status"] == "failed" and "limit" in r["last_error"] and live == []
    run(go)


@needs_db
def test_far_overdue_post_is_never_sent_late(live):
    async def go(pool):
        old = await _post(pool, "real-co", when="now() - interval '30 hours'")
        ok = await _post(pool, "real-co", when="now() - interval '1 hour'")
        await scheduler.run_due()
        assert live == [ok]
        r = await pool.fetchrow("SELECT status,last_error FROM social_posts WHERE id=$1", old)
        assert r["status"] == "failed" and "Missed" in r["last_error"]
    run(go)


@needs_db
def test_crash_mid_post_never_strands_publishing_and_never_blocks_others(live, monkeypatch):
    async def go(pool):
        boom = await _post(pool, "real-co", when="now() - interval '2 minutes'")
        fine = await _post(pool, "real-co", when="now() - interval '1 minutes'")
        real_publish = publishers.publish_to_account

        async def flaky(**kw):
            if kw["post"]["id"] == boom:
                raise RuntimeError("network exploded")
            return await real_publish(**kw)

        monkeypatch.setattr(publishers, "publish_to_account", flaky)
        await scheduler.run_due()
        assert await pool.fetchval("SELECT status FROM social_posts WHERE id=$1", boom) == "failed"
        assert await pool.fetchval("SELECT status FROM social_posts WHERE id=$1", fine) == "published"
    run(go)


@needs_db
def test_stuck_publishing_is_parked_not_resent(live):
    async def go(pool):
        pid = await _post(pool, "real-co", status="publishing")
        await pool.execute("UPDATE social_posts SET updated_at=now()-interval '30 minutes' WHERE id=$1", pid)
        fresh = await _post(pool, "real-co", status="publishing")
        assert await store.park_stuck_publishing() == 1
        assert await pool.fetchval("SELECT status FROM social_posts WHERE id=$1", pid) == "failed"
        assert await pool.fetchval("SELECT status FROM social_posts WHERE id=$1", fresh) == "publishing"
        assert live == []
    run(go)


@needs_db
def test_retry_after_partial_success_does_not_double_post(live):
    async def go(pool):
        pid = await _post(pool, "real-co")
        await store.record_post_result(pid, "a1", ok=True, external_post_id="already")
        await scheduler.run_due()
        assert live == []  # account a1 already has an ok result: skipped, not re-posted
        assert await pool.fetchval("SELECT status FROM social_posts WHERE id=$1", pid) == "published"
    run(go)


@needs_db
def test_sample_data_social_posts_never_publish_on_a_real_business(live):
    async def go(pool):
        from app import demo_data
        t = dict(await pool.fetchrow(
            "INSERT INTO tenants(slug,name,public_key) VALUES('real-co','Real Co','pk') RETURNING *"))
        await demo_data.seed(t, own_empty_business=True)
        await pool.execute("UPDATE social_posts SET scheduled_at=now()-interval '1 minute' WHERE customer_slug='real-co'")
        await scheduler.run_due()
        assert live == []
        sched = await pool.fetchval("SELECT id FROM social_posts WHERE customer_slug='real-co' AND id LIKE 'demo-%' LIMIT 1")
        with pytest.raises(HTTPException):
            await store.approve_and_claim_now("real-co", sched)
    run(go)
