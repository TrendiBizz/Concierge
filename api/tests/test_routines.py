"""Routines: local-time recurrence, quiet hours, one-shot firing, tenant isolation."""
import asyncio
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app import routines
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def test_weekly_monthly_and_interval_next_fire_are_in_business_time():
    tz = ZoneInfo("Pacific/Auckland")
    after = datetime(2026, 12, 7, 1, 0, tzinfo=timezone.utc)      # 14:00 Monday in Auckland
    weekly = routines.next_fire({"type": "weekly", "time": "08:30", "days": [1, 3]}, tz, after)
    assert weekly == datetime(2026, 12, 8, 19, 30, tzinfo=timezone.utc)   # Wed 08:30 NZDT
    monthly = routines.next_fire({"type": "monthly", "day": 31, "time": "09:00"}, tz, after)
    assert monthly.astimezone(tz).day == 31 and monthly.astimezone(tz).hour == 9
    interval = routines.next_fire({"type": "interval", "minutes": 30, "start": "08:00", "end": "17:00"}, tz, after)
    assert interval == datetime(2026, 12, 7, 1, 30, tzinfo=timezone.utc)


def test_quiet_hours_defer_instead_of_dropping():
    tz = ZoneInfo("Pacific/Auckland")
    quiet = {"start": "20:00", "end": "07:00"}
    late = datetime(2026, 12, 7, 21, 0, tzinfo=tz)
    moved = routines._after_quiet(late, quiet)
    assert moved == datetime(2026, 12, 8, 7, 0, tzinfo=tz)
    assert routines._after_quiet(datetime(2026, 12, 7, 12, 0, tzinfo=tz), quiet).hour == 12


def test_api_crud_and_tenant_isolation():
    async def run():
        pool = await _pool()
        try:
            mine, theirs = await _tenant("acme", "pk1"), await _tenant("other", "pk2")
            async with _client(mine) as c:
                bad = await c.post("/owner/routines", json={"name": "Bad", "trigger": {"type": "weekly", "time": "08:00"},
                                                             "action": {"type": "task"}})
                assert bad.status_code == 400
                created = await c.post("/owner/routines", json={
                    "name": "Monday review", "trigger": {"type": "weekly", "time": "08:00", "days": [1]},
                    "action": {"type": "task", "title": "Review the week"}})
                assert created.status_code == 200, created.text
                rid = created.json()["id"]
                assert created.json()["next_run_at"]
                listed = (await c.get("/owner/routines")).json()["routines"]
                assert [r["name"] for r in listed] == ["Monday review"]
                off = await c.patch(f"/owner/routines/{rid}", json={"enabled": False})
                assert off.status_code == 200 and off.json()["next_run_at"] is None
                assert (await c.delete(f"/owner/routines/{rid}")).status_code == 200
            async with _client(theirs, "owner@other.test") as c:
                assert (await c.get("/owner/routines")).json()["routines"] == []
                assert (await c.patch(f"/owner/routines/{rid}", json={"enabled": True})).status_code == 404
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_tick_fires_once_and_creates_the_to_do():
    async def run():
        pool = await _pool()
        try:
            tenant = await _tenant("acme", "pk1")
            rid = await pool.fetchval(
                "INSERT INTO routines (tenant_id,name,trigger,action,next_run_at) VALUES "
                "($1,'Morning','{\"type\":\"once\",\"at\":\"2026-12-01T08:00\"}'::jsonb,"
                "'{\"type\":\"task\",\"title\":\"Open the shop\"}'::jsonb, now() - interval '1 minute') RETURNING id",
                tenant)
            assert await routines.tick() == 1
            assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1", tenant) == 1
            row = await pool.fetchrow("SELECT next_run_at,last_result FROM routines WHERE id=$1", rid)
            assert row["next_run_at"] is None and "created to-do" in row["last_result"]
            assert await pool.fetchval("SELECT count(*) FROM undo_log WHERE tenant_id=$1", tenant) == 1
            assert await routines.tick() == 0
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
