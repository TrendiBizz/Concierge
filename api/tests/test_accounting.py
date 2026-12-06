"""Xero and QuickBooks two-way: contacts in, invoices out, paid status back. FAKE vendor servers, no live call."""
from __future__ import annotations

import json
import time

import httpx
import pytest

from app import accounting, crm_sync, integrations
from app.config import get_settings
from tests.test_crm_hubspot import needs_db, run
from tests.test_crm_owner_tools import _client
from tests.test_jobs import QUOTE


class FakeAcct:
    def __init__(self):
        self.calls = []
        self.xero_contacts = {}
        self.xero_invoices = {}
        self.qbo_customers = {}
        self.qbo_invoices = {}
        self.n = 0

    def _id(self):
        self.n += 1
        return str(self.n)

    async def __call__(self, method, url, **kw):
        self.calls.append((method, url))
        body = json.loads(kw["content"]) if kw.get("content") else {}
        if "identity.xero.com" in url or "oauth.platform.intuit.com" in url:
            return httpx.Response(200, json={"access_token": "t2", "refresh_token": "r2", "expires_in": 1800})
        if "api.xero.com/api.xro/2.0/Contacts" in url:
            if method == "POST":
                c = body["Contacts"][0]
                cid = self._id()
                self.xero_contacts[cid] = {**c, "ContactID": cid, "UpdatedDateUTC": f"/Date({int(time.time()*1000)}+0000)/"}
                return httpx.Response(200, json={"Contacts": [self.xero_contacts[cid]]})
            return httpx.Response(200, json={"Contacts": list(self.xero_contacts.values())})
        if "api.xero.com/api.xro/2.0/Invoices" in url:
            if method == "POST":
                iid = self._id()
                self.xero_invoices[iid] = {**body["Invoices"][0], "InvoiceID": iid, "Status": "DRAFT"}
                return httpx.Response(200, json={"Invoices": [self.xero_invoices[iid]]})
            ids = url.split("IDs=")[1].split(",")
            return httpx.Response(200, json={"Invoices": [self.xero_invoices[i] for i in ids if i in self.xero_invoices]})
        if "sandbox-quickbooks.api.intuit.com" in url:
            path = url.split("/company/")[1].split("?")[0].split("/", 1)[1]
            if path == "query":
                from urllib.parse import parse_qs, urlparse
                q = parse_qs(urlparse(url).query)["query"][0]
                if "PrimaryEmailAddr =" in q:
                    em = q.split("'")[1]
                    hits = [{"Id": k} for k, v in self.qbo_customers.items() if v.get("PrimaryEmailAddr", {}).get("Address") == em]
                    return httpx.Response(200, json={"QueryResponse": {"Customer": hits}})
                return httpx.Response(200, json={"QueryResponse": {"Customer": list(self.qbo_customers.values())}})
            if path == "customer":
                cid = self._id()
                self.qbo_customers[cid] = {**body, "Id": cid, "MetaData": {"LastUpdatedTime": "2026-12-06T01:00:00Z"}}
                return httpx.Response(200, json={"Customer": self.qbo_customers[cid]})
            if path == "invoice" and method == "POST":
                iid = self._id()
                self.qbo_invoices[iid] = {**body, "Id": iid, "TotalAmt": body["Line"][0]["Amount"], "Balance": body["Line"][0]["Amount"]}
                return httpx.Response(200, json={"Invoice": self.qbo_invoices[iid]})
            if path.startswith("invoice/"):
                return httpx.Response(200, json={"Invoice": self.qbo_invoices[path.split("/")[1]]})
        return httpx.Response(404, json={})

    def posts(self, frag):
        return [u for m, u in self.calls if m == "POST" and frag in u]


