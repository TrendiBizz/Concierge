"""Zoho CRM native connector (OAuth server-based app). Disabled until ZOHO_CLIENT_ID/SECRET exist.

Out: contacts (company -> account), form enquiries -> leads, chats -> notes on the contact, calls ->
Calls, bookings -> Events, to-dos -> Tasks, accepted quotes -> closed-won Deals. Every record is linked
in integration_links, so a replayed event never duplicates. In: contacts changed in Zoho are polled
(If-Modified-Since, sorted by Modified_Time) via crm_sync. Tested against a fake Zoho only.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from . import crm_sync, integrations

provider = "zoho"
SCOPES = "ZohoCRM.modules.ALL,ZohoCRM.org.READ"
V = "/crm/v6"
# Zoho runs one accounts server per data centre; only these hosts are ever called.
ACCOUNTS = {"https://accounts.zoho.com", "https://accounts.zoho.eu", "https://accounts.zoho.com.au",
            "https://accounts.zoho.in", "https://accounts.zoho.jp", "https://accounts.zoho.com.cn"}
default_map = {"email": "Email", "phone": "Phone", "company": "Account_Name",
               "first_name": "First_Name", "last_name": "Last_Name"}
LINKED = ("customer.created", "customer.enquiry", "call.completed", "appointment.booked",
          "appointment.rescheduled", "appointment.cancelled", "appointment.no_show",
          "appointment.completed", "quote.accepted", "task.created")


def accounts_url(raw: str) -> str:
    raw = (raw or "").rstrip("/")
    return raw if raw in ACCOUNTS else "https://accounts.zoho.com"


async def _call(tenant_id, method: str, path: str, body: dict | None = None, query: str = "", headers: dict | None = None):
    creds = await integrations._fresh(tenant_id, provider)
    base = (creds.get("api_domain") or "").rstrip("/")
    if not base.startswith("https://"):
        raise RuntimeError("Zoho account domain missing")
    r = await integrations.http(method, base + path + query, headers={
        "Authorization": "Zoho-oauthtoken " + creds["access_token"], "Content-Type": "application/json",
        "Accept": "application/json", **(headers or {})}, content=json.dumps(body) if body is not None else None)
    if r.status_code == 204:     # Zoho answers "no records" with an empty 204
        return {}
    if r.status_code >= 300:
        raise RuntimeError(f"Zoho {method} {path} failed (HTTP {r.status_code})")
    return r.json()


def _new_id(resp: dict) -> str:
    row = (resp.get("data") or [{}])[0]
    if row.get("status") != "success":
        raise RuntimeError(f"Zoho rejected the record ({row.get('code', 'unknown')})")
    return str(row["details"]["id"])


async def _write(tenant_id, method: str, module_path: str, rec: dict) -> str:
    return _new_id(await _call(tenant_id, method, V + module_path, {"data": [rec]}))


def _when(raw) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _crit(field: str, value: str) -> str:
    esc = "".join("\\" + c if c in "(),\\" else c for c in value)
    return quote(f"({field}:equals:{esc})", safe="")


async def _account(tenant_id, name: str) -> str | None:
    if not name:
        return None
    key = "org:" + name.lower()
    ext = await crm_sync.link_get(tenant_id, provider, "org", key)
    if ext:
        return ext
    found = await _call(tenant_id, "GET", V + "/Accounts/search", query="?criteria=" + _crit("Account_Name", name))
    rows = found.get("data") or []
    ext = str(rows[0]["id"]) if rows else await _write(tenant_id, "POST", "/Accounts", {"Account_Name": name})
    await crm_sync.link_put(tenant_id, provider, "org", key, ext)
    return ext


def _contact_body(mapping: dict, name: str, email: str, phone: str, account) -> dict:
    first, last = crm_sync.split_name(name)
    body: dict = {mapping["last_name"]: last or first or email or phone}   # Zoho requires a last name
    if last and first:
        body[mapping["first_name"]] = first
    if email:
        body[mapping["email"]] = email
    if phone:
        body[mapping["phone"]] = phone
    if account:
        body[mapping["company"]] = {"id": account}
    return body


async def _find(tenant_id, mapping: dict, email: str, phone: str) -> str | None:
    for field, val in (("email", email), ("phone", phone)):
        if not val:
            continue
        r = await _call(tenant_id, "GET", V + "/Contacts/search", query="?criteria=" + _crit(mapping[field], val))
        rows = r.get("data") or []
        if rows:
            return str(rows[0]["id"])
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
        await _write(tenant_id, "PUT", f"/Contacts/{ext}", body)
    else:
        ext = await _write(tenant_id, "POST", "/Contacts", body)
    await crm_sync.link_put(tenant_id, provider, "contact", key, ext)
    await crm_sync.link_put(tenant_id, provider, "hash", key, h)
    return ext


def _who(pid) -> dict:
    return {"Who_Id": {"id": pid}} if pid else {}


async def push(tenant_id, event: str, p: dict) -> None:
    if event not in LINKED:
        return
    if event == "customer.enquiry" and p.get("channel") == "chat" and not (p.get("name") or p.get("email") or p.get("phone")):
        return
    if event in ("customer.created", "customer.enquiry"):
        pid = await _ensure_contact(tenant_id, p)
        lead = p.get("lead_id", "")
        if event == "customer.enquiry" and lead and pid:
            if p.get("channel") == "chat":     # a chat is a note, not a sales lead
                if not await crm_sync.link_get(tenant_id, provider, "note", lead):
                    n = await _write(tenant_id, "POST", "/Notes", {
                        "Note_Content": f"[chat] {p.get('message', '')}"[:30000],
                        "Parent_Id": {"id": pid, "module": {"api_name": "Contacts"}}})
                    await crm_sync.link_put(tenant_id, provider, "note", lead, n)
            elif not await crm_sync.link_get(tenant_id, provider, "lead", lead):
                first, last = crm_sync.split_name(p.get("name") or "")
                rec = {"Last_Name": last or first or p.get("email") or p.get("phone") or "Customer",
                       "Description": f"[{p.get('channel', 'enquiry')}] {p.get('message', '')}"[:30000],
                       "Lead_Source": "Concierge"}
                if last and first:
                    rec["First_Name"] = first
                for k, v in (("Email", p.get("email")), ("Phone", p.get("phone")), ("Company", p.get("company"))):
                    if v:
                        rec[k] = v
                await crm_sync.link_put(tenant_id, provider, "lead", lead, await _write(tenant_id, "POST", "/Leads", rec))
    elif event == "call.completed":
        sid = str(p.get("call_sid") or p.get("call_id") or "")
        if not sid or await crm_sync.link_get(tenant_id, provider, "call", sid):
            return
        pid = await _ensure_contact(tenant_id, {"phone": p.get("from") or p.get("from_number") or ""})
        start = _when(p.get("started_at"))
        secs = max(0, int((_when(p.get("ended_at")) - start).total_seconds())) if p.get("ended_at") else 0
        rec = {"Subject": "Call answered by Concierge", "Call_Type": "Inbound", "Call_Start_Time": _iso(start),
               "Call_Duration": f"{secs // 60}:{secs % 60:02d}", "Description": (p.get("transcript") or "")[:30000], **_who(pid)}
        await crm_sync.link_put(tenant_id, provider, "call", sid, await _write(tenant_id, "POST", "/Calls", rec))
    elif event.startswith("appointment."):
        aid = p.get("appointment_id", "")
        if not aid:
            return
        ev = await crm_sync.link_get(tenant_id, provider, "meeting", aid)
        if ev:
            patch: dict = {}
            if event == "appointment.rescheduled" and p.get("starts_at"):
                s = _when(p["starts_at"])
                patch = {"Start_DateTime": _iso(s), "End_DateTime": _iso(_when(p["ends_at"]) if p.get("ends_at") else s + timedelta(hours=1))}
            elif event in ("appointment.cancelled", "appointment.no_show"):
                patch = {"Description": "Cancelled" if event.endswith("cancelled") else "No-show"}
            if patch:     # appointment.completed has no Zoho event field to set; nothing is sent
                await _write(tenant_id, "PUT", f"/Events/{ev}", patch)
        elif event == "appointment.booked":
            pid = await _ensure_contact(tenant_id, p)
            s = _when(p.get("starts_at"))
            rec = {"Event_Title": f"Appointment: {p.get('name') or 'Customer'}"[:255], "Start_DateTime": _iso(s),
                   "End_DateTime": _iso(_when(p["ends_at"]) if p.get("ends_at") else s + timedelta(hours=1)),
                   "Description": (p.get("notes") or "")[:30000], **_who(pid)}
            await crm_sync.link_put(tenant_id, provider, "meeting", aid, await _write(tenant_id, "POST", "/Events", rec))
    elif event == "quote.accepted":
        qid = p.get("quote_id", "")
        if not qid or await crm_sync.link_get(tenant_id, provider, "deal", qid):
            return
        c = p.get("contact") or {}
        pid = await _ensure_contact(tenant_id, {"name": c.get("name") or p.get("customer_name", ""),
                                                "email": c.get("email") or p.get("customer_email", ""),
                                                "phone": c.get("phone", ""), "company": c.get("company", "")})
        number = p.get("number") or p.get("quote_number") or ""
        rec = {"Deal_Name": f"Quote {number}".strip(), "Amount": round((p.get("total_cents") or 0) / 100, 2),
               "Stage": "Closed Won", "Closing_Date": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
        if pid:
            rec["Contact_Name"] = {"id": pid}
        await crm_sync.link_put(tenant_id, provider, "deal", qid, await _write(tenant_id, "POST", "/Deals", rec))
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
            rec["Due_Date"] = _when(p["due_at"]).strftime("%Y-%m-%d")
        await crm_sync.link_put(tenant_id, provider, "task", tid, await _write(tenant_id, "POST", "/Tasks", rec))


async def list_changed(tenant_id, since_ms: int) -> list[dict]:
    mapping = await crm_sync.get_mapping(tenant_id, provider)
    since = _iso(datetime.fromtimestamp(since_ms / 1000, timezone.utc))
    fields = ",".join(dict.fromkeys([*mapping.values(), "Modified_Time"]))
    r = await _call(tenant_id, "GET", V + "/Contacts", headers={"If-Modified-Since": since},
                    query=f"?fields={quote(fields, safe=',')}&sort_by=Modified_Time&sort_order=asc&per_page=100")
    out = []
    for it in r.get("data") or []:
        co = it.get(mapping["company"])
        out.append({"external_id": str(it["id"]), "email": str(it.get(mapping["email"]) or ""),
                    "phone": str(it.get(mapping["phone"]) or ""),
                    "company": str(co.get("name", "") if isinstance(co, dict) else co or ""),
                    "first_name": str(it.get(mapping["first_name"]) or ""), "last_name": str(it.get(mapping["last_name"]) or ""),
                    "modified_ms": int(_when(it.get("Modified_Time")).timestamp() * 1000)})
    return out


async def get_contact(tenant_id, *, email="", phone="", external_id="") -> dict | None:
    mapping = await crm_sync.get_mapping(tenant_id, provider)
    if not external_id:
        external_id = await _find(tenant_id, mapping, email, phone) or ""
        if not external_id:
            return None
    fields = ",".join(dict.fromkeys([*mapping.values(), "Modified_Time"]))
    try:
        r = await _call(tenant_id, "GET", f"{V}/Contacts/{external_id}", query=f"?fields={quote(fields, safe=',')}")
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            raise crm_sync.CrmGone(external_id) from exc
        raise
    rows = r.get("data") or []
    if not rows:
        raise crm_sync.CrmGone(external_id)
    it, co = rows[0], rows[0].get(mapping["company"])
    return {"external_id": str(it["id"]), "email": str(it.get(mapping["email"]) or ""),
            "phone": str(it.get(mapping["phone"]) or ""),
            "company": str(co.get("name", "") if isinstance(co, dict) else co or ""),
            "first_name": str(it.get(mapping["first_name"]) or ""), "last_name": str(it.get(mapping["last_name"]) or ""),
            "modified_ms": int(_when(it.get("Modified_Time")).timestamp() * 1000)}


class _Adapter:
    provider = provider
    get_contact = staticmethod(get_contact)
    default_map = default_map
    push = staticmethod(push)
    list_changed = staticmethod(list_changed)


crm_sync.register(_Adapter)
