"""Accounting two-way sync: Xero and QuickBooks Online.

Out (already in integrations.py for Xero; here for QuickBooks): new customers -> contacts, accepted quotes -> invoices.
In (new, both): contacts changed in the accounting system are pulled into our customers (through crm_sync, same
loop guard); an invoice that is PAID in the accounting system marks ours paid (once; a `paidsync` link records it).
Free developer sandboxes only: QuickBooks uses `sandbox-quickbooks.api.intuit.com` unless QUICKBOOKS_ENVIRONMENT=production.
Tested against fakes; no live Xero or QuickBooks call has been made (needs our developer-app credentials).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from urllib.parse import quote as urlquote

from fastapi import APIRouter, Depends, HTTPException

from . import crm_sync, db, integrations, owner_auth
from .config import get_settings

log = logging.getLogger("concierge.accounting")
router = APIRouter(prefix="/owner/integrations", tags=["accounting"])
XERO = "https://api.xero.com/api.xro/2.0"


# ---- shared: mark our invoice paid ------------------------------------------------------------
async def mark_paid(tenant_id, provider: str, qid: str) -> bool:
    """The accounting system says this quote's invoice is paid: record it once. Returns True if newly marked."""
    if await crm_sync.link_get(tenant_id, provider, "paidsync", qid):
        return False
    inv = await db.pool().fetchrow(
        "SELECT id,total_cents,currency FROM invoices WHERE tenant_id=$1 AND quotation_id=$2::uuid", tenant_id, qid)
    if not inv:
        return False
    if not await db.pool().fetchval("SELECT 1 FROM invoice_payments WHERE invoice_id=$1 AND status='paid'", inv["id"]):
        await db.pool().execute(
            "INSERT INTO invoice_payments(tenant_id,invoice_id,kind,method,amount_cents,currency,status,paid_at) "
            "VALUES($1,$2,'full','bank_transfer',$3,$4,'paid',now())", tenant_id, inv["id"], inv["total_cents"], inv["currency"])
    await db.pool().execute(
        "UPDATE quotations SET payment_status='paid', payment_confirmed_at=COALESCE(payment_confirmed_at, now()) "
        "WHERE id=$1::uuid AND tenant_id=$2", qid, tenant_id)
    await crm_sync.link_put(tenant_id, provider, "paidsync", qid, "paid")
    return True


# ---- Xero -------------------------------------------------------------------------------------
async def _xero_call(tenant_id, method: str, path: str, headers: dict | None = None):
    creds = await integrations._fresh(tenant_id, "xero")
    r = await integrations.http(method, XERO + path, headers={
        "Authorization": "Bearer " + creds["access_token"], "xero-tenant-id": creds["xero_tenant_id"],
        "Accept": "application/json", **(headers or {})})
    if r.status_code >= 300:
        raise RuntimeError(f"Xero {method} {path.split('?')[0]} failed (HTTP {r.status_code})")
    return r.json()


def _xero_ms(raw) -> int:
    m = re.search(r"(\d{10,})", str(raw or ""))
    return int(m.group(1)) if m else 0


def _xero_phone(c: dict) -> str:
    for ph in c.get("Phones") or []:
        if ph.get("PhoneNumber"):
            return f"{ph.get('PhoneCountryCode', '')}{ph.get('PhoneAreaCode', '')}{ph['PhoneNumber']}".replace("-", "").replace(" ", "")
    return ""


