"""A2P registration helper: checklist catches the usual carrier rejections, packet only when ready, status lifecycle, locking,
tenant isolation, owner-only. Nothing is submitted anywhere."""
import asyncio

import pytest

from app import a2p_registration as a2p
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")

GOOD = {"legal_name": "Acme Plumbing LLC", "business_type": "llc", "tax_id": "12-3456789", "website": "https://acme.example.com",
        "address": "12 Main Street, Austin, TX 78701", "contact_name": "Sam Jones", "contact_email": "sam@acme.example.com",
        "contact_phone": "+1 512 555 0100", "use_case": "customer_care",
        "campaign_description": "Acme texts customers who enquired: replies, appointment confirmations and reminders.",
        "sample_messages": ["Hi Sam, Acme can come Tuesday at 10am. Reply YES to confirm. Reply STOP to opt out.",
                            "Acme reminder: your appointment is tomorrow at 10am."],
        "opt_in_description": "Customers enter their number on our contact form and tick a box agreeing to receive texts about their job.",
        "opt_in_url": "https://acme.example.com/contact", "privacy_url": "https://acme.example.com/privacy", "terms_url": "https://acme.example.com/terms"}


def _failing(d):
    return {c["key"] for c in a2p.checks(d, "Acme") if not c["ok"]}


def test_checks_catch_common_rejections():
    assert _failing(GOOD) == set()
    cases = {
        "tax_id": {"tax_id": "123"}, "website": {"website": "http://acme.example.com"}, "no_prohibited": {"campaign_description": "We sell cannabis accessories and text customers offers."},
        "no_shorteners": {"sample_messages": [GOOD["sample_messages"][0] + " https://bit.ly/x", GOOD["sample_messages"][1]]},
        "sample_opt_out": {"sample_messages": ["Hi Sam, Acme can come Tuesday at 10am.", "Acme reminder: appointment tomorrow 10am."]},
        "sample_business_name": {"sample_messages": ["Hi Sam, we can come Tuesday at 10am. Reply STOP to opt out.", "Reminder: your appointment is tomorrow."]},
        "sample_count": {"sample_messages": [GOOD["sample_messages"][0]]}, "privacy_terms": {"terms_url": ""}, "opt_in_url": {"opt_in_url": "acme.com/contact"},
        "contact": {"contact_phone": "12"}, "use_case": {"use_case": "spam"},
    }
    for key, change in cases.items():
        assert key in _failing({**GOOD, **change}), key
    assert _failing({**GOOD, "business_type": "sole_proprietor", "tax_id": ""}) == set()      # sole prop needs no EIN


def test_lifecycle_and_locking():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            async with _client(a) as c:
                v = (await c.get("/owner/a2p")).json()
                assert v["status"] == "draft" and not v["ready"] and v["data"]["legal_name"] == "Acme"      # prefilled from the business
                assert "Acme" in v["suggestion"]["sample_messages"][0]
                assert (await c.get("/owner/a2p/packet")).status_code == 409                               # not ready: no packet
                assert (await c.post("/owner/a2p/submitted", json={})).status_code == 409
                saved = (await c.put("/owner/a2p", json={**GOOD, "terms_url": ""})).json()
                assert saved["status"] == "draft" and not saved["ready"]
                saved = (await c.put("/owner/a2p", json=GOOD)).json()
                assert saved["status"] == "ready" and saved["ready"]
                pk = await c.get("/owner/a2p/packet")
                text = pk.json()["packet"]
                assert pk.status_code == 200 and "Acme Plumbing LLC" in text and "12-3456789" in text and "STOP" in text
                assert (await c.post("/owner/a2p/result", json={"approved": True})).status_code == 409     # cannot approve before submitting
                sub = (await c.post("/owner/a2p/submitted", json={"provider_ref": "BN123"})).json()
                assert sub["status"] == "submitted" and sub["provider_ref"] == "BN123"
                assert (await c.put("/owner/a2p", json={**GOOD, "legal_name": "Changed"})).status_code == 409   # locked while with the carrier
                assert (await c.post("/owner/a2p/result", json={"approved": False})).status_code == 400          # reason required
                rej = (await c.post("/owner/a2p/result", json={"approved": False, "reason": "Opt-in page unreachable"})).json()
                assert rej["status"] == "ready" and rej["rejection_reason"] == "Opt-in page unreachable"        # editable again, reason kept
                await c.put("/owner/a2p", json=GOOD)
                await c.post("/owner/a2p/submitted", json={})
                ok = (await c.post("/owner/a2p/result", json={"approved": True})).json()
                assert ok["status"] == "approved" and ok["rejection_reason"] == ""
                assert (await c.put("/owner/a2p", json=GOOD)).status_code == 409
            async with _client(b) as c:
                other = (await c.get("/owner/a2p")).json()
                assert other["status"] == "draft" and other["data"]["legal_name"] == "Other"
            async with _client(a, role="editor") as c:
                assert (await c.put("/owner/a2p", json=GOOD)).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
