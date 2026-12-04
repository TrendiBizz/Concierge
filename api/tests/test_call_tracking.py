"""Call tracking: labelled numbers stamp the lead a call creates; report counts per number; no purchasing, no real calls."""
import asyncio

import pytest

from app import channel_authorization, phone_relay
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")

AD, FLYER, OTHER = "+6495550001", "+6495550002", "+6495550003"


def test_call_tracking_attribution(monkeypatch):
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            await pool.execute("UPDATE tenants SET phone_enabled=true WHERE id=$1", a)
            for n in (AD, FLYER):
                await pool.execute("INSERT INTO phone_numbers(e164,tenant_id,enabled) VALUES($1,$2,true)", n, a)
            await pool.execute("INSERT INTO phone_numbers(e164,tenant_id,enabled) VALUES($1,$2,true)", OTHER, b)
            monkeypatch.setattr(phone_relay, "configured", lambda: True)

            async def yes(*_a, **_k):
                return True
            monkeypatch.setattr(channel_authorization, "is_authorized", yes)
            async with _client(a) as c:
                assert (await c.put(f"/owner/call-tracking/{AD}", json={"label": "Google Ads"})).status_code == 200
                assert (await c.put(f"/owner/call-tracking/{OTHER}", json={"label": "steal"})).status_code == 404   # not ours
                assert (await c.put("/owner/call-tracking/+6499999999", json={"label": "x"})).status_code == 404    # never bought
            for i, (to, frm) in enumerate([(AD, "+64211110001"), (AD, "+64211110002"), (FLYER, "+64211110003")]):
                await phone_relay.register_inbound({"CallSid": "CA" + f"{i:032x}", "To": to, "From": frm})
            async with _client(a) as c:
                rep = {n["number"]: n for n in (await c.get("/owner/call-tracking")).json()["numbers"]}
                assert rep[AD]["label"] == "Google Ads" and rep[AD]["calls"] == 2 and rep[AD]["leads"] == 2
                assert rep[FLYER]["calls"] == 1 and rep[FLYER]["leads"] == 1 and rep[FLYER]["label"] == ""
            utm = await pool.fetchval("SELECT utm FROM leads WHERE tenant_id=$1 AND phone='+64211110001'", a)
            assert "Google Ads" in str(utm)
            async with _client(b) as c:                                                                      # isolation
                assert (await c.get("/owner/call-tracking")).json()["numbers"][0]["calls"] == 0
            async with _client(a, role="viewer") as c:
                assert (await c.put(f"/owner/call-tracking/{AD}", json={"label": "x"})).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
