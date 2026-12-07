"""A customer must be able to get the chat onto their site without touching code.

The Setup step used to end with a `<script>` tag and "send this to your web person". For most
tradespeople that is where installation stops: they have never edited their site, and many have
nobody to send it to.
"""

import inspect

from app import install_requests, main


def test_the_request_records_what_the_operator_needs():
    source = inspect.getsource(install_requests.create)
    assert "INSERT INTO install_requests" in source
    for field in ("website", "platform", "contact_name", "contact_phone"):
        assert field in source


def test_the_operator_is_emailed_the_request():
    source = inspect.getsource(install_requests._tell_the_operator)
    assert "owner_alert" in source
    assert "trendi-support" in source, "the alert must go to the operator, not the customer"


def test_the_customer_can_file_it_and_read_it_back():
    paths = main.app.openapi()["paths"]
    assert "/owner/install-request" in paths
    assert "/owner/install-requests" in paths
    assert "/admin/install-requests" in paths


def test_filing_a_request_requires_the_owner_not_a_stranger():
    """OpenAPI does not describe the header-based owner session, so inspect the handler."""
    source = inspect.getsource(main.owner_install_request)
    assert "owner_auth.current_user" in source, "an anonymous caller must not queue work"
    assert "Depends(" in source


def test_an_unknown_platform_is_stored_as_unsure():
    assert "unsure" in install_requests.PLATFORMS
    source = inspect.getsource(install_requests.create)
    assert 'if platform in PLATFORMS else "unsure"' in source


def test_the_setup_step_does_not_tell_the_customer_to_find_a_web_person():
    page = (__import__("pathlib").Path(__file__).resolve().parents[2]
            / "web" / "portal" / "src" / "App.tsx").read_text()
    for phrase in ("send it to whoever does", "Email this to my web person",
                   "Send this line to whoever looks after your website"):
        assert phrase not in page, f"still asking the customer to find help: {phrase!r}"


def test_operator_email_names_the_real_status_endpoint():
    source = inspect.getsource(install_requests._tell_the_operator)
    assert "/admin/install-requests/{request_id}/status" in source
    assert "/admin/install-requests/{request_id}/done" not in source


def test_onboarding_hub_wires_done_for_you_install_request():
    hub = (__import__("pathlib").Path(__file__).resolve().parents[2]
           / "web" / "portal" / "src" / "OnboardingHub.tsx").read_text()
    assert "/owner/install-request" in hub
    assert "/owner/install-requests" in hub
    assert "/owner/onboarding/booking-suggestion" in hub


def test_csp_blocks_widget_detects_strict_policies_and_allows_trendi():
    from app.brand_from_site import _csp_blocks_widget

    assert _csp_blocks_widget("") == []
    assert _csp_blocks_widget("default-src 'self'") == ["script-src", "connect-src"]
    assert _csp_blocks_widget(
        "default-src 'self'; script-src 'self' https://chat.trendibizz.com"
    ) == ["connect-src"]
    assert _csp_blocks_widget(
        "default-src 'self'; script-src 'self' https://chat.trendibizz.com; connect-src 'self' https://chat.trendibizz.com"
    ) == []
    assert _csp_blocks_widget("default-src 'self' https://*.trendibizz.com") == []


def test_widget_heartbeat_verifies_install_and_no_website_business_can_launch():
    import asyncio
    import os
    import pathlib

    import asyncpg
    import pytest
    from httpx import ASGITransport, AsyncClient

    from app import db, owner_auth, tenants

    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("needs TEST_DATABASE_URL (a real Postgres)")

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    schema = (repo_root / "api" / "app" / "schema.sql").read_text()

    async def go():
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=4)
        async with pool.acquire() as conn:
            await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            await conn.execute(schema.replace("__DIM__", "384"))
        db._pool = pool
        try:
            # 1. No-website business can still launch once name + knowledge + alert email exist
            t = await tenants.create("Mobile Sparky", "", "mobile-sparky")
            await pool.execute(
                "UPDATE tenants SET notify_email='sparky@example.com' WHERE id=$1", t["id"],
            )
            await pool.execute(
                "INSERT INTO chunks (tenant_id,url,title,content,embedding) VALUES ($1,$2,'Services','Call-out $95',"
                "array_fill(0::float4, ARRAY[384])::vector)", t["id"], "manual:owner:services",
            )
            inv = await owner_auth.make_invite(t["id"], "sparky@example.com", "owner", "invite")
            sess = await owner_auth.accept_invite(inv)
            headers = {"Authorization": f"Bearer {sess['access_token']}"}

            async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
                r_launch = await client.put(
                    "/owner/onboarding/progress", headers=headers, json={"launched": True},
                )
                assert r_launch.status_code == 200, r_launch.text
                assert r_launch.json()["launched_at"] is not None

                # 2. Live widget boot from a customer domain verifies website_chat + install-check
                r_cfg = await client.get(
                    f"/api/v1/widget-config?key={t['public_key']}",
                    headers={"Origin": "https://mobilesparky.co.nz"},
                )
                assert r_cfg.status_code == 200

                r_chk = await client.get("/owner/onboarding/install-check", headers=headers)
                assert r_chk.status_code == 200, r_chk.text
                chk = r_chk.json()
                assert chk["found"] is True
                assert chk["live_heartbeat"] is True
                assert chk["widget_seen_origin"] == "https://mobilesparky.co.nz"

                # 3. Done-for-you install request works end to end
                r_req = await client.post(
                    "/owner/install-request",
                    headers=headers,
                    json={"website": "https://mobilesparky.co.nz", "platform": "wordpress", "contact_name": "Sam", "contact_phone": "0215550199"},
                )
                assert r_req.status_code == 200, r_req.text
                r_list = await client.get("/owner/install-requests", headers=headers)
                assert r_list.status_code == 200
                assert len(r_list.json()) == 1
                assert r_list.json()[0]["platform"] == "wordpress"
        finally:
            await pool.close()
            db._pool = None

    asyncio.run(go())
