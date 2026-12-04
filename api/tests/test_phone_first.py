"""After sign-in the owner is told what to do (Jo, 2026-12-04).

Jo opened ACME's invitation and landed on a bare dashboard headed "Your business": no instruction,
and the phone QR sat at the bottom of Home where it is missed. Now the first screen is "put
Concierge on your phone", its Next goes to the first screen the business still needs, the Home QR
is at the top, and the greeting uses the business name when no brand kit is saved.
"""
from __future__ import annotations

import asyncio
import os
import pathlib

import asyncpg
import pytest

from app import db, media_studio

DSN = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")
REPO = pathlib.Path(__file__).resolve().parents[2]
APP_TSX = (REPO / "web" / "portal" / "src" / "App.tsx").read_text()
SCHEMA = (REPO / "api" / "app" / "schema.sql").read_text()


async def _fresh_pool():
    pool = await asyncpg.create_pool(DSN, min_size=1, max_size=4)
    async with pool.acquire() as conn:
        await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        await conn.execute(SCHEMA.replace("__DIM__", "1536"))
    db._pool = pool
    return pool


@needs_db
def test_greeting_uses_the_business_name_until_a_brand_is_saved():
    async def run():
        pool = await _fresh_pool()
        try:
            tid = await pool.fetchval(
                "INSERT INTO tenants (slug, name, public_key) VALUES ('acme','ACME Construction','pk_a') RETURNING id")
            user = {"tenant_id": tid, "role": "owner", "email": "o@acme.test"}
            assert (await media_studio.get_brand(user))["name"] == "ACME Construction"
            await pool.execute(
                "INSERT INTO media_brand(tenant_id,name,accent,contact) VALUES($1,'Acme Builds','#000000','')", tid)
            assert (await media_studio.get_brand(user))["name"] == "Acme Builds", "a saved brand name wins"
        finally:
            await db._pool.close()
    asyncio.run(run())


def test_first_screen_after_sign_in_is_the_phone_step():
    assert "const content = phoneFirst ? (" in APP_TSX, "the phone step replaces the dashboard until Next"
    assert "setPhoneFirst(!isInstalled() && !p.app_installed_at && !phoneStepSkipped());" in APP_TSX, "driven by server app_installed_at and never shown inside the installed app"
    assert "<PhoneInstall token={token} />" in APP_TSX.split("function PhoneFirst", 1)[1].split("function money", 1)[0]


def test_next_goes_to_the_first_screen_the_business_needs():
    # needsSetup wins: a business that has not finished setup must not be sent to Home by a
    # stale launched flag. The single-page Quick Setup is the destination, not the old hub.
    assert "setTab(needsSetup || !launched ? 'setup' : 'home');" in APP_TSX
    assert "setLaunched(Boolean(p.launched_at));" in APP_TSX


def test_home_leads_with_start_here_qr_is_below_and_no_tour_pops_up_over_setup():
    home_qr = APP_TSX.index("{tab === 'home' && !needsSetup && !isInstalled() && !appInstalled ? <PhoneInstall token={token} /> : null}")
    # d3708c9 (2026-12-04): Home leads with Start here; the phone QR is demoted below the dashboard.
    assert home_qr > APP_TSX.index("<Home token={token} brand={brand} onNavigate={setTab} />"), "Start here comes before the QR"
    # The auto-popup tour was removed on 2026-12-04: Quick Setup is the first screen and the
    # tour covered it. It must not be mounted automatically again.
    assert "<FirstRunTour" not in APP_TSX, "the first-run tour must not pop up over Quick Setup"


@needs_db
def test_app_installed_is_recorded_on_server_and_first_time_wins():
    from app.routers import owner_portal

    async def run():
        pool = await _fresh_pool()
        try:
            tid = await pool.fetchval(
                "INSERT INTO tenants (slug, name, public_key) VALUES ('acme','ACME Construction','pk_a') RETURNING id")
            user = {"tenant_id": tid, "role": "owner", "email": "o@acme.test"}
            before = await owner_portal.owner_onboarding_progress(user)
            assert before["app_installed_at"] is None

            res = await owner_portal.owner_app_installed(user)
            assert res == {"ok": True}
            after = await owner_portal.owner_onboarding_progress(user)
            assert after["app_installed_at"] is not None

            first_ts = after["app_installed_at"]
            await owner_portal.owner_app_installed(user)
            again = await owner_portal.owner_onboarding_progress(user)
            assert again["app_installed_at"] == first_ts
        finally:
            await db._pool.close()
    asyncio.run(run())


def test_invite_links_are_not_rewritten_and_sw_bypasses_tracked_links():
    from app import engagement

    assert asyncio.run(engagement.remember_link(1, "tid", "https://trendibizz.com/studio#invite=abc123")) is None
    sw = (REPO / "web" / "portal" / "public" / "sw-v2.js").read_text()
    assert "url.pathname.startsWith('/studio/l/')" in sw