async def xero_list_changed(tenant_id, since_ms: int) -> list[dict]:
    since = datetime.fromtimestamp(since_ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    data = await _xero_call(tenant_id, "GET", "/Contacts?page=1", headers={"If-Modified-Since": since})
    out = []
    for c in data.get("Contacts") or []:
        first, last = c.get("FirstName") or "", c.get("LastName") or ""
        out.append({"external_id": str(c["ContactID"]), "email": c.get("EmailAddress") or "", "phone": _xero_phone(c),
                    "company": "" if (first or last) else (c.get("Name") or ""), "first_name": first, "last_name": last,
                    "modified_ms": _xero_ms(c.get("UpdatedDateUTC"))})
    return out


async def xero_paid(tenant_id, ext_ids: list[str]) -> set[str]:
    if not ext_ids:
        return set()
    data = await _xero_call(tenant_id, "GET", "/Invoices?IDs=" + ",".join(ext_ids))
    return {str(i["InvoiceID"]) for i in data.get("Invoices") or [] if i.get("Status") == "PAID"}


class _XeroAdapter:
    provider = "xero"
    default_map = {"email": "EmailAddress", "phone": "PhoneNumber", "company": "Name", "first_name": "FirstName", "last_name": "LastName"}
    list_changed = staticmethod(xero_list_changed)

    @staticmethod
    async def push(tenant_id, event, payload):      # outbound stays in integrations._xero
        return None


# ---- QuickBooks Online ------------------------------------------------------------------------
def _qbo_base(creds: dict) -> str:
    host = "https://quickbooks.api.intuit.com" if get_settings().quickbooks_environment == "production" else "https://sandbox-quickbooks.api.intuit.com"
    return f"{host}/v3/company/{creds['realm_id']}"


async def _qbo_call(tenant_id, method: str, path: str, body: dict | None = None):
    creds = await integrations._fresh(tenant_id, "quickbooks")
    sep = "&" if "?" in path else "?"
    r = await integrations.http(method, _qbo_base(creds) + path + sep + "minorversion=70", headers={
        "Authorization": "Bearer " + creds["access_token"], "Accept": "application/json", "Content-Type": "application/json"},
        content=json.dumps(body) if body is not None else None)
    if r.status_code >= 300:
        raise RuntimeError(f"QuickBooks {method} {path.split('?')[0]} failed (HTTP {r.status_code})")
    return r.json()


def _qlit(v: str) -> str:
    return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"


def _qbo_rec(c: dict) -> dict:
    mod = c.get("MetaData", {}).get("LastUpdatedTime", "")
    try:
        ms = int(datetime.fromisoformat(mod.replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        ms = 0
    return {"external_id": str(c["Id"]), "email": (c.get("PrimaryEmailAddr") or {}).get("Address", ""),
            "phone": (c.get("PrimaryPhone") or {}).get("FreeFormNumber", "") or (c.get("Mobile") or {}).get("FreeFormNumber", ""),
            "company": c.get("CompanyName") or "", "first_name": c.get("GivenName") or "", "last_name": c.get("FamilyName") or "",
            "modified_ms": ms}


async def qbo_list_changed(tenant_id, since_ms: int) -> list[dict]:
    since = datetime.fromtimestamp(since_ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S-00:00")
    q = f"select * from Customer where MetaData.LastUpdatedTime >= {_qlit(since)} orderby MetaData.LastUpdatedTime maxresults 100"
    data = await _qbo_call(tenant_id, "GET", "/query?query=" + urlquote(q))
    return [_qbo_rec(c) for c in (data.get("QueryResponse") or {}).get("Customer") or []]


async def qbo_paid(tenant_id, ext_ids: list[str]) -> set[str]:
    paid = set()
    for i in ext_ids[:50]:
        inv = (await _qbo_call(tenant_id, "GET", f"/invoice/{int(i)}")).get("Invoice") or {}
        if float(inv.get("TotalAmt") or 0) > 0 and float(inv.get("Balance", 1)) == 0:
            paid.add(str(i))
    return paid


class _QboAdapter:
    provider = "quickbooks"
    default_map = {"email": "PrimaryEmailAddr", "phone": "PrimaryPhone", "company": "CompanyName", "first_name": "GivenName", "last_name": "FamilyName"}
    list_changed = staticmethod(qbo_list_changed)

    @staticmethod
    async def push(tenant_id, event, payload):
        return None


async def _qbo_customer(tenant_id, p: dict) -> str | None:
    """Linked, found by email, or created. Locked so two events for one person make one customer."""
    async with crm_sync.contact_lock(tenant_id, "quickbooks"):
        email, phone = (p.get("email") or "").strip(), (p.get("phone") or "").strip()
        name = integrations._name(p)
        key = p.get("case_key") or (f"email:{email}" if email else f"phone:{phone}" if phone else "")
        if not key:
            return None
        ext = await crm_sync.link_get(tenant_id, "quickbooks", "contact", key)
        if ext:
            return ext
        if email:
            q = f"select Id from Customer where PrimaryEmailAddr = {_qlit(email)}"
            found = ((await _qbo_call(tenant_id, "GET", "/query?query=" + urlquote(q))).get("QueryResponse") or {}).get("Customer") or []
            if found:
                ext = str(found[0]["Id"])
        if not ext:
            body = {"DisplayName": name}
            if email:
                body["PrimaryEmailAddr"] = {"Address": email}
            if phone:
                body["PrimaryPhone"] = {"FreeFormNumber": phone}
            try:
                ext = str((await _qbo_call(tenant_id, "POST", "/customer", body))["Customer"]["Id"])
            except RuntimeError:       # DisplayName must be unique in QuickBooks: retry once with a suffix
                body["DisplayName"] = f"{name} ({email or phone})"[:100]
                ext = str((await _qbo_call(tenant_id, "POST", "/customer", body))["Customer"]["Id"])
        await crm_sync.link_put(tenant_id, "quickbooks", "contact", key, ext)
        return ext


async def qbo_push(tenant_id, event: str, p: dict) -> None:
    if event in ("customer.created", "customer.enquiry"):
        if event == "customer.enquiry" and p.get("channel") == "chat" and not (p.get("name") or p.get("email") or p.get("phone")):
            return
        await _qbo_customer(tenant_id, p)
    elif event == "quote.accepted":
        qid = p.get("quote_id", "")
        if not qid or await crm_sync.link_get(tenant_id, "quickbooks", "invoice", qid):
            return
        c = p.get("contact") or {}
        cust = await _qbo_customer(tenant_id, {"name": c.get("name") or p.get("customer_name", ""), "email": c.get("email") or p.get("customer_email", ""),
                                               "phone": c.get("phone", ""), "company": c.get("company", "")})
        if not cust:
            return
        total = round((p.get("total_cents") or 0) / 100, 2)
        body = {"CustomerRef": {"value": cust}, "PrivateNote": f"Quote {p.get('number', '')}".strip(),
                "Line": [{"Amount": total, "DetailType": "SalesItemLineDetail",
                          "Description": f"Accepted quotation {p.get('number', '')}".strip(),
                          "SalesItemLineDetail": {"ItemRef": {"value": "1", "name": "Services"}, "Qty": 1, "UnitPrice": total}}]}
        inv = (await _qbo_call(tenant_id, "POST", "/invoice", body))["Invoice"]
        await crm_sync.link_put(tenant_id, "quickbooks", "invoice", qid, str(inv["Id"]))


# ---- payments in ------------------------------------------------------------------------------
PAID = {"xero": xero_paid, "quickbooks": qbo_paid}


async def sync_payments(tenant_id, provider: str) -> dict:
    """Ask the accounting system which of the invoices we pushed are paid, and mark ours."""
    rows = await db.pool().fetch(
        "SELECT local_key, external_id FROM integration_links l WHERE tenant_id=$1 AND provider=$2 AND kind='invoice' "
        "AND NOT EXISTS (SELECT 1 FROM integration_links p WHERE p.tenant_id=l.tenant_id AND p.provider=l.provider "
        "AND p.kind='paidsync' AND p.local_key=l.local_key) LIMIT 100", tenant_id, provider)
    if not rows:
        return {"checked": 0, "marked_paid": 0}
    by_ext = {r["external_id"]: r["local_key"] for r in rows}
    try:
        paid = await PAID[provider](tenant_id, list(by_ext))
    except Exception as exc:  # noqa: BLE001
        await db.pool().execute("UPDATE tenant_integrations SET last_error=$3 WHERE tenant_id=$1 AND provider=$2",
                                tenant_id, provider, f"payment sync failed: {exc}"[:200])
        return {"checked": len(rows), "marked_paid": 0, "error": type(exc).__name__}
    n = 0
    for ext in paid:
        n += 1 if await mark_paid(tenant_id, provider, by_ext[ext]) else 0
    return {"checked": len(rows), "marked_paid": n}


async def sync_payments_all() -> None:
    for provider in PAID:
        for r in await db.pool().fetch("SELECT tenant_id FROM tenant_integrations WHERE provider=$1 AND status='connected'", provider):
            await sync_payments(r["tenant_id"], provider)


@router.post("/{provider}/sync-payments")
async def sync_payments_now(provider: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    if provider not in PAID:
        raise HTTPException(404, "No payment sync for that integration")
    if not await db.pool().fetchval("SELECT 1 FROM tenant_integrations WHERE tenant_id=$1 AND provider=$2 AND status='connected'", user["tenant_id"], provider):
        raise HTTPException(409, "Connect it first")
    return await sync_payments(user["tenant_id"], provider)


crm_sync.register(_XeroAdapter)
crm_sync.register(_QboAdapter)
