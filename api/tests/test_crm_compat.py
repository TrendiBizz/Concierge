"""CRM compatibility: each major CRM's own export columns import correctly, our export imports into each CRM's column shape,
the write API is scope-gated and idempotent, and the support matrix does not over-claim."""
import asyncio

import httpx
import pytest

from app import integrations, portability
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")

EXPORTS = {   # header -> (row, expected name, phone, email)
    "hubspot": ("First Name,Last Name,Email,Phone Number,Mobile Phone Number,Company Name,Record ID", "Hana,Lee,hana@x.co,0211111111,0212222222,Lee Ltd,501", "Hana Lee", "0211111111", "hana@x.co"),
    "salesforce": ("FirstName,LastName,Email,MobilePhone,Account Name,Id", "Hana,Lee,hana@x.co,0211111111,Lee Ltd,003A", "Hana Lee", "0211111111", "hana@x.co"),
    "pipedrive": ("Person - Name,Person - Email,Person - Phone,Person - Organization,Person - ID", "Hana Lee,hana@x.co,0211111111,Lee Ltd,7", "Hana Lee", "0211111111", "hana@x.co"),
    "zoho": ("First Name,Last Name,Email,Mobile,Account Name,Record Id", "Hana,Lee,hana@x.co,0211111111,Lee Ltd,9", "Hana Lee", "0211111111", "hana@x.co"),
    "xero": ("ContactName,EmailAddress,PhoneNumber", "Hana Lee,hana@x.co,0211111111", "Hana Lee", "0211111111", "hana@x.co"),
    "jobber": ("First name,Last name,Company name,Email,Phone number", "Hana,Lee,Lee Ltd,hana@x.co,0211111111", "Hana Lee", "0211111111", "hana@x.co"),
    "servicem8": ("Name,Email,Mobile", "Hana Lee,hana@x.co,0211111111", "Hana Lee", "0211111111", "hana@x.co"),
}


def test_each_crm_export_parses():
    for crm, (header, row, name, phone, email) in EXPORTS.items():
        got = portability.parse_import(f"{header}\n{row}\n")[0]
        assert (got["name"], got["phone"], got["email"]) == (name, phone, email), crm
    hub = portability.parse_import(f"{EXPORTS['hubspot'][0]}\n{EXPORTS['hubspot'][1]}\n")[0]
    assert hub["extra"] == "0212222222" and hub["company"] == "Lee Ltd" and hub["external_id"] == "501"   # second number kept, not dropped


def test_our_export_has_each_crms_columns():
    contacts = [{"display_name": "Hana Lee", "primary_email": "hana@x.co", "primary_phone": "+64211111111"},
                {"display_name": "Cher", "primary_email": "", "primary_phone": "+64212222222"}]
    for crm, cols in portability.CRM_EXPORTS.items():
        lines = portability.to_crm_csv(contacts, crm).strip().splitlines()
        assert lines[0].split(",") == cols and len(lines) == 3, crm
        assert portability.parse_import("\n".join(lines))[0]["phone"] == "+64211111111", crm            # round trip through the same importer
    assert portability.to_crm_csv(contacts, "salesforce").splitlines()[2].startswith(",Cher,")   # last name never blank: a lone name goes in LastName
    with pytest.raises(ValueError):
        portability.to_crm_csv(contacts, "nope")


def test_write_api_scope_idempotent_and_isolated():
    async def run():
        from app import main as app_main
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            async with _client(a) as c:
                rd = (await c.post("/owner/api-keys", json={"name": "r"})).json()
                wr = (await c.post("/owner/api-keys", json={"name": "w", "scope": "write"})).json()
                assert rd["scope"] == "read" and wr["scope"] == "write"
                assert (await c.post("/owner/api-keys", json={"name": "x", "scope": "admin"})).status_code == 422
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://test") as p:
                H = lambda k: {"Authorization": f"Bearer {k['key']}"}
                one = {"first_name": "Hana", "last_name": "Lee", "email": "hana@x.co", "phone": "0211111111", "external_id": "501", "crm": "hubspot"}
                assert (await p.post("/api/v1/contacts", json=one)).status_code == 401
                assert (await p.post("/api/v1/contacts", json=one, headers=H(rd))).status_code == 403              # read key cannot write
                r1 = (await p.post("/api/v1/contacts", json=one, headers=H(wr))).json()
                assert r1["ok"] == 1 and r1["results"][0]["case_key"]
                r2 = (await p.post("/api/v1/contacts", json={"contacts": [one, {"name": "Nobody"}]}, headers=H(wr))).json()
                assert (r2["ok"], r2["skipped"]) == (1, 1) and r2["results"][0]["case_key"] == r1["results"][0]["case_key"]   # same person, no duplicate
                assert await pool.fetchval("SELECT count(*) FROM customer_cases WHERE tenant_id=$1", a) == 1
                assert await pool.fetchval("SELECT external_id FROM integration_links WHERE tenant_id=$1 AND provider='hubspot'", a) == "501"
                await p.post("/api/v1/contacts", json={**one, "external_id": "777"}, headers=H(wr))                  # CRM re-keyed the record
                assert await pool.fetchval("SELECT external_id FROM integration_links WHERE tenant_id=$1 AND provider='hubspot'", a) == "777"
                got = (await p.get("/api/v1/contacts", headers=H(rd))).json()["contacts"]
                assert [x["display_name"] for x in got] == ["Hana Lee"]
                assert await pool.fetchval("SELECT count(*) FROM customer_cases WHERE tenant_id=$1", b) == 0         # other tenant untouched
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_matrix_does_not_overclaim():
    assert {k for k, v in integrations.CRM_SUPPORT.items() if v["level"] == "native"} == set(integrations.PROVIDERS)   # native only where a connector exists
    assert all(v["level"] == "bridge" for k, v in integrations.CRM_SUPPORT.items() if k not in integrations.PROVIDERS)
    assert any("two-way" in x for x in integrations.CRM_NOT_BUILT)
    assert {k for k, v in integrations.CRM_SUPPORT.items() if v["csv"]} >= set(portability.CRM_EXPORTS) - {"xero"} | {"xero"}
