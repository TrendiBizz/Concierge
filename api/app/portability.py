"""Getting a customer's data out, and new activity in, when they already run their own CRM.

A business that lives in HubSpot, Pipedrive, Zoho or a spreadsheet must not be trapped here. Two
directions, both deliberately plain:

  out  ``export_contacts`` produces the whole customer list as JSON or CSV, addresses included,
       in a shape any CRM can import (one row per address, plus one row per customer).
  push ``emit`` queues an event when something happens, and ``deliver_pending`` sends it to the
       tenant's own endpoint signed with HMAC-SHA256, so their side can prove it came from us.

Nothing here decides what a customer's CRM means; it only refuses to lock their data up.
"""
import asyncio
import csv
import hashlib
import hmac
import io
import json
import logging
import time

import httpx

from . import crypto_vault, db, public_fetch

log = logging.getLogger("concierge.portability")

EVENTS = (
    "customer.created", "customer.enquiry", "quote.accepted",
    "appointment.booked", "appointment.rescheduled", "appointment.cancelled",
    "appointment.no_show", "appointment.completed", "call.completed", "webhook.test",
)
MAX_ATTEMPTS = 8
# Minutes to wait after the Nth failed attempt (capped at the last value): 1m, 5m, 15m, 1h, 3h, 6h...
BACKOFF_MINUTES = (1, 5, 15, 60, 180, 360, 720)

CUSTOMER_COLUMNS = ["case_key", "display_name", "primary_phone", "primary_email",
                    "addresses", "channels", "last_seen"]


async def export_contacts(tenant_id) -> list[dict]:
    """Every customer, with every address they can be reached at."""
    rows = await db.pool().fetch(
        """
        SELECT c.case_key, c.display_name, c.primary_phone, c.primary_email, c.updated_at,
               COALESCE((SELECT string_agg(DISTINCT e.channel, '|') FROM case_events e
                         WHERE e.case_id = c.id), '') AS channels,
               COALESCE((SELECT string_agg(a.kind || ':' || a.value, '|' ORDER BY a.kind, a.value)
                         FROM customer_addresses a WHERE a.case_id = c.id), '') AS addresses
        FROM customer_cases c
        WHERE c.tenant_id = $1
        ORDER BY c.display_name, c.created_at
        """,
        tenant_id,
    )
    out = []
    for r in rows:
        item = dict(r)
        item["channels"] = [c for c in (item["channels"] or "").split("|") if c]
        item["addresses"] = [a for a in (item["addresses"] or "").split("|") if a]
        item["last_seen"] = item["updated_at"].isoformat()
        item.pop("updated_at", None)
        out.append(item)
    return out


