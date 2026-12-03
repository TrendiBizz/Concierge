"""Guided first-run setup (Jo, 2026-12-04).

- Checkout asks for the website; the paid session brings it back through client_reference_id.
- A test purchase acts as if Stripe said "paid", with no invoice and no email, and returns the link.
- `needs_setup` is decided by the business, not by a flag in one browser tab.
"""
from __future__ import annotations

import asyncio
import os
import pathlib

import asyncpg
import pytest
from httpx import ASGITransport, AsyncClient

from app import db, owner_auth, platform_billing
from app.config import get_settings
from app.main import app
from app.routers.owner_portal import needs_setup

DSN = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")
SCHEMA = (pathlib.Path(__file__).resolve().parents[2] / "api" / "app" / "schema.sql").read_text()
ADMIN = "fixture-admin-only"


def run(fn):
    async def wrapper():
        pool = await asyncpg.create_pool(DSN, min_size=1, max_size=4)
        async with pool.acquire() as conn:
            await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            await conn.execute(SCHEMA.replace("__DIM__", "384"))
        db._pool = pool
        try:
            await fn(pool)
        finally:
            await pool.close()
            db._pool = None
    asyncio.run(wrapper())


def client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def test_a_new_business_needs_setup_and_a_finished_one_does_not():
    assert needs_setup([], None, {"identity": False, "knowledge_docs": 0}) is True
    # A name and a website alone is what checkout gives; it is not "set up" yet.
    assert needs_setup([], None, {"identity": True, "knowledge_docs": 0}) is True
    assert needs_setup(["identity"], None, {"identity": False, "knowledge_docs": 0}) is False
    assert needs_setup([], "2026-12-04T00:00:00+00:00", {"identity": False, "knowledge_docs": 0}) is False
    # An established client (name, website, pages read) is never pushed back into setup.
    assert needs_setup([], None, {"identity": True, "knowledge_docs": 4}) is False


@needs_db
def test_test_purchase_makes_a_business_with_its_website_and_no_invoice_or_email(monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_token", ADMIN)

    async def go(pool):
        body = {"business": "ACME Construction", "website": "acme-construction.example",
                "email": "Owner@Acme.example"}
        async with client() as c:
            first = await c.post("/admin/billing/test-purchase", json=body, headers={"X-Admin-Token": ADMIN})
            second = await c.post("/admin/billing/test-purchase", json=body, headers={"X-Admin-Token": ADMIN})
            refused = await c.post("/admin/billing/test-purchase", json=body)
        assert first.status_code == 200, first.text
        data = first.json()
        assert data["slug"] == "test-acme-construction"
        assert data["site_url"] == "https://acme-construction.example"
        assert "#invite=" in data["invitation_url"]
        # A second run is a second business, never the first one's.
        assert second.json()["slug"] == "test-acme-construction-2"
        assert refused.status_code in (401, 422)
        assert await pool.fetchval("SELECT count(*) FROM platform_invoices") == 0
        assert await pool.fetchval("SELECT count(*) FROM outbox") == 0
        tenant = await pool.fetchrow("SELECT * FROM tenants WHERE slug='test-acme-construction'")
        assert tenant["notify_email"] == "owner@acme.example"
        # The returned link signs the owner in, and that owner is sent to Setup.
        session = await owner_auth.accept_invite(data["invitation_url"].split("#invite=")[1])
        async with client() as c:
            progress = await c.get("/owner/onboarding/progress",
                                   headers={"Authorization": "Bearer " + session["access_token"]})
        assert progress.json()["needs_setup"] is True
    run(go)


@needs_db
def test_a_paid_checkout_carries_the_website_asked_before_payment():
    async def go(pool):
        async with client() as c:
            bad = await c.post("/api/checkout-intent", json={"business": "Kiwi Plumbing", "website": "not a site"})
            good = await c.post("/api/checkout-intent",
                                json={"business": "Kiwi Plumbing", "website": "kiwiplumbing.example"})
        assert bad.status_code == 400
        ref = good.json()["ref"]
        assert ref.startswith("ci_")
        session = {"id": "cs_test_1", "payment_status": "paid", "amount_total": 19900, "currency": "usd",
                   "client_reference_id": ref,
                   "customer_details": {"email": "owner@kiwiplumbing.example", "name": "Kim",
                                        "address": {"country": "NZ"}}}
        invoice = await platform_billing.handle_checkout(session, "evt_1")
        tenant = await pool.fetchrow("SELECT * FROM tenants WHERE id=$1", invoice["tenant_id"])
        assert tenant["name"] == "Kiwi Plumbing"
        assert tenant["site_url"] == "https://kiwiplumbing.example"
    run(go)


@needs_db
def test_a_stripe_custom_field_website_is_used_when_there_is_no_reference():
    async def go(pool):
        found = await platform_billing.intent_for(
            {"custom_fields": [{"key": "website", "text": {"value": "builder.example"}}]})
        assert found["website"] == "https://builder.example"
    run(go)