async def _connect(pool, monkeypatch, provider):
    s = get_settings()
    for k in ("xero_client_id", "xero_client_secret", "quickbooks_client_id", "quickbooks_client_secret"):
        monkeypatch.setattr(s, k, "x", raising=False)
    t = await pool.fetchval("INSERT INTO tenants(slug,name,public_key) VALUES('ac','Acme','pk_ac') RETURNING id")
    creds = {"access_token": "tok", "refresh_token": "r", "expires_at": int(time.time()) + 3000}
    creds.update({"xero_tenant_id": "xt"} if provider == "xero" else {"realm_id": "123"})
    await integrations._save(t, provider, creds)
    fake = FakeAcct()
    monkeypatch.setattr(integrations, "http", fake)
    return t, fake


async def _accepted_quote(t):
    """A real accepted quote + invoice made through the owner API BEFORE any accounting system is connected."""
    async with _client(t) as c:
        q = (await c.post("/owner/crm/quotations", json=QUOTE)).json()
        q = (await c.post(f"/owner/crm/quotations/{q['id']}/status", json={"status": "reviewed", "version": q["version"]})).json()
        await c.post(f"/owner/crm/quotations/{q['id']}/status", json={"status": "accepted", "version": q["version"]})
    return q["id"]


@needs_db
def test_xero_contacts_in_invoice_out_paid_back(monkeypatch):
    async def go(pool):
        t, fake = await _connect(pool, monkeypatch, "xero")
        qid = await _accepted_quote(t)
        qrow = await pool.fetchrow("SELECT * FROM quotations WHERE id=$1::uuid", qid)
        # contacts IN: a person created in Xero becomes a customer, and is not pushed back
        fake.xero_contacts["900"] = {"ContactID": "900", "Name": "Hana Kim", "FirstName": "Hana", "LastName": "Kim",
                                     "EmailAddress": "hana@x.co", "Phones": [{"PhoneNumber": "21222222", "PhoneCountryCode": "+64"}],
                                     "UpdatedDateUTC": f"/Date({int(time.time()*1000)}+0000)/"}
        r = await crm_sync.pull_tenant(t, "xero")
        assert r["created"] == 1
        case = await pool.fetchrow("SELECT * FROM customer_cases WHERE primary_email='hana@x.co'")
        assert case["display_name"] == "Hana Kim"
        before = len(fake.posts("/Contacts"))
        await integrations.dispatch(t, "customer.created", {"case_key": case["case_key"], "name": "Hana Kim", "email": "hana@x.co"})
        assert len(fake.posts("/Contacts")) == before                         # already linked: no echo
        assert (await crm_sync.pull_tenant(t, "xero"))["created"] == 0
        # invoice OUT then PAID back
        payload = {"quote_id": qid, "number": "Q1", "total_cents": qrow["total_cents"], "contact": {"name": "Ann Lee", "email": "ann@example.com"}}
        await integrations.dispatch(t, "quote.accepted", payload)
        await integrations.dispatch(t, "quote.accepted", payload)
        assert len(fake.posts("/Invoices")) == 1                              # idempotent
        assert (await accounting.sync_payments(t, "xero")) == {"checked": 1, "marked_paid": 0}
        for i in fake.xero_invoices.values():
            i["Status"] = "PAID"
        assert (await accounting.sync_payments(t, "xero"))["marked_paid"] == 1
        assert await pool.fetchval("SELECT payment_status FROM quotations WHERE id=$1::uuid", qid) == "paid"
        assert await pool.fetchval("SELECT count(*) FROM invoice_payments WHERE status='paid' AND tenant_id=$1", t) == 1
        assert (await accounting.sync_payments(t, "xero"))["checked"] == 0    # recorded, never repeated
        assert await pool.fetchval("SELECT count(*) FROM invoice_payments WHERE status='paid' AND tenant_id=$1", t) == 1
    run(go)