def to_csv(contacts: list[dict]) -> str:
    """One row per address, so a spreadsheet or any CRM importer keeps every way to reach them."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["customer", "case_key", "kind", "address", "channels", "last_seen"])
    for contact in contacts:
        name = contact.get("display_name") or contact.get("case_key") or ""
        addresses = contact.get("addresses") or []
        if not addresses:
            writer.writerow([name, contact.get("case_key", ""), "", "", "|".join(contact.get("channels", [])),
                             contact.get("last_seen", "")])
            continue
        for address in addresses:
            kind, _, value = address.partition(":")
            writer.writerow([name, contact.get("case_key", ""), kind, value,
                             "|".join(contact.get("channels", [])), contact.get("last_seen", "")])
    return buffer.getvalue()


def _norm(header: str) -> str:
    return "".join(ch for ch in (header or "").lower() if ch.isalnum())


# Column names the big CRMs export under (HubSpot, Salesforce, Pipedrive, Zoho, Xero, Jobber, ServiceM8, Google/Outlook contacts).
# Headers are normalised (lower case, letters and digits only), so "Person - Phone", "PersonPhone" and "person_phone" all match.
_PHONE = ("phone", "mobile", "mobilephone", "mobilenumber", "phonenumber", "telephone", "tel", "cell", "cellphone", "personphone",
          "personmobile", "workphone", "businessphone", "homephone", "phone1value", "phone2value", "phonedefault", "mainphone")
_EMAIL = ("email", "mail", "emailaddress", "personemail", "workemail", "email1value", "email2value", "primaryemail", "emailwork", "emailhome")
_NAME = ("name", "fullname", "customer", "contact", "displayname", "contactname", "personname", "contactfullname")
_FIRST = ("firstname", "givenname", "personfirstname")
_LAST = ("lastname", "surname", "familyname", "personlastname")
_COMPANY = ("company", "companyname", "organization", "organisation", "organizationname", "account", "accountname", "orgname", "personorganization")
_ID = ("id", "recordid", "contactid", "personid", "externalid", "hubspotid", "leadid")


def parse_import(text: str) -> list[dict]:
    """Parse a CSV a customer's own CRM exported (HubSpot, Salesforce, Pipedrive, Zoho, Xero, Jobber, ServiceM8, Google, Outlook).

    Forgiving about the header, strict about the data: phone-like and email-like columns are addresses (the first filled one is
    primary, the rest are kept as extra addresses), first + last name are joined, anything else is ignored rather than guessed at.
    """
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    rows = []
    for raw in reader:
        row = {_norm(k): (v or "").strip() for k, v in raw.items() if k}
        pick = lambda keys: [row[k] for k in keys if row.get(k)]
        phones = pick(_PHONE) + [v for k, v in row.items() if v and k not in _PHONE and any(t in k for t in ("phone", "mobile", "cell")) and "type" not in k]
        emails = pick(_EMAIL) + [v for k, v in row.items() if v and k not in _EMAIL and "email" in k and "type" not in k and "optin" not in k and "status" not in k]
        company = (pick(_COMPANY) or [""])[0]
        name = (pick(_NAME) or [""])[0] or " ".join(x for x in ((pick(_FIRST) or [""])[0], (pick(_LAST) or [""])[0]) if x) or company
        extra = [row.get("address", "") or row.get("addresses", "")] + phones[1:]
        rows.append({"name": name, "phone": phones[0] if phones else "", "email": emails[0] if emails else "",
                     "extra": ";".join(x for x in extra if x), "company": company, "external_id": (pick(_ID) or [""])[0]})
    return rows


async def import_contacts(tenant_id, rows: list[dict], default_cc: str = "1") -> dict:
    """Create or merge each person, and remember every address they gave us.

    Idempotent by construction: ``reconcile`` matches on any known address, so importing the same
    file twice updates rather than duplicating.
    """
    from . import casetimeline

    created, addresses, skipped = 0, 0, []
    for row in rows:
        phones = [p for p in str(row.get("extra", "")).split(";")] if row.get("extra") else []
        try:
            case = await casetimeline.reconcile(
                tenant_id, phone=row.get("phone", ""), email=row.get("email", ""),
                name=row.get("name", ""), company=row.get("company", ""), default_cc=default_cc,
                # Says where it came from, so the owner can tell an imported record from one the
                # customer gave us themselves.
                source="import")
        except Exception as exc:  # one bad row must not abandon the whole file
            skipped.append({"row": row, "reason": str(exc)[:120]})
            continue
        if not case:
            skipped.append({"row": row, "reason": "no usable phone or email"})
            continue
        created += 1
        for extra_phone in phones:
            try:
                await casetimeline.add_address(tenant_id, case["id"], kind="phone",
                                               value=extra_phone, label="imported",
                                               default_cc=default_cc)
                addresses += 1
            except ValueError:
                continue
        addresses += 1
    return {"contacts": created, "addresses": addresses, "skipped": skipped}


# ---------------------------------------------------------------- push side
async def set_webhook(tenant_id, url: str, secret: str) -> dict:
    clean_url = url.strip()
    public_fetch.validate_public_https_url(clean_url)
    enc_secret = crypto_vault.encrypt_text(secret, aad=f"webhook:{tenant_id}")
    await db.pool().execute(
        """
        INSERT INTO tenant_webhooks (tenant_id, url, secret, active) VALUES ($1,$2,$3,true)
        ON CONFLICT (tenant_id) DO UPDATE SET url=$2, secret=$3, active=true
        """,
        tenant_id, clean_url, enc_secret)
    return {"url": clean_url, "active": True}


async def get_webhook(tenant_id) -> dict | None:
    row = await db.pool().fetchrow(
        "SELECT url, active, created_at FROM tenant_webhooks WHERE tenant_id=$1", tenant_id)
    if not row:
        return None
    return {"url": row["url"], "active": row["active"],
            "created_at": row["created_at"].isoformat()}


async def delete_webhook(tenant_id) -> None:
    await db.pool().execute("DELETE FROM tenant_webhooks WHERE tenant_id=$1", tenant_id)


def signature(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


async def emit(tenant_id, event: str, payload: dict) -> None:
    """Queue an event. Never raises: a CRM hook must not break the customer's own conversation.

    The event goes to the tenant's own webhook (if any) and to any connected integration (Xero,
    ServiceM8, ...). Either side being absent is normal.
    """
    if event not in EVENTS:
        raise ValueError(f"Unsupported event: {event}")
    try:
        # No endpoint configured means no CRM to feed: do not queue rows nobody will collect.
        configured = await db.pool().fetchval(
            "SELECT 1 FROM tenant_webhooks WHERE tenant_id=$1 AND active", tenant_id)
        if configured:
            await db.pool().execute(
                "INSERT INTO webhook_events (tenant_id, event, payload) VALUES ($1,$2,$3::jsonb)",
                tenant_id, event, json.dumps(payload))
            from . import events as _events
            _events.spawn(deliver_pending(tenant_id))
    except Exception:
        log.exception("could not queue %s for tenant %s", event, tenant_id)
    try:
        from . import events as _events, integrations
        _events.spawn(integrations.dispatch(tenant_id, event, payload))
    except Exception:
        log.exception("could not dispatch %s to integrations for tenant %s", event, tenant_id)


async def deliver_pending(tenant_id, limit: int = 20) -> dict:
    """Send queued events to the tenant's endpoint, signed. Failures stay queued for a retry."""
    hook = await db.pool().fetchrow(
        "SELECT url, secret FROM tenant_webhooks WHERE tenant_id=$1 AND licence_access(tenant_id,'crm') AND active", tenant_id)
    if not hook:
        return {"sent": 0, "failed": 0, "reason": "no webhook configured"}
    rows = await db.pool().fetch(
        "UPDATE webhook_events SET next_attempt_at = now() + interval '5 minutes' "
        "WHERE id IN ("
        "  SELECT id FROM webhook_events "
        "   WHERE tenant_id=$1 AND delivered_at IS NULL AND attempts < $3 AND next_attempt_at <= now() "
        "   ORDER BY created_at LIMIT $2 FOR UPDATE SKIP LOCKED"
        ") RETURNING id, event, payload, attempts", tenant_id, limit, MAX_ATTEMPTS)
    sent = failed = 0
    async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
        for row in rows:
            # jsonb comes back as a JSON *string* from asyncpg. Nesting that string directly would
            # hand the customer's CRM `"data": "{...}"` -- a string where an object belongs -- so
            # decode it first. A test caught this by asserting on the delivered body, not the queue.
            payload = row["payload"]
            if isinstance(payload, str):
                payload = json.loads(payload)
            body = json.dumps({"event": row["event"], "data": payload,
                               "sent_at": int(time.time())}).encode()
            try:
                plain_secret = crypto_vault.decrypt_text(hook["secret"], aad=f"webhook:{tenant_id}", allow_plaintext=True)
                response = await public_fetch.post_public(
                    hook["url"],
                    content=body,
                    headers={"Content-Type": "application/json",
                             "X-Concierge-Event": row["event"],
                             "X-Concierge-Signature": signature(plain_secret, body)},
                    timeout=10.0,
                    client=client,
                )
                if response.status_code >= 300:
                    raise RuntimeError(f"HTTP {response.status_code}")
                await db.pool().execute(
                    "UPDATE webhook_events SET delivered_at=now(), attempts=attempts+1 WHERE id=$1",
                    row["id"])
                sent += 1
            except Exception as exc:
                delay = BACKOFF_MINUTES[min(row["attempts"], len(BACKOFF_MINUTES) - 1)]
                await db.pool().execute(
                    "UPDATE webhook_events SET attempts=attempts+1, last_error=$2, "
                    "next_attempt_at=now() + make_interval(mins => $3) WHERE id=$1",
                    row["id"], str(exc)[:200], delay)
                failed += 1
    return {"sent": sent, "failed": failed}


