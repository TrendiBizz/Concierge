"""Dashboard: custom date range + comparison, and an owner-configured widget layout saved per business."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def test_custom_range_and_comparison_use_the_right_windows():
    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            now = datetime.now(timezone.utc)
            # 3 leads 10 days ago, 1 lead 40 days ago, 2 leads 370 days ago
            for days, n in ((10, 3), (40, 1), (370, 2)):
                for i in range(n):
                    await pool.execute("INSERT INTO leads(tenant_id,channel,status,created_at) VALUES($1,'chat','new',$2)", a, now - timedelta(days=days, minutes=i))
            async with _client(a) as c:
                d = (await c.get("/owner/dashboard?days=30")).json()
                assert d["current"]["enquiries"] == 3 and d["previous"]["enquiries"] == 1 and d["opportunities"]["total"] == 3
                f = (now - timedelta(days=45)).date().isoformat()
                t = (now - timedelta(days=5)).date().isoformat()
                r = (await c.get(f"/owner/dashboard?date_from={f}&date_to={t}")).json()
                assert r["current"]["enquiries"] == 4 and r["range"]["compare"] == "previous"
                y = (await c.get(f"/owner/dashboard?date_from={f}&date_to={t}&compare=year")).json()
                assert y["previous"]["enquiries"] == 2 and y["range"]["compare"] == "year"        # same dates a year ago
                assert (await c.get("/owner/dashboard?date_from=2026-12-10&date_to=2026-12-01")).status_code == 422
                assert (await c.get("/owner/dashboard?date_from=nope&date_to=2026-12-01")).status_code == 422
                assert (await c.get("/owner/dashboard?date_from=2024-01-01&date_to=2026-12-01")).status_code == 422   # > 1 year
                assert (await c.get("/owner/dashboard?compare=bogus")).status_code == 422
        finally:
            _reset()
    asyncio.run(run())


def test_layout_saved_per_business_validated_and_resettable():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            async with _client(a) as c:
                d = (await c.get("/owner/dashboard/layout")).json()
                assert [w["id"] for w in d["widgets"]][:2] == ["enquiries", "open_pipeline"] and all(w["visible"] for w in d["widgets"])
                new = [{"id": "chart_payments", "visible": True}, {"id": "won", "visible": False}, {"id": "won", "visible": True}]
                saved = (await c.put("/owner/dashboard/layout", json={"widgets": new})).json()["widgets"]
                assert [w["id"] for w in saved][:2] == ["chart_payments", "won"] and saved[1]["visible"] is False   # order + hidden, first wins
                assert len(saved) == len(d["widgets"])                                                               # unmentioned ones kept, visible
                assert (await c.get("/owner/dashboard/layout")).json()["widgets"] == saved
                assert (await c.put("/owner/dashboard/layout", json={"widgets": [{"id": "hack"}]})).status_code == 422
                assert (await c.put("/owner/dashboard/layout", json={"widgets": [{"id": i["id"], "visible": False} for i in saved]})).status_code == 422
            async with _client(b) as c:
                assert (await c.get("/owner/dashboard/layout")).json()["widgets"][0]["id"] == "enquiries"            # other business untouched
            async with _client(a, role="viewer") as c:
                assert (await c.put("/owner/dashboard/layout", json={"widgets": new})).status_code == 403
            async with _client(a) as c:
                assert (await c.delete("/owner/dashboard/layout")).json()["widgets"][0]["id"] == "enquiries"
                assert (await c.get("/owner/dashboard/layout")).json()["widgets"][0]["id"] == "enquiries"
        finally:
            _reset()
    asyncio.run(run())
