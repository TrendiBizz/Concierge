"""Customer portal: generic answer, link only for known customers, prefetch-safe single-use link, scoped data."""
import asyncio
import re

import httpx
import pytest

from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant
from tests.test_jobs import QUOTE

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def _pub():
    from app import main as app_main
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="https://test")


def test_magic_link_flow_scoping_and_isolation():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            async with _client(a) as c:
                q = (await c.post("/owner/crm/quotations", json=QUOTE)).json()
                q = (await c.post(f"/owner/crm/quotations/{q['id']}/status", json={"status": "reviewed", "version": q["version"]})).json()
                # someone else's quote in the same business
                other = {**QUOTE, "customer": {"name": "Zed", "email": "zed@example.com"}, "title": "Zed secret job"}
                z = (await c.post("/owner/crm/quotations", json=other)).json()
                await c.post(f"/owner/crm/quotations/{z['id']}/status", json={"status": "reviewed", "version": z["version"]})
                await c.post(f"/owner/crm/quotations/{q['id']}/status", json={"status": "accepted", "version": 2})
                info = (await c.get("/owner/portal")).json()
                assert info["url"].endswith("/portal/acme")
            async with _client(b) as c:      # a business with the same customer email must not see acme's data
                bq = (await c.post("/owner/crm/quotations", json={**QUOTE, "title": "Other tenant quote"})).json()
            async with _pub() as p:
                assert "Email me a link" in (await p.get("/portal/acme")).text
                before = await pool.fetchval("SELECT count(*) FROM outbox WHERE kind='portal_link'")
                unknown = await p.post("/portal/acme/request", data={"email": "nobody@example.com"})
                known = await p.post("/portal/acme/request", data={"email": "ann@example.com"})
                assert unknown.text == known.text and "on its way" in known.text            # no account probing
                assert await pool.fetchval("SELECT count(*) FROM outbox WHERE kind='portal_link'") == before + 1
                for _ in range(4):
                    await p.post("/portal/acme/request", data={"email": "ann@example.com"})
                assert await pool.fetchval("SELECT count(*) FROM portal_links") == 3          # 3 per hour cap
                mail = await pool.fetchval("SELECT body FROM outbox WHERE kind='portal_link' ORDER BY id LIMIT 1")
                token = re.search(r"/portal/acme/m/([\w-]+)", mail).group(1)
                # no session yet: the data is not reachable
                assert "Zed secret job" not in (await p.get("/portal/acme")).text
                # a scanner opening the link (GET) does not burn it
                assert "Continue" in (await p.get(f"/portal/acme/m/{token}")).text
                assert "Continue" in (await p.get(f"/portal/acme/m/{token}")).text
                # wrong tenant slug cannot use it
                assert (await p.post(f"/portal/other/m/{token}")).status_code == 410
                done = await p.post(f"/portal/acme/m/{token}")
                assert done.status_code == 303 and "httponly" in done.headers["set-cookie"].lower()
                page = (await p.get("/portal/acme")).text
                assert "Fix tap" in page and "Invoice" in page and "Job 1" in page and "/invoice/" in page and "/quote/" in page
                assert "Zed secret job" not in page and "Other tenant quote" not in page
                # single use
                assert (await p.post(f"/portal/acme/m/{token}")).status_code == 410
            async with _pub() as fresh:
                assert (await fresh.get("/portal/acme")).text.count("Email me a link") == 1   # cookie is per browser
                await pool.execute("UPDATE portal_links SET expires_at=now()-interval '1 minute'")
                assert (await fresh.post("/portal/acme/request", json={"email": "ann@example.com"},
                                         headers={"accept": "application/json"})).json()["ok"]
        finally:
            _reset()
    asyncio.run(run())
