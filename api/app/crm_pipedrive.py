"""Pipedrive native connector (OAuth app). Disabled until PIPEDRIVE_CLIENT_ID/SECRET exist.

Out: contacts -> persons (company -> organisation), enquiries -> leads (+ note with the message),
chats -> notes, calls/bookings/to-dos -> activities (types call/meeting/task), accepted quotes -> won
deals. Linked in integration_links, so a replay never duplicates. In: persons changed in Pipedrive are
polled (API v2 updated_since) via crm_sync. Tested against a fake Pipedrive only.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import crm_sync, integrations

provider = "pipedrive"
# Fixed person fields; the owner may point them at custom-field keys. Company is always an organisation.
default_map = {"email": "email", "phone": "phone", "company": "org_id",
               "first_name": "first_name", "last_name": "last_name"}
LINKED = ("customer.created", "customer.enquiry", "call.completed", "appointment.booked",
          "appointment.rescheduled", "appointment.cancelled", "appointment.no_show",
          "appointment.completed", "quote.accepted", "task.created")


async def _call(tenant_id, method: str, path: str, body: dict | None = None, query: str = ""):
    creds = await integrations._fresh(tenant_id, provider)
    base = (creds.get("api_domain") or "").rstrip("/")
    if not base.startswith("https://"):
        raise RuntimeError("Pipedrive account domain missing")
    r = await integrations.http(method, base + path + query, headers={
        "Authorization": "Bearer " + creds["access_token"], "Content-Type": "application/json",
        "Accept": "application/json"}, content=json.dumps(body) if body is not None else None)
    if r.status_code >= 300:
        raise RuntimeError(f"Pipedrive {method} {path} failed (HTTP {r.status_code})")
    return r.json()


def _when(raw) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _activity(kind: str, subject: str, start, end=None, note: str = "", person=None, done: bool = False) -> dict:
    s = _when(start)
    out = {"subject": subject[:255], "type": kind, "due_date": s.strftime("%Y-%m-%d"), "due_time": s.strftime("%H:%M"),
           "note": note[:60000], "done": 1 if done else 0}
    if end:
        mins = max(0, int((_when(end) - s).total_seconds() // 60))
        out["duration"] = f"{mins // 60:02d}:{mins % 60:02d}"
    if person:
        out["person_id"] = int(person)
    return out


async def _org(tenant_id, name: str) -> str | None:
    if not name:
        return None
    key = "org:" + name.lower()
    ext = await crm_sync.link_get(tenant_id, provider, "org", key)
    if ext:
        return ext
    found = await _call(tenant_id, "GET", "/api/v2/organizations/search", query="?term=" + _q(name) + "&exact_match=true&limit=1")
    items = (found.get("data") or {}).get("items") or []
    ext = str(items[0]["item"]["id"]) if items else str((await _call(tenant_id, "POST", "/api/v2/organizations", {"name": name}))["data"]["id"])
    await crm_sync.link_put(tenant_id, provider, "org", key, ext)
    return ext


def _q(v: str) -> str:
    from urllib.parse import quote
    return quote(v, safe="")


def _person_body(mapping: dict, name: str, email: str, phone: str, org) -> dict:
    first, last = crm_sync.split_name(name)
    body: dict = {}
    if first:
        body[mapping["first_name"]] = first
    if last:
        body[mapping["last_name"]] = last
    if email:
        body[mapping["email"]] = [{"value": email, "primary": True}]
    if phone:
        body[mapping["phone"]] = [{"value": phone, "primary": True}]
    if org:
        body["org_id"] = int(org)
    return body


async def _find(tenant_id, email: str, phone: str) -> str | None:
    for field, val in (("email", email), ("phone", phone)):
        if not val:
            continue
        r = await _call(tenant_id, "GET", "/api/v2/persons/search",
                        query=f"?term={_q(val)}&fields={field}&exact_match=true&limit=1")
        items = (r.get("data") or {}).get("items") or []
        if items:
            return str(items[0]["item"]["id"])
    return None


async def _ensure_person(tenant_id, p: dict, **kw) -> str | None:
    async with crm_sync.contact_lock(tenant_id, provider):
        return await _ensure_person_unlocked(tenant_id, p, **kw)


async def _ensure_person_unlocked(tenant_id, p: dict) -> str | None:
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
    body = _person_body(mapping, name, email, phone, await _org(tenant_id, company))
    ext = ext or await _find(tenant_id, email, phone)
    if ext and await crm_sync.is_sot(tenant_id, provider):
        pass
    elif ext:
        await _call(tenant_id, "PATCH", f"/api/v2/persons/{ext}", body)
    else:
        body.setdefault("name", name or email or phone)
        ext = str((await _call(tenant_id, "POST", "/api/v2/persons", {**body, "name": name or email or phone}))["data"]["id"])
    await crm_sync.link_put(tenant_id, provider, "contact", key, ext)
    await crm_sync.link_put(tenant_id, provider, "hash", key, h)
    return ext


async def push(tenant_id, event: str, p: dict) -> None:
    if event not in LINKED:
        return
    if event == "customer.enquiry" and p.get("channel") == "chat" and not (p.get("name") or p.get("email") or p.get("phone")):
        return
    if event in ("customer.created", "customer.enquiry"):
        pid = await _ensure_person(tenant_id, p)
        lead = p.get("lead_id", "")
        if event == "customer.enquiry" and lead and pid:
            if p.get("channel") == "chat":     # a chat is a note, not a sales lead
                if not await crm_sync.link_get(tenant_id, provider, "note", lead):
                    n = await _call(tenant_id, "POST", "/api/v2/notes", {"content": f"[chat] {p.get('message', '')}"[:60000], "person_id": int(pid)})
                    await crm_sync.link_put(tenant_id, provider, "note", lead, str(n["data"]["id"]))
            elif not await crm_sync.link_get(tenant_id, provider, "lead", lead):
                body = {"title": f"Enquiry: {p.get('name') or p.get('email') or p.get('phone') or 'Customer'}"[:255], "person_id": int(pid)}
                l = await _call(tenant_id, "POST", "/v1/leads", body)
                await crm_sync.link_put(tenant_id, provider, "lead", lead, str(l["data"]["id"]))
                await _call(tenant_id, "POST", "/api/v2/notes", {"content": f"[{p.get('channel', 'enquiry')}] {p.get('message', '')}"[:60000], "person_id": int(pid), "lead_id": str(l["data"]["id"])})
    elif event == "call.completed":
        sid = str(p.get("call_sid") or p.get("call_id") or "")
        if not sid or await crm_sync.link_get(tenant_id, provider, "call", sid):
            return
        pid = await _ensure_person(tenant_id, {"phone": p.get("from") or p.get("from_number") or ""})
        a = await _call(tenant_id, "POST", "/api/v2/activities",
                        _activity("call", "Call answered by Concierge", p.get("started_at"), p.get("ended_at"), p.get("transcript") or "", pid, True))
        await crm_sync.link_put(tenant_id, provider, "call", sid, str(a["data"]["id"]))
    elif event.startswith("appointment."):
        aid = p.get("appointment_id", "")
        if not aid:
            return
        act = await crm_sync.link_get(tenant_id, provider, "meeting", aid)
        if act:
            patch: dict = {}
            if event == "appointment.rescheduled" and p.get("starts_at"):
                patch = _activity("meeting", "", p["starts_at"], p.get("ends_at"))
                patch = {k: v for k, v in patch.items() if k in ("due_date", "due_time", "duration")}
            elif event in ("appointment.cancelled", "appointment.no_show"):
                patch = {"done": 0, "note": "Cancelled" if event.endswith("cancelled") else "No-show", "busy": False}
            elif event == "appointment.completed":
                patch = {"done": 1}
            if patch:
                await _call(tenant_id, "PATCH", f"/api/v2/activities/{act}", patch)
        elif event == "appointment.booked":
            pid = await _ensure_person(tenant_id, p)
            a = await _call(tenant_id, "POST", "/api/v2/activities", _activity(
                "meeting", f"Appointment: {p.get('name') or 'Customer'}", p.get("starts_at"), p.get("ends_at"), p.get("notes") or "", pid))
            await crm_sync.link_put(tenant_id, provider, "meeting", aid, str(a["data"]["id"]))
    elif event == "quote.accepted":
        qid = p.get("quote_id", "")
        if not qid or await crm_sync.link_get(tenant_id, provider, "deal", qid):
            return
        c = p.get("contact") or {}
        pid = await _ensure_person(tenant_id, {"name": c.get("name") or p.get("customer_name", ""),
                                               "email": c.get("email") or p.get("customer_email", ""),
                                               "phone": c.get("phone", ""), "company": c.get("company", "")})
        number = p.get("number") or p.get("quote_number") or ""
        body = {"title": f"Quote {number}".strip(), "value": round((p.get("total_cents") or 0) / 100, 2),
                "currency": p.get("currency") or "USD", "status": "won"}
        if pid:
            body["person_id"] = int(pid)
        d = await _call(tenant_id, "POST", "/api/v2/deals", body)
        await crm_sync.link_put(tenant_id, provider, "deal", qid, str(d["data"]["id"]))
    elif event == "task.created":
        tid = p.get("task_id", "")
        if not tid or await crm_sync.link_get(tenant_id, provider, "task", tid):
            return
        pid = None
        if p.get("case_id"):
            from . import db
            row = await db.pool().fetchrow("SELECT case_key FROM customer_cases WHERE id=$1 AND tenant_id=$2", p["case_id"], tenant_id)
            if row:
                pid = await _ensure_person(tenant_id, {"case_key": row["case_key"]})
        a = await _call(tenant_id, "POST", "/api/v2/activities",
                        _activity("task", p.get("title") or "To-do", p.get("due_at"), None, p.get("notes") or "", pid))
        await crm_sync.link_put(tenant_id, provider, "task", tid, str(a["data"]["id"]))


def _first(items) -> str:
    items = items or []
    for it in items:
        if isinstance(it, dict) and it.get("primary") and it.get("value"):
            return str(it["value"])
    return str(items[0].get("value", "")) if items and isinstance(items[0], dict) else ""


async def list_changed(tenant_id, since_ms: int) -> list[dict]:
    mapping = await crm_sync.get_mapping(tenant_id, provider)
    since = datetime.fromtimestamp(since_ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = await _call(tenant_id, "GET", "/api/v2/persons",
                    query=f"?updated_since={since}&sort_by=update_time&sort_direction=asc&limit=100")
    out = []
    for it in r.get("data") or []:
        name = (it.get("name") or "").strip()
        first = it.get(mapping["first_name"]) or (name.split(" ", 1)[0] if name else "")
        last = it.get(mapping["last_name"]) or (name.split(" ", 1)[1] if " " in name else "")
        company = ""
        if it.get("org_id"):
            org = await _call(tenant_id, "GET", f"/api/v2/organizations/{it['org_id']}")
            company = (org.get("data") or {}).get("name", "")
        out.append({"external_id": str(it["id"]), "email": _first(it.get(mapping["email"])),
                    "phone": _first(it.get(mapping["phone"])), "company": company,
                    "first_name": first, "last_name": last,
                    "modified_ms": int(_when(it.get("update_time")).timestamp() * 1000)})
    return out


async def _rec(tenant_id, it: dict, mapping: dict) -> dict:
    name = (it.get("name") or "").strip()
    company = ""
    if it.get("org_id"):
        org = await _call(tenant_id, "GET", f"/api/v2/organizations/{it['org_id']}")
        company = (org.get("data") or {}).get("name", "")
    return {"external_id": str(it["id"]), "email": _first(it.get(mapping["email"])),
            "phone": _first(it.get(mapping["phone"])), "company": company,
            "first_name": it.get(mapping["first_name"]) or (name.split(" ", 1)[0] if name else ""),
            "last_name": it.get(mapping["last_name"]) or (name.split(" ", 1)[1] if " " in name else ""),
            "modified_ms": int(_when(it.get("update_time")).timestamp() * 1000)}


async def get_contact(tenant_id, *, email="", phone="", external_id="") -> dict | None:
    mapping = await crm_sync.get_mapping(tenant_id, provider)
    if not external_id:
        external_id = await _find(tenant_id, email, phone) or ""
        if not external_id:
            return None
    try:
        r = await _call(tenant_id, "GET", f"/api/v2/persons/{external_id}")
    except RuntimeError as exc:
        if "HTTP 404" in str(exc) or "HTTP 410" in str(exc):
            raise crm_sync.CrmGone(external_id) from exc
        raise
    if not r.get("data"):
        raise crm_sync.CrmGone(external_id)
    return await _rec(tenant_id, r["data"], mapping)


class _Adapter:
    provider = provider
    get_contact = staticmethod(get_contact)
    default_map = default_map
    push = staticmethod(push)
    list_changed = staticmethod(list_changed)


crm_sync.register(_Adapter)