@needs_db
def test_quickbooks_sandbox_out_in_and_paid(monkeypatch):
    async def go(pool):
        t, fake = await _connect(pool, monkeypatch, "quickbooks")
        await integrations._save(t, "quickbooks", {"access_token": "tok", "refresh_token": "r", "expires_at": int(time.time()) + 3000, "realm_id": "123"})
        # (quote made while connected would race the spawned dispatch, so disconnect, accept, reconnect)
        await pool.execute("UPDATE tenant_integrations SET status='disconnected'")
        qid = await _accepted_quote(t)
        await pool.execute("UPDATE tenant_integrations SET status='connected'")
        qrow = await pool.fetchrow("SELECT * FROM quotations WHERE id=$1::uuid", qid)
        # out: customer once (two events), invoice once
        p = {"case_key": "email:ann@example.com", "name": "Ann Lee", "email": "ann@example.com", "phone": "+6421111222"}
        await integrations.dispatch(t, "customer.created", p)
        await integrations.dispatch(t, "customer.enquiry", {**p, "channel": "form"})
        assert len(fake.posts("/customer")) == 1
        await integrations.dispatch(t, "quote.accepted", {"quote_id": qid, "number": "Q1", "total_cents": qrow["total_cents"],
                                                          "contact": {"name": "Ann Lee", "email": "ann@example.com"}})
        await integrations.dispatch(t, "quote.accepted", {"quote_id": qid, "number": "Q1", "total_cents": qrow["total_cents"],
                                                          "contact": {"name": "Ann Lee", "email": "ann@example.com"}})
        assert len(fake.posts("/invoice")) == 1 and len(fake.posts("/customer")) == 1
        assert all("sandbox-quickbooks" in u for _, u in fake.calls if "quickbooks" in u)     # sandbox, never production
        # in: customer made in QuickBooks becomes a customer
        fake.qbo_customers["77"] = {"Id": "77", "GivenName": "Cy", "FamilyName": "Dee", "PrimaryEmailAddr": {"Address": "cy@d.co"},
                                    "PrimaryPhone": {"FreeFormNumber": "+6421333444"}, "MetaData": {"LastUpdatedTime": "2026-12-06T02:00:00Z"}}
        assert (await crm_sync.pull_tenant(t, "quickbooks"))["created"] >= 1
        assert await pool.fetchval("SELECT display_name FROM customer_cases WHERE primary_email='cy@d.co'") == "Cy Dee"
        # paid back: balance 0 marks ours paid, once
        assert (await accounting.sync_payments(t, "quickbooks"))["marked_paid"] == 0
        for i in fake.qbo_invoices.values():
            i["Balance"] = 0
        assert (await accounting.sync_payments(t, "quickbooks"))["marked_paid"] == 1
        assert (await accounting.sync_payments(t, "quickbooks"))["checked"] == 0
        assert await pool.fetchval("SELECT payment_status FROM quotations WHERE id=$1::uuid", qid) == "paid"
        # failure never raises and is recorded
        async def boom(method, url, **kw):
            return httpx.Response(500, json={})
        monkeypatch.setattr(integrations, "http", boom)
        await pool.execute("DELETE FROM integration_links WHERE kind='paidsync'")
        r = await accounting.sync_payments(t, "quickbooks")
        assert r.get("error") == "RuntimeError" and "payment sync failed" in await pool.fetchval("SELECT last_error FROM tenant_integrations WHERE provider='quickbooks'")
    run(go)


def test_quickbooks_listed_and_oauth_url(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "quickbooks_client_id", "cid", raising=False)
    monkeypatch.setattr(s, "quickbooks_client_secret", "sec", raising=False)
    monkeypatch.setenv("ADMIN_TOKEN", "test-oauth-signing-secret")
    get_settings.cache_clear()
    s = get_settings()
    monkeypatch.setattr(s, "quickbooks_client_id", "cid", raising=False)
    monkeypatch.setattr(s, "quickbooks_client_secret", "sec", raising=False)
    assert integrations.available()["quickbooks"]["enabled"]
    url = integrations.authorize_url("t-1", "quickbooks")
    assert url.startswith("https://appcenter.intuit.com/connect/oauth2?") and "com.intuit.quickbooks.accounting" in url and "sec" not in url
    assert integrations.CRM_SUPPORT["quickbooks"]["level"] == "native" and "quickbooks" in crm_sync.ADAPTERS
