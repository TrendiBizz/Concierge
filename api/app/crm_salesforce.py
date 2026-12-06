"""Salesforce native connector (connected app, OAuth). Disabled until SALESFORCE_CLIENT_ID/SECRET exist.

Out: contacts (company -> account), form enquiries -> leads, chats -> completed tasks on the contact,
calls -> call tasks, bookings -> events, to-dos -> tasks, accepted quotes -> closed-won opportunities
(contact role attached). Linked in integration_links, so a replay never duplicates. In: contacts changed
in Salesforce are polled (SOQL on SystemModstamp) via crm_sync. Tested against a fake Salesforce only.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from . import crm_sync, integrations

provider = "salesforce"
API = "/services/data/v60.0"
HOST_RE = re.compile(r"^https://[a-z0-9-]+(\.[a-z0-9-]+)*\.(salesforce|force)\.com$")
# Company is always an Account (AccountId); the owner may point the other four at custom API names (Foo__c).
default_map = {"email": "Email", "phone": "Phone", "company": "AccountId",
               "first_name": "FirstName", "last_name": "LastName"}
LINKED = ("customer.created", "customer.enquiry", "call.completed", "appointment.booked",
          "appointment.rescheduled", "appointment.cancelled", "appointment.no_show",
          "appointment.completed", "quote.accepted", "task.created")


def check_host(raw: str) -> str:
    raw = (raw or "").rstrip("/")
    if not HOST_RE.match(raw):
        raise RuntimeError("Salesforce instance url missing or not a Salesforce host")
    return raw


async def _call(tenant_id, method: str, path: str, body: dict | None = None, query: str = ""):
    creds = await integrations._fresh(tenant_id, provider)
    r = await integrations.http(method, check_host(creds.get("api_domain")) + API + path + query, headers={
        "Authorization": "Bearer " + creds["access_token"], "Content-Type": "application/json",
        "Accept": "application/json"}, content=json.dumps(body) if body is not None else None)
    if r.status_code == 204:     # PATCH success has no body
        return {}
    if r.status_code >= 300:
        raise RuntimeError(f"Salesforce {method} {path} failed (HTTP {r.status_code})")
    return r.json()


async def _create(tenant_id, obj: str, rec: dict) -> str:
    r = await _call(tenant_id, "POST", f"/sobjects/{obj}", rec)
    if not r.get("success") or not r.get("id"):
        raise RuntimeError(f"Salesforce rejected the {obj}")
    return str(r["id"])


async def _soql(tenant_id, q: str) -> list[dict]:
    return (await _call(tenant_id, "GET", "/query", query="?q=" + quote(q, safe=""))).get("records") or []


def _lit(v: str) -> str:
    return "'" + v.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _when(raw) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    raw = re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", str(raw).replace("Z", "+00:00"))   # SF sends +0000
    dt = datetime.fromisoformat(raw)
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


async def _account(tenant_id, name: str) -> str | None:
    if not name:
        return None
    key = "org:" + name.lower()
    ext = await crm_sync.link_get(tenant_id, provider, "org", key)
    if ext:
        return ext
    rows = await _soql(tenant_id, f"SELECT Id FROM Account WHERE Name = {_lit(name)} LIMIT 1")
    ext = str(rows[0]["Id"]) if rows else await _create(tenant_id, "Account", {"Name": name[:255]})
    await crm_sync.link_put(tenant_id, provider, "org", key, ext)
    return ext


def _contact_body(mapping: dict, name: str, email: str, phone: str, account) -> dict:
    first, last = crm_sync.split_name(name)
    body: dict = {mapping["last_name"]: last or first or email or phone}   # Salesforce requires LastName
    if last and first:
        body[mapping["first_name"]] = first
    if email:
        body[mapping["email"]] = email
    if phone:
        body[mapping["phone"]] = phone
    if account:
        body["AccountId"] = account
    return body


async def _find(tenant_id, mapping: dict, email: str, phone: str) -> str | None:
    for field, val in (("email", email), ("phone", phone)):
        if val:
            rows = await _soql(tenant_id, f"SELECT Id FROM Contact WHERE {mapping[field]} = {_lit(val)} LIMIT 1")
            if rows:
                return str(rows[0]["Id"])
    return None


async def _ensure_contact(tenant_id, p: dict) -> str | None:
    async with crm_sync.contact_lock(tenant_id, provider):
        return await _ensure_contact_unlocked(tenant_id, p)


async def _ensure_contact_unlocked(tenant_id, p: dict) -> str | None:
    email, phone = (p.get("email") or "").strip(), (p.get("phone") or "").strip()
    name, company = (p.get("name") or "").strip(), (p.get("company") or "").strip()
    case = await crm_sync.case_for_event(tenant_id, case_key=p.get("case_key", ""), phone=phone, email=email)
    if case:
        name, company = name or case["display_name"], company or case["company"]
        email, phone = email or case["primary_email"], phone or case["primary_phone"]
    if not (email or phone):
        return None
    key = (case["case_key"] if case else "") or p.get("case_key") or (f"email:{email}" if email else f"phone:{phone}")
    mapping = await crm_sync.get_mapping(tenant_id, provider)
    first, last = crm_sync.split_name(name)
    h = crm_sync.fields_hash(email, phone, company, first, last)
    ext = await crm_sync.link_get(tenant_id, provider, "contact", key)
    if ext and await crm_sync.link_get(tenant_id, provider, "hash", key) == h:
        return ext
    if ext and await crm_sync.is_sot(tenant_id, provider):
        return ext              # CRM is the source of truth: never send mapped-field updates
    body = _contact_body(mapping, name, email, phone, await _account(tenant_id, company))
    ext = ext or await _find(tenant_id, mapping, email, phone)
    if ext and await crm_sync.is_sot(tenant_id, provider):
        pass
    elif ext:
        await _call(tenant_id, "PATCH", f"/sobjects/Contact/{ext}", body)
    else:
        ext = await _create(tenant_id, "Contact", body)
    await crm_sync.link_put(tenant_id, provider, "contact", key, ext)
    await crm_sync.link_put(tenant_id, provider, "hash", key, h)
    return ext


def _who(pid) -> dict:
    return {"WhoId": pid} if pid else {}


async def push(tenant_id, event: str, p: dict) -> None:
    if event not in LINKED:
        return
    if event == "customer.enquiry" and p.get("channel") == "chat" and not (p.get("name") or p.get("email") or p.get("phone")):
        return
    if event in ("customer.created", "customer.enquiry"):
        pid = await _ensure_contact(tenant_id, p)
        lead = p.get("lead_id", "")
        if event == "customer.enquiry" and lead and pid:
            if p.get("channel") == "chat":     # a chat is a completed task (a note), not a sales lead
                if not await crm_sync.link_get(tenant_id, provider, "note", lead):
                    n = await _create(tenant_id, "Task", {"Subject": "Chat with Concierge", "Status": "Completed",
                                                          "Description": f"[chat] {p.get('message', '')}"[:30000], "WhoId": pid})
                    await crm_sync.link_put(tenant_id, provider, "note", lead, n)
            elif not await crm_sync.link_get(tenant_id, provider, "lead", lead):
                first, last = crm_sync.split_name(p.get("name") or "")
                rec = {"LastName": last or first or p.get("email") or p.get("phone") or "Customer",
                       "Company": (p.get("company") or p.get("name") or p.get("email") or "Unknown")[:255],   # Company is required on Lead
                       "Description": f"[{p.get('channel', 'enquiry')}] {p.get('message', '')}"[:30000], "LeadSource": "Concierge"}
                if last and first:
                    rec["FirstName"] = first
                for k, v in (("Email", p.get("email")), ("Phone", p.get("phone"))):
                    if v:
                        rec[k] = v
                await crm_sync.link_put(tenant_id, provider, "lead", lead, await _create(tenant_id, "Lead", rec))
    elif event == "call.completed":
        sid = str(p.get("call_sid") or p.get("call_id") or "")
        if not sid or await crm_sync.link_get(tenant_id, provider, "call", sid):
            return
        pid = await _ensure_contact(tenant_id, {"phone": p.get("from") or p.get("from_number") or ""})
        start = _when(p.get("started_at"))
        secs = max(0, int((_when(p.get("ended_at")) - start).total_seconds())) if p.get("ended_at") else 0
        rec = {"Subject": "Call answered by Concierge", "TaskSubtype": "Call", "CallType": "Inbound", "Status": "Completed",
               "ActivityDate": start.strftime("%Y-%m-%d"), "CallDurationInSeconds": secs,
               "Description": (p.get("transcript") or "")[:30000], **_who(pid)}
        await crm_sync.link_put(tenant_id, provider, "call", sid, await _create(tenant_id, "Task", rec))
    elif event.startswith("appointment."):
        aid = p.get("appointment_id", "")
        if not aid:
            return
        ev = await crm_sync.link_get(tenant_id, provider, "meeting", aid)
        if ev:
            patch: dict = {}
            if event == "appointment.rescheduled" and p.get("starts_at"):
                s = _when(p["starts_at"])
                patch = {"StartDateTime": _iso(s), "EndDateTime": _iso(_when(p["ends_at"]) if p.get("ends_at") else s + timedelta(hours=1))}
            elif event in ("appointment.cancelled", "appointment.no_show"):
                patch = {"Description": "Cancelled" if event.endswith("cancelled") else "No-show"}
            if patch:     # appointment.completed has no Event field to set; nothing is sent
                await _call(tenant_id, "PATCH", f"/sobjects/Event/{ev}", patch)
        elif event == "appointment.booked":
            pid = await _ensure_contact(tenant_id, p)
            s = _when(p.get("starts_at"))
            rec = {"Subject": f"Appointment: {p.get('name') or 'Customer'}"[:255], "StartDateTime": _iso(s),
                   "EndDateTime": _iso(_when(p["ends_at"]) if p.get("ends_at") else s + timedelta(hours=1)),
                   "Description": (p.get("notes") or "")[:30000], **_who(pid)}
            await crm_sync.link_put(tenant_id, provider, "meeting", aid, await _create(tenant_id, "Event", rec))
    elif event == "quote.accepted":
        qid = p.get("quote_id", "")
        if not qid or await crm_sync.link_get(tenant_id, provider, "deal", qid):
            return
        c = p.get("contact") or {}
        pid = await _ensure_contact(tenant_id, {"name": c.get("name") or p.get("customer_name", ""),
                                                "email": c.get("email") or p.get("customer_email", ""),
                                                "phone": c.get("phone", ""), "company": c.get("company", "")})
        number = p.get("number") or p.get("quote_number") or ""
        rec = {"Name": f"Quote {number}".strip()[:120], "Amount": round((p.get("total_cents") or 0) / 100, 2),
               "StageName": "Closed Won", "CloseDate": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
        oid = await _create(tenant_id, "Opportunity", rec)
        await crm_sync.link_put(tenant_id, provider, "deal", qid, oid)
        if pid:
            await _create(tenant_id, "OpportunityContactRole", {"OpportunityId": oid, "ContactId": pid, "IsPrimary": True})
    elif event == "task.created":
        tid = p.get("task_id", "")
        if not tid or await crm_sync.link_get(tenant_id, provider, "task", tid):
            return
        pid = None
        if p.get("case_id"):
            from . import db
            row = await db.pool().fetchrow("SELECT case_key FROM customer_cases WHERE id=$1 AND tenant_id=$2", p["case_id"], tenant_id)
            if row:
                pid = await _ensure_contact(tenant_id, {"case_key": row["case_key"]})
        rec = {"Subject": (p.get("title") or "To-do")[:255], "Status": "Not Started",
               "Description": (p.get("notes") or "")[:30000], **_who(pid)}
        if p.get("due_at"):
            rec["ActivityDate"] = _when(p["due_at"]).strftime("%Y-%m-%d")
        await crm_sync.link_put(tenant_id, provider, "task", tid, await _create(tenant_id, "Task", rec))


async def list_changed(tenant_id, since_ms: int) -> list[dict]:
    mapping = await crm_sync.get_mapping(tenant_id, provider)
    since = _iso(datetime.fromtimestamp(since_ms / 1000, timezone.utc))
    cols = ",".join(dict.fromkeys(["Id", mapping["first_name"], mapping["last_name"], mapping["email"], mapping["phone"],
                                   "Account.Name", "SystemModstamp"]))   # mapping names are identifier-checked, safe in SOQL
    rows = await _soql(tenant_id, f"SELECT {cols} FROM Contact WHERE SystemModstamp >= {since} ORDER BY SystemModstamp ASC LIMIT 100")
    return [{"external_id": str(it["Id"]), "email": str(it.get(mapping["email"]) or ""), "phone": str(it.get(mapping["phone"]) or ""),
             "company": str((it.get("Account") or {}).get("Name") or ""),
             "first_name": str(it.get(mapping["first_name"]) or ""), "last_name": str(it.get(mapping["last_name"]) or ""),
             "modified_ms": int(_when(it.get("SystemModstamp")).timestamp() * 1000)} for it in rows]


async def get_contact(tenant_id, *, email="", phone="", external_id="") -> dict | None:
    mapping = await crm_sync.get_mapping(tenant_id, provider)
    cols = ",".join(dict.fromkeys(["Id", mapping["first_name"], mapping["last_name"], mapping["email"], mapping["phone"],
                                   "Account.Name", "SystemModstamp"]))
    if external_id:
        rows = await _soql(tenant_id, f"SELECT {cols} FROM Contact WHERE Id = {_lit(external_id)} LIMIT 1")
        if not rows:
            raise crm_sync.CrmGone(external_id)    # deleted, or merged into another contact
    else:
        found = await _find(tenant_id, mapping, email, phone)
        if not found:
            return None
        rows = await _soql(tenant_id, f"SELECT {cols} FROM Contact WHERE Id = {_lit(found)} LIMIT 1")
        if not rows:
            return None
    it = rows[0]
    return {"external_id": str(it["Id"]), "email": str(it.get(mapping["email"]) or ""), "phone": str(it.get(mapping["phone"]) or ""),
            "company": str((it.get("Account") or {}).get("Name") or ""),
            "first_name": str(it.get(mapping["first_name"]) or ""), "last_name": str(it.get(mapping["last_name"]) or ""),
            "modified_ms": int(_when(it.get("SystemModstamp")).timestamp() * 1000)}


class _Adapter:
    provider = provider
    get_contact = staticmethod(get_contact)
    default_map = default_map
    push = staticmethod(push)
    list_changed = staticmethod(list_changed)


crm_sync.register(_Adapter)
