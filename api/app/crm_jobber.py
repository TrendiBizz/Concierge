"""Jobber native connector (developer app, OAuth, GraphQL). Disabled until JOBBER_CLIENT_ID/SECRET exist.

Jobber is field-service software, not a sales CRM: it has clients, requests, quotes, jobs and notes, but
no calls, deals or free-standing calendar events. So: contacts -> clients; form enquiries -> requests
(message as a request note); bookings -> a request with an assessment time; chats, calls, reschedules,
cancellations, accepted quotes and to-dos -> notes on the client (or the booking's request). Creating
Jobber quotes/jobs is not done (they need a property and line items). Linked in integration_links, so a
replay never duplicates. In: clients changed in Jobber are polled via crm_sync. Fake Jobber tests only.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from . import crm_sync, integrations

provider = "jobber"
GQL = "https://api.getjobber.com/api/graphql"
VERSION = "2025-01-20"
# Jobber's client schema is fixed: the field mapping is accepted for consistency but not used.
default_map = {"email": "emails", "phone": "phones", "company": "companyName",
               "first_name": "firstName", "last_name": "lastName"}
LINKED = ("customer.created", "customer.enquiry", "call.completed", "appointment.booked",
          "appointment.rescheduled", "appointment.cancelled", "appointment.no_show",
          "appointment.completed", "quote.accepted", "task.created")

CLIENT_FIELDS = "id firstName lastName companyName emails { address primary } phones { number primary }"


def gql_headers(token: str) -> dict:
    return {"Authorization": "Bearer " + token, "Content-Type": "application/json", "Accept": "application/json",
            "X-JOBBER-GRAPHQL-VERSION": VERSION}


async def _gql(tenant_id, query: str, variables: dict, root: str | None = None) -> dict:
    creds = await integrations._fresh(tenant_id, provider)
    r = await integrations.http("POST", GQL, headers=gql_headers(creds["access_token"]),
                                content=json.dumps({"query": query, "variables": variables}))
    if r.status_code >= 300:
        raise RuntimeError(f"Jobber GraphQL failed (HTTP {r.status_code})")
    out = r.json()
    if out.get("errors"):     # GraphQL reports failures (incl. throttling) as HTTP 200 + errors
        raise RuntimeError("Jobber GraphQL error: " + str((out["errors"][0] or {}).get("message", ""))[:120])
    data = out.get("data") or {}
    if root:
        data = data.get(root) or {}
        if data.get("userErrors"):
            raise RuntimeError("Jobber rejected the record: " + str(data["userErrors"][0].get("message", ""))[:120])
    return data


def _when(raw) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _digits(v: str) -> str:
    return "".join(c for c in v if c.isdigit())


def _client_input(name: str, email: str, phone: str, company: str) -> dict:
    first, last = crm_sync.split_name(name)
    inp: dict = {}
    if first:
        inp["firstName"] = first
    if last:
        inp["lastName"] = last
    if company:
        inp["companyName"] = company[:255]
    if email:
        inp["emails"] = [{"description": "MAIN", "primary": True, "address": email}]
    if phone:
        inp["phones"] = [{"description": "MAIN", "primary": True, "number": phone}]
    return inp


async def _find(tenant_id, email: str, phone: str) -> str | None:
    q = "query ClientSearch($term: String!) { clients(first: 5, searchTerm: $term) { nodes { id emails { address } phones { number } } } }"
    for val, ok in ((email, lambda n: any((e["address"] or "").lower() == email.lower() for e in n.get("emails") or [])),
                    (phone, lambda n: any(_digits(x["number"] or "") == _digits(phone) for x in n.get("phones") or []))):
        if not val:
            continue
        for n in (await _gql(tenant_id, q, {"term": val})).get("clients", {}).get("nodes") or []:
            if ok(n):          # search is fuzzy; only an exact email/phone counts as the same person
                return str(n["id"])
    return None


async def _ensure_client(tenant_id, p: dict) -> str | None:
    async with crm_sync.contact_lock(tenant_id, provider):
        return await _ensure_client_unlocked(tenant_id, p)


async def _ensure_client_unlocked(tenant_id, p: dict) -> str | None:
    email, phone = (p.get("email") or "").strip(), (p.get("phone") or "").strip()
    name, company = (p.get("name") or "").strip(), (p.get("company") or "").strip()
    case = await crm_sync.case_for_event(tenant_id, case_key=p.get("case_key", ""), phone=phone, email=email)
    if case:
        name, company = name or case["display_name"], company or case["company"]
        email, phone = email or case["primary_email"], phone or case["primary_phone"]
    if not (email or phone):
        return None
    key = (case["case_key"] if case else "") or p.get("case_key") or (f"email:{email}" if email else f"phone:{phone}")
    first, last = crm_sync.split_name(name)
    h = crm_sync.fields_hash(email, phone, company, first, last)
    ext = await crm_sync.link_get(tenant_id, provider, "contact", key)
    if ext and await crm_sync.link_get(tenant_id, provider, "hash", key) == h:
        return ext
    inp = _client_input(name or email or phone, email, phone, company)
    ext = ext or await _find(tenant_id, email, phone)
    if ext:
        await _gql(tenant_id, "mutation ClientEdit($clientId: EncodedId!, $input: ClientEditInput!) { clientEdit(clientId: $clientId, input: $input) { client { id } userErrors { message } } }",
                   {"clientId": ext, "input": inp}, "clientEdit")
    else:
        r = await _gql(tenant_id, "mutation ClientCreate($input: ClientCreateInput!) { clientCreate(input: $input) { client { id } userErrors { message } } }",
                       {"input": inp}, "clientCreate")
        ext = str(r["client"]["id"])
    await crm_sync.link_put(tenant_id, provider, "contact", key, ext)
    await crm_sync.link_put(tenant_id, provider, "hash", key, h)
    return ext


async def _note(tenant_id, kind: str, key: str, client_id: str, text: str) -> None:
    """One note per (kind, key): a replayed event never writes it twice."""
    if await crm_sync.link_get(tenant_id, provider, kind, key):
        return
    r = await _gql(tenant_id, "mutation ClientNote($clientId: EncodedId!, $input: ClientCreateNoteInput!) { clientCreateNote(clientId: $clientId, input: $input) { clientNote { id } userErrors { message } } }",
                   {"clientId": client_id, "input": {"message": text[:10000]}}, "clientCreateNote")
    await crm_sync.link_put(tenant_id, provider, kind, key, str((r.get("clientNote") or {}).get("id", "1")))


async def _request_note(tenant_id, kind: str, key: str, request_id: str, text: str) -> None:
    if await crm_sync.link_get(tenant_id, provider, kind, key):
        return
    r = await _gql(tenant_id, "mutation RequestNote($requestId: EncodedId!, $input: RequestCreateNoteInput!) { requestCreateNote(requestId: $requestId, input: $input) { requestNote { id } userErrors { message } } }",
                   {"requestId": request_id, "input": {"message": text[:10000]}}, "requestCreateNote")
    await crm_sync.link_put(tenant_id, provider, kind, key, str((r.get("requestNote") or {}).get("id", "1")))


async def _request(tenant_id, client_id: str, title: str, assessment: dict | None = None) -> str:
    inp: dict = {"clientId": client_id, "title": title[:255]}
    if assessment:
        inp["assessment"] = assessment
    r = await _gql(tenant_id, "mutation RequestCreate($input: RequestCreateInput!) { requestCreate(input: $input) { request { id } userErrors { message } } }",
                   {"input": inp}, "requestCreate")
    return str(r["request"]["id"])


async def push(tenant_id, event: str, p: dict) -> None:
    if event not in LINKED:
        return
    if event == "customer.enquiry" and p.get("channel") == "chat" and not (p.get("name") or p.get("email") or p.get("phone")):
        return
    if event in ("customer.created", "customer.enquiry"):
        cid = await _ensure_client(tenant_id, p)
        lead = p.get("lead_id", "")
        if event == "customer.enquiry" and lead and cid:
            msg = p.get("message", "")
            if p.get("channel") == "chat":     # a chat is a note, not a request for work
                await _note(tenant_id, "note", lead, cid, f"[chat] {msg}")
            elif not await crm_sync.link_get(tenant_id, provider, "lead", lead):
                rid = await _request(tenant_id, cid, f"Enquiry: {p.get('name') or p.get('email') or p.get('phone') or 'Customer'}")
                await crm_sync.link_put(tenant_id, provider, "lead", lead, rid)
                await _request_note(tenant_id, "leadnote", lead, rid, f"[{p.get('channel', 'enquiry')}] {msg}")
    elif event == "call.completed":
        sid = str(p.get("call_sid") or p.get("call_id") or "")
        if not sid:
            return
        cid = await _ensure_client(tenant_id, {"phone": p.get("from") or p.get("from_number") or ""})
        if not cid:
            return
        secs = max(0, int((_when(p.get("ended_at")) - _when(p.get("started_at"))).total_seconds())) if p.get("ended_at") else 0
        await _note(tenant_id, "call", sid, cid, f"Call answered by Concierge ({secs // 60}:{secs % 60:02d})\n{p.get('transcript') or ''}")
    elif event.startswith("appointment."):
        aid = p.get("appointment_id", "")
        if not aid:
            return
        rid = await crm_sync.link_get(tenant_id, provider, "meeting", aid)
        if rid:      # Jobber assessments are not edited here: changes are recorded as a note on the booking's request
            text = {"appointment.rescheduled": f"Rescheduled to {p.get('starts_at') or ''}", "appointment.cancelled": "Cancelled",
                    "appointment.no_show": "No-show", "appointment.completed": "Completed"}.get(event, "")
            if text:
                await _request_note(tenant_id, "apptnote", f"{aid}:{event}:{p.get('starts_at') or ''}", rid, text)
        elif event == "appointment.booked":
            cid = await _ensure_client(tenant_id, p)
            if not cid:
                return
            s = _when(p.get("starts_at"))
            rid = await _request(tenant_id, cid, f"Appointment: {p.get('name') or 'Customer'}", {
                "startAt": _iso(s), "endAt": _iso(_when(p["ends_at"]) if p.get("ends_at") else s + timedelta(hours=1)),
                "instructions": (p.get("notes") or "")[:2000]})
            await crm_sync.link_put(tenant_id, provider, "meeting", aid, rid)
    elif event == "quote.accepted":
        qid = p.get("quote_id", "")
        if not qid:
            return
        c = p.get("contact") or {}
        cid = await _ensure_client(tenant_id, {"name": c.get("name") or p.get("customer_name", ""),
                                               "email": c.get("email") or p.get("customer_email", ""),
                                               "phone": c.get("phone", ""), "company": c.get("company", "")})
        if cid:
            number = p.get("number") or p.get("quote_number") or ""
            await _note(tenant_id, "deal", qid, cid, f"Quote {number} accepted: {round((p.get('total_cents') or 0) / 100, 2):.2f} {p.get('currency') or ''}".strip())
    elif event == "task.created":
        tid = p.get("task_id", "")
        if not tid or not p.get("case_id"):
            return      # a Jobber note must belong to a client
        from . import db
        row = await db.pool().fetchrow("SELECT case_key FROM customer_cases WHERE id=$1 AND tenant_id=$2", p["case_id"], tenant_id)
        cid = await _ensure_client(tenant_id, {"case_key": row["case_key"]}) if row else None
        if cid:
            due = f" (due {_when(p['due_at']).strftime('%Y-%m-%d')})" if p.get("due_at") else ""
            await _note(tenant_id, "task", tid, cid, f"To-do: {p.get('title') or 'To-do'}{due}\n{p.get('notes') or ''}".strip())


def _primary(items, key: str) -> str:
    items = items or []
    for it in items:
        if it.get("primary") and it.get(key):
            return str(it[key])
    return str(items[0].get(key, "")) if items else ""


async def list_changed(tenant_id, since_ms: int) -> list[dict]:
    since = _iso(datetime.fromtimestamp(since_ms / 1000, timezone.utc))
    q = ("query ClientsChanged($after: ISO8601DateTime!) { clients(first: 100, filter: { updatedAt: { after: $after } }, "
         "sort: [{ key: UPDATED_AT, direction: ASCENDING }]) { nodes { " + CLIENT_FIELDS + " updatedAt } } }")
    out = []
    for it in (await _gql(tenant_id, q, {"after": since})).get("clients", {}).get("nodes") or []:
        out.append({"external_id": str(it["id"]), "email": _primary(it.get("emails"), "address"),
                    "phone": _primary(it.get("phones"), "number"), "company": str(it.get("companyName") or ""),
                    "first_name": str(it.get("firstName") or ""), "last_name": str(it.get("lastName") or ""),
                    "modified_ms": int(_when(it.get("updatedAt")).timestamp() * 1000)})
    return out


class _Adapter:
    provider = provider
    default_map = default_map
    push = staticmethod(push)
    list_changed = staticmethod(list_changed)


crm_sync.register(_Adapter)
