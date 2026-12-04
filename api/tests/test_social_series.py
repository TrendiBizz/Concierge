"""Recurring social posts: one DRAFT per due date, never published, no burst after missed dates, tenant isolated."""
import asyncio
import uuid
from datetime import date

import httpx
import pytest

from app import db, owner_auth
from app.config import get_settings
from app.social import recurring
from tests.test_crm_owner_tools import DSN, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def _as(tenant, slug, role="owner"):
    from app import main as m
    user = {"id": str(uuid.uuid4()), "tenant_id": str(tenant), "email": "o@x.test", "role": role, "slug": slug, "name": slug}
    m.app.dependency_overrides[owner_auth.current_user] = lambda: user
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=m.app), base_url="http://test")


def test_series_makes_one_draft_per_due_date(monkeypatch):
    monkeypatch.setattr(get_settings(), "social_service_enabled", True, raising=False)

    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            async with _as(a, "acme-s") as c:
                assert (await c.get("/owner/social/series")).json() == {"series": []}      # also creates the customer row
                await pool.execute("INSERT INTO social_accounts(id,customer_slug,network,external_id,token_enc) VALUES('acc1','acme-s','facebook','x','t')")
                body = {"content": "Tip of the week", "account_ids": ["acc1"], "every": "weekly", "max_runs": 2}
                assert (await c.post("/owner/social/series", json={**body, "every": "daily"})).status_code == 400
                assert (await c.post("/owner/social/series", json={**body, "account_ids": ["nope"]})).status_code == 400
                assert (await c.post("/owner/social/series", json={**body, "start_on": "2020-01-01"})).status_code == 400
                sid = (await c.post("/owner/social/series", json=body)).json()["id"]
            assert await recurring.run_due_series() == 0                                    # not due yet
            await pool.execute("UPDATE social_series SET next_on=current_date-20")
            assert await recurring.run_due_series() == 1                                    # 3 missed weeks: ONE draft
            assert await recurring.run_due_series() == 0
            rows = await pool.fetch("SELECT status,content FROM social_posts WHERE customer_slug='acme-s'")
            assert [(r["status"], r["content"]) for r in rows] == [("draft", "Tip of the week")]   # draft only, never published
            await pool.execute("UPDATE social_series SET next_on=current_date")
            assert await recurring.run_due_series() == 1
            assert not await pool.fetchval("SELECT active FROM social_series")              # max_runs reached
            # disconnected account: no crash, no draft, series kept and event recorded
            await pool.execute("UPDATE social_series SET active=true, max_runs=NULL, next_on=current_date")
            await pool.execute("UPDATE social_accounts SET disconnected_at=now()")
            assert await recurring.run_due_series() == 0
            assert await pool.fetchval("SELECT count(*) FROM social_events WHERE kind='series.draft_failed'") == 1
            async with _as(b, "other-s") as c:                                              # other tenant cannot see or touch it
                assert (await c.get("/owner/social/series")).json() == {"series": []}
                assert (await c.delete(f"/owner/social/series/{sid}")).status_code == 404
                assert (await c.put(f"/owner/social/series/{sid}/active?active=false")).status_code == 404
            async with _as(a, "acme-s", role="viewer") as c:
                assert (await c.post("/owner/social/series", json=body)).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
