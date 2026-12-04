"""Add-ons catalogue: honest build status, request/enable lifecycle, spend approval recorded, nothing charged, enforcement is opt-in."""
import asyncio

import pytest

from app import addons, meta_inbound, crypto_vault
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")
ADMIN = {"X-Admin-Token": "adm"}


def test_catalogue_is_complete_and_honest():
    names = {c["name"] for c in addons.CATALOGUE.values()}
    for want in ("AI Employee", "Branded client portal", "Online listings", "Premium support", "SEO", "WhatsApp"):
        assert want in names
    assert len(names) == 6                                               # the six not-built add-ons were removed (Jo, 2026-12-05)
    for k, c in addons.CATALOGUE.items():
        assert c["provisioning"] in ("included", "operator", "purchase") and c["build"] in ("built", "partial", "not_built")
        if c["provisioning"] == "purchase":
            assert c["build"] == "not_built" and c["missing"]            # nothing that costs money is claimed as available
        assert c["build"] != "not_built"                                 # unbuilt things are not listed at all


def test_lifecycle_and_enforcement(monkeypatch):
    monkeypatch.setattr("app.security.get_settings", lambda: type("S", (), {"admin_token": "adm"})())
    monkeypatch.setattr(meta_inbound, "is_enabled", lambda: True)

    async def run():
        import httpx
        from app import main as app_main
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            slug = await pool.fetchval("SELECT slug FROM tenants WHERE id=$1", a)
            async with _client(a) as c:
                items = {i["key"]: i for i in (await c.get("/owner/addons")).json()["addons"]}
                assert len(items) == 6 and not {"hipaa","hosting","dedicated_email_ip","premium_prospecting","white_label_app","domain_purchasing"} & set(items) and items["ai_employee"]["status"] == "included" and items["whatsapp"]["status"] == "off"
                monkeypatch.setitem(addons.CATALOGUE["premium_support"], "build", "not_built")     # no catalogue item is unbuilt now; fake one to keep the guard tested
                assert (await c.get("/owner/addons")).json()["addons"][5]["can_request"] is False and items["whatsapp"]["can_request"] is True
                assert (await c.post("/owner/addons/premium_support/request")).status_code == 409   # not built: honest refusal
                assert (await c.post("/owner/addons/ai_employee/request")).status_code == 409     # already included
                assert (await c.post("/owner/addons/nope/request")).status_code == 404
                assert (await c.post("/owner/addons/whatsapp/request")).json()["status"] == "requested"
                lead = str(await pool.fetchval("INSERT INTO leads(tenant_id,name,phone,message,source_key,consent_whatsapp) VALUES($1,'Ann','+64211234567','hi','k',true) RETURNING id", a))
                send = lambda: c.post("/owner/whatsapp/send", json={"lead_id": lead, "template_name": "t"})
                assert (await send()).status_code == 200                                          # enforcement is OFF by default: nothing changes
                monkeypatch.setattr(addons, "is_enforced", lambda: True)
                await pool.execute("DELETE FROM whatsapp_outbound")
                assert (await send()).status_code == 402                                          # enforced and only requested: blocked
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://test") as adm:
                assert (await adm.get("/admin/addons/requests")).status_code == 401
                assert [r["slug"] for r in (await adm.get("/admin/addons/requests", headers=ADMIN)).json()] == [slug]
                assert (await adm.post(f"/admin/tenants/{slug}/addons/premium_support/enable", headers=ADMIN, json={})).status_code == 409   # not built
                en = (await adm.post(f"/admin/tenants/{slug}/addons/whatsapp/enable", headers=ADMIN, json={})).json()
                assert en["status"] == "enabled" and en["charged"] is False
                # a built add-on that costs money cannot be enabled without naming who approved the spend
                monkeypatch.setitem(addons.CATALOGUE["seo"], "provisioning", "purchase")
                assert (await adm.post(f"/admin/tenants/{slug}/addons/seo/enable", headers=ADMIN, json={})).status_code == 400
                assert (await adm.post(f"/admin/tenants/{slug}/addons/seo/enable", headers=ADMIN, json={"approved_by": "Jo"})).status_code == 200
                assert await pool.fetchval("SELECT approved_by FROM tenant_addons WHERE tenant_id=$1 AND addon_key='seo'", a) == "Jo"
                assert (await adm.post("/admin/tenants/nobody/addons/whatsapp/enable", headers=ADMIN, json={})).status_code == 404
            async with _client(a) as c:
                assert (await send()).status_code == 200                                          # enabled: allowed again
                assert {i["key"]: i["status"] for i in (await c.get("/owner/addons")).json()["addons"]}["whatsapp"] == "enabled"
            async with _client(b) as c:
                assert {i["key"]: i["status"] for i in (await c.get("/owner/addons")).json()["addons"]}["whatsapp"] == "off"   # other business unaffected
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://test") as adm:
                await adm.post(f"/admin/tenants/{slug}/addons/whatsapp/disable", headers=ADMIN)
            async with _client(a, role="editor") as c:
                assert (await c.post("/owner/addons/whatsapp/request")).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
