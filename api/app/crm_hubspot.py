"""HubSpot native connector (OAuth public app). Disabled until HUBSPOT_CLIENT_ID/SECRET exist.

Out: contacts, enquiries and chats (note on the contact), calls, bookings (meetings), accepted quotes
(closed-won deals), to-dos (tasks). Every record is linked in integration_links, so a replayed event
never duplicates. In: contacts changed in HubSpot are polled into our customers (crm_sync).
Tested against a fake HubSpot only; no live portal has been used.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import crm_sync, integrations

provider = "hubspot"
API = "https://api.hubapi.com"
SCOPES = "crm.objects.contacts.read crm.objects.contacts.write crm.objects.deals.write"
default_map = {"email": "email", "phone": "phone", "company": "company",
               "first_name": "firstname", "last_name": "lastname"}
# HubSpot-defined association type ids, engagement/deal -> contact
ASSOC = {"notes": 202, "calls": 194, "meetings": 200, "tasks": 204, "deals": 3}
LINKED = ("customer.created", "customer.enquiry", "call.completed", "appointment.booked",
          "appointment.rescheduled", "appointment.cancelled", "appointment.no_show",
          "appointment.completed", "quote.accepted", "task.created")


async def _call(tenant_id, method: str, path: str, body: dict | None = None, ok: tuple = ()):
    creds = await integrations._fresh(tenant_id, provider)
    r = await integrations.http(method, API + path, headers={
        "Authorization": "Bearer " + creds["access_token"], "Content-Type": "application/json",
        "Accept": "application/json"}, content=json.dumps(body) if body is not None else None)
    if r.status_code >= 300 and r.status_code not in ok:
        raise RuntimeError(f"HubSpot {method} {path.split('?')[0]} failed (HTTP {r.status_code})")
    return r


def _iso(raw) -> str:
    if not raw:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z") if dt.tzinfo else str(raw)


def _assoc(kind: str, contact_id: str | None) -> list:
    if not contact_id:
        return []
    return [{"to": {"id": contact_id}, "types": [{"associationCategory": "HUBSPOT_DEFINED",
                                                  "associationTypeId": ASSOC[kind]}]}]


async def _create(tenant_id, obj: str, props: dict, kind: str, contact_id) -> str:
    body = {"properties": props, "associations": _assoc(kind, contact_id)}
    r = await _call(tenant_id, "POST", f"/crm/v3/objects/{obj}", body)
    return str(r.json()["id"])


def _props(mapping: dict, name: str, email: str, phone: str, company: str) -> dict:
    first, last = crm_sync.split_name(name)
    vals = {"email": email, "phone": phone, "company": company, "first_name": first, "last_name": last}
    return {mapping[k]: v for k, v in vals.items() if v}


async def _ensure_contact(tenant_id, p: dict, **kw) -> str | None:
    async with crm_sync.contact_lock(tenant_id, provider):
        return await _ensure_contact_unlocked(tenant_id, p, **kw)


async def _ensure_contact_unlocked(tenant_id, p: dict, *, create_stage: str = "") -> str | None:
    """The HubSpot contact for this person: linked, found by email/phone, or created. Idempotent; a
    changed record is PATCHed once, then the hash guard keeps it from being re-sent."""
    email, phone = (p.get("email") or "").strip(), (p.get("phone") or "").strip()
    name, company = (p.get("name") or "").strip(), (p.get("company") or "").strip()
    case = await crm_sync.case_for_event(tenant_id, case_key=p.get("case_key", ""), phone=phone, email=email)
    if case:
        name = name or case["display_name"]
        company = company or case["company"]
        email = email or case["primary_email"]
        phone = phone or case["primary_phone"]
    if not (email or phone):
        return None
    key = (case["case_key"] if case else "") or p.get("case_key") or (f"email:{email}" if email else f"phone:{phone}")
    mapping = await crm_sync.get_mapping(tenant_id, provider)
    first, last = crm_sync.split_name(name)
    h = crm_sync.fields_hash(email, phone, company, first, last)
    props = _props(mapping, name, email, phone, company)
    ext = await crm_sync.link_get(tenant_id, provider, "contact", key)
    sot = await crm_sync.is_sot(tenant_id, provider)
    if ext:
        if sot:
            return ext          # CRM is the source of truth: never send mapped-field updates
        if await crm_sync.link_get(tenant_id, provider, "hash", key) != h:
            await _call(tenant_id, "PATCH", f"/crm/v3/objects/contacts/{ext}", {"properties": props})
            await crm_sync.link_put(tenant_id, provider, "hash", key, h)
        return ext
    ext = await _find(tenant_id, mapping, email, phone)
    if ext:
        if not sot:
            await _call(tenant_id, "PATCH", f"/crm/v3/objects/contacts/{ext}", {"properties": props})
    else:
        create_props = {**props, **({"lifecyclestage": create_stage} if create_stage else {})}
        r = await _call(tenant_id, "POST", "/crm/v3/objects/contacts", {"properties": create_props}, ok=(409,))
        if r.status_code == 409:   # lost a race with another sender: "Existing ID: 123"
            digits = "".join(ch if ch.isdigit() else " " for ch in (r.json().get("message") or "")).split()
            ext = digits[-1] if digits else await _find(tenant_id, mapping, email, phone)
            if not ext:
                raise RuntimeError("HubSpot contact exists but could not be located")
        else:
            ext = str(r.json()["id"])
    await crm_sync.link_put(tenant_id, provider, "contact", key, ext)
    await crm_sync.link_put(tenant_id, provider, "hash", key, h)
    return ext


async def _find(tenant_id, mapping, email, phone) -> str | None:
    for prop, val in ((mapping["email"], email), (mapping["phone"], phone)):
        if not val:
            continue
        r = await _call(tenant_id, "POST", "/crm/v3/objects/contacts/search", {
            "filterGroups": [{"filters": [{"propertyName": prop, "operator": "EQ", "value": val}]}],
            "limit": 1, "properties": [prop]})
        hits = r.json().get("results") or []
        if hits:
            return str(hits[0]["id"])
    return None


async def push(tenant_id, event: str, p: dict) -> None:
    if event not in LINKED:
        return
    if event == "customer.enquiry" and p.get("channel") == "chat" and not (p.get("name") or p.get("email") or p.get("phone")):
        return                      # empty chat greeting: wait until the visitor is identified
    if event in ("customer.created", "customer.enquiry"):
        cid = await _ensure_contact(tenant_id, p, create_stage="lead")
        lead = p.get("lead_id", "")
        if event == "customer.enquiry" and lead and cid and not await crm_sync.link_get(tenant_id, provider, "note", lead):
            body = f"[{p.get('channel', 'enquiry')}] {p.get('message', '')}".strip()[:60000]
            nid = await _create(tenant_id, "notes", {"hs_note_body": body, "hs_timestamp": _iso(None)}, "notes", cid)
            await crm_sync.link_put(tenant_id, provider, "note", lead, nid)
    elif event == "call.completed":
        sid = str(p.get("call_sid") or p.get("call_id") or "")
        if not sid or await crm_sync.link_get(tenant_id, provider, "call", sid):
            return
        cid = await _ensure_contact(tenant_id, {"phone": p.get("from") or p.get("from_number") or ""})
        props = {"hs_timestamp": _iso(p.get("started_at")), "hs_call_title": "Call answered by Concierge",
                 "hs_call_direction": "INBOUND", "hs_call_status": "COMPLETED",
                 "hs_call_body": (p.get("transcript") or "")[:60000]}
        await crm_sync.link_put(tenant_id, provider, "call", sid, await _create(tenant_id, "calls", props, "calls", cid))
    elif event.startswith("appointment."):
        aid = p.get("appointment_id", "")
        if not aid:
            return
        mid = await crm_sync.link_get(tenant_id, provider, "meeting", aid)
        outcome = {"appointment.booked": "SCHEDULED", "appointment.rescheduled": "RESCHEDULED",
                   "appointment.cancelled": "CANCELED", "appointment.no_show": "NO_SHOW",
                   "appointment.completed": "COMPLETED"}[event]
        if mid:
            patch = {"hs_meeting_outcome": outcome}
            if event == "appointment.rescheduled" and p.get("starts_at"):
                patch.update(hs_meeting_start_time=_iso(p["starts_at"]), hs_meeting_end_time=_iso(p.get("ends_at") or p["starts_at"]),
                             hs_timestamp=_iso(p["starts_at"]))
            await _call(tenant_id, "PATCH", f"/crm/v3/objects/meetings/{mid}", {"properties": patch})
        elif event == "appointment.booked":
            cid = await _ensure_contact(tenant_id, p)
            props = {"hs_timestamp": _iso(p.get("starts_at")), "hs_meeting_title": f"Appointment: {p.get('name') or 'Customer'}",
                     "hs_meeting_body": (p.get("notes") or "")[:60000], "hs_meeting_start_time": _iso(p.get("starts_at")),
                     "hs_meeting_end_time": _iso(p.get("ends_at") or p.get("starts_at")), "hs_meeting_outcome": outcome}
            await crm_sync.link_put(tenant_id, provider, "meeting", aid, await _create(tenant_id, "meetings", props, "meetings", cid))
    elif event == "quote.accepted":
        qid = p.get("quote_id", "")
        if not qid or await crm_sync.link_get(tenant_id, provider, "deal", qid):
            return
        c = p.get("contact") or {}
        cid = await _ensure_contact(tenant_id, {"name": c.get("name") or p.get("customer_name", ""),
                                                "email": c.get("email") or p.get("customer_email", ""),
                                                "phone": c.get("phone", ""), "company": c.get("company", "")})
        number = p.get("number") or p.get("quote_number") or ""
        props = {"dealname": f"Quote {number}".strip(), "amount": str(round((p.get("total_cents") or 0) / 100, 2)),
                 "dealstage": "closedwon", "pipeline": "default"}
        await crm_sync.link_put(tenant_id, provider, "deal", qid, await _create(tenant_id, "deals", props, "deals", cid))
    elif event == "task.created":
        tid = p.get("task_id", "")
        if not tid or await crm_sync.link_get(tenant_id, provider, "task", tid):
            return
        cid = None
        if p.get("case_id"):
            from . import db
            row = await db.pool().fetchrow("SELECT case_key FROM customer_cases WHERE id=$1 AND tenant_id=$2", p["case_id"], tenant_id)
            if row:
                cid = await _ensure_contact(tenant_id, {"case_key": row["case_key"]})
        props = {"hs_task_subject": (p.get("title") or "To-do")[:255], "hs_task_body": (p.get("notes") or "")[:60000],
                 "hs_timestamp": _iso(p.get("due_at")), "hs_task_status": "NOT_STARTED"}
        await crm_sync.link_put(tenant_id, provider, "task", tid, await _create(tenant_id, "tasks", props, "tasks", cid))


async def list_changed(tenant_id, since_ms: int) -> list[dict]:
    mapping = await crm_sync.get_mapping(tenant_id, provider)
    props = sorted(set(mapping.values()) | {"hs_lastmodifieddate"})
    r = await _call(tenant_id, "POST", "/crm/v3/objects/contacts/search", {
        "filterGroups": [{"filters": [{"propertyName": "hs_lastmodifieddate", "operator": "GTE", "value": str(since_ms)}]}],
        "sorts": [{"propertyName": "hs_lastmodifieddate", "direction": "ASCENDING"}],
        "properties": props, "limit": 100})
    out = []
    for item in r.json().get("results") or []:
        pr = item.get("properties") or {}
        raw = pr.get("hs_lastmodifieddate") or item.get("updatedAt") or ""
        try:
            mod = int(datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp() * 1000) if "-" in raw else int(raw or 0)
        except ValueError:
            mod = 0
        out.append({"external_id": str(item["id"]), "email": pr.get(mapping["email"]) or "",
                    "phone": pr.get(mapping["phone"]) or "", "company": pr.get(mapping["company"]) or "",
                    "first_name": pr.get(mapping["first_name"]) or "", "last_name": pr.get(mapping["last_name"]) or "",
                    "modified_ms": mod})
    return out


def _norm(item: dict, mapping: dict) -> dict:
    pr = item.get("properties") or {}
    return {"external_id": str(item["id"]), "email": pr.get(mapping["email"]) or "",
            "phone": pr.get(mapping["phone"]) or "", "company": pr.get(mapping["company"]) or "",
            "first_name": pr.get(mapping["first_name"]) or "", "last_name": pr.get(mapping["last_name"]) or "",
            "modified_ms": 0}


async def get_contact(tenant_id, *, email="", phone="", external_id="") -> dict | None:
    """Live read for Phase 2. By id when linked (CrmGone on 404), else search email then phone."""
    mapping = await crm_sync.get_mapping(tenant_id, provider)
    if not external_id:
        external_id = await _find(tenant_id, mapping, email, phone) or ""
        if not external_id:
            return None
    props = ",".join(sorted(set(mapping.values())))
    r = await _call(tenant_id, "GET", f"/crm/v3/objects/contacts/{external_id}?properties={props}", ok=(404,))
    if r.status_code == 404:
        raise crm_sync.CrmGone(external_id)
    return _norm(r.json(), mapping)


class _Adapter:
    provider = provider
    get_contact = staticmethod(get_contact)
    default_map = default_map
    push = staticmethod(push)
    list_changed = staticmethod(list_changed)


crm_sync.register(_Adapter)