async def retry_all(limit_tenants: int = 50) -> int:
    """Background sweep: retry every tenant whose queued events are due. Returns events sent."""
    tenants = await db.pool().fetch(
        "SELECT DISTINCT we.tenant_id FROM webhook_events we "
        "JOIN tenant_webhooks tw ON tw.tenant_id = we.tenant_id AND tw.active "
        "WHERE we.delivered_at IS NULL AND we.attempts < $1 AND we.next_attempt_at <= now() LIMIT $2",
        MAX_ATTEMPTS, limit_tenants)
    total = 0
    for row in tenants:
        result = await deliver_pending(row["tenant_id"])
        total += result.get("sent", 0)
    return total


async def run_forever(stop: asyncio.Event, every: int = 60) -> None:
    while not stop.is_set():
        try:
            await retry_all()
        except Exception:  # noqa: BLE001 - try again next minute
            log.exception("webhook retry sweep failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=every)
        except asyncio.TimeoutError:
            pass


# ---------------------------------------------------------------- CRM-shaped export

CRM_EXPORTS = {   # crm -> (header row, row builder args: name parts / email / phone)
    "hubspot": ["First Name", "Last Name", "Email", "Phone Number"],
    "salesforce": ["FirstName", "LastName", "Email", "Phone"],
    "pipedrive": ["Person - Name", "Person - Email", "Person - Phone"],
    "zoho": ["First Name", "Last Name", "Email", "Mobile"],
    "xero": ["ContactName", "EmailAddress", "PhoneNumber"],
    "jobber": ["First name", "Last name", "Email", "Phone number"],
    "servicem8": ["Company Name", "Email", "Mobile"],
}


def to_crm_csv(contacts: list[dict], crm: str) -> str:
    """One row per customer in the column names `crm`'s own importer expects, so the file imports without remapping."""
    if crm not in CRM_EXPORTS:
        raise ValueError(f"Unknown CRM: {crm}")
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CRM_EXPORTS[crm])
    for c in contacts:
        name = (c.get("display_name") or "").strip()
        first, _, last = name.partition(" ")
        email, phone = c.get("primary_email") or "", c.get("primary_phone") or ""
        if crm == "salesforce":
            last = last or first or "Unknown"           # Salesforce rejects a contact without a last name
            first = first if last != first else ""
        values = {"hubspot": [first, last, email, phone], "salesforce": [first, last, email, phone], "zoho": [first, last, email, phone],
                  "jobber": [first, last, email, phone], "pipedrive": [name, email, phone], "xero": [name, email, phone],
                  "servicem8": [name, email, phone]}[crm]
        writer.writerow(values)
    return buffer.getvalue()
