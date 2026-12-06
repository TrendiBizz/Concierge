"""Leads written outside the scoring path used to show 'cold 0' for ever."""
import asyncio

import pytest

from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def test_unscored_leads_get_a_real_explained_score_when_listed():
    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            await pool.execute("INSERT INTO leads(tenant_id,channel,name,email,phone,message,consent_contact) VALUES($1,'form','Ann','ann@x.co','+6421111222','How much for a quote today? I need a plumber urgently',true)", a)
            await pool.execute("INSERT INTO leads(tenant_id,channel) VALUES($1,'chat')", a)         # nothing known about this one
            assert await pool.fetchval("SELECT count(*) FROM leads WHERE scored_at IS NULL") == 2
            async with _client(a) as c:
                leads = {l["name"] or "?": l for l in (await c.get("/owner/crm")).json()["leads"]}
            ann = leads["Ann"]
            assert ann["score"] >= 40 and ann["score_label"] in ("warm", "hot") and ann["scored_at"] and ann["score_reasons"]
            assert leads["?"]["scored_at"] and leads["?"]["score"] == 0                           # scored, genuinely nothing to go on
            assert await pool.fetchval("SELECT count(*) FROM leads WHERE scored_at IS NULL") == 0
        finally:
            _reset()
    asyncio.run(run())
