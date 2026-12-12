"""WhatsApp business-initiated messages (approved templates) to leads who opted in to WhatsApp, queued and sent consent-gated.

Replies inside an open 24-hour customer window already exist (meta_inbound owner_meta_reply). This adds the other half: starting a
conversation, which WhatsApp only allows with a Meta-approved template and the person's explicit opt-in.

Rules enforced here, not left to the owner:
  * WhatsApp opt-in is its own consent (leads.consent_whatsapp + the basis and time it was given); consent_contact is not enough.
  * Never to a number in opt_outs; a "STOP"/"UNSUBSCRIBE" reply on WhatsApp withdraws consent and adds the opt-out immediately.
  * Template messages only (no free text): the template must be one Meta already approved for the owner's own WhatsApp Business Account.
  * At most 3 per number per 7 days, only 08:00-21:00 local, re-checked at send time.
  * Sent through the owner's own connected WABA with their token. Meta bills conversation fees to the owner's WABA, not us; nothing here buys anything.
  * Needs Meta messaging enabled on the server and a connected WhatsApp channel; otherwise messages stay queued and the owner is told why.
"""
import asyncio
import json
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import casetimeline, crypto_vault, db, meta_inbound, owner_auth
from .contact import normalize_phone
from .outbox import next_allowed_send

log = logging.getLogger("concierge.whatsapp_outbound")
router = APIRouter(prefix="/owner/whatsapp", tags=["whatsapp"])
START_HOUR, END_HOUR, MAX_PER_WEEK = 8, 21, 3
STOP_WORDS = {"stop", "unsubscribe", "cancel", "end", "quit", "stop all"}
TEMPLATE_RE, LANG_RE = re.compile(r"^[a-z0-9_]{1,512}$"), re.compile(r"^[a-zA-Z]{2,3}(?:_[A-Za-z0-9]{2,4})?$")


class ConsentIn(BaseModel):
    consent: bool
    basis: str = Field(default="", max_length=300)


class SendIn(BaseModel):
    lead_id: str
    template_name: str = Field(min_length=1, max_length=512)
    language: str = Field(default="en", max_length=16)
    variables: list[str] = Field(default_factory=list, max_length=10)


def digits_for(tenant: dict, phone: str) -> str:
    n = normalize_phone(phone or "", casetimeline.tenant_country_code(tenant)) or ""
    d = re.sub(r"\D", "", n)
    return d if 7 <= len(d) <= 15 else ""


def clean_vars(variables: list[str]) -> list[str]:
    """Meta rejects empty parameters, newlines and tabs in template variables."""
    out = [" ".join(str(v).split())[:200] for v in variables]
    if any(not v for v in out):
        raise HTTPException(400, "Template variables cannot be empty")
    return out


async def connected(tenant_id) -> bool:
    return bool(meta_inbound.is_enabled() and await db.pool().fetchval(
        "SELECT 1 FROM tenant_meta_channels WHERE tenant_id=$1 AND channel='whatsapp' AND enabled LIMIT 1", tenant_id))


async def eligibility(tenant: dict, lead: dict) -> tuple[str, str]:
    """('ok', digits) or (reason, ''). Used when queueing and again just before sending."""
    if not lead.get("consent_whatsapp"):
        return "no_whatsapp_consent", ""
    d = digits_for(tenant, lead.get("phone") or "")
    if not d:
        return "no_valid_number", ""
    if await db.pool().fetchval("SELECT 1 FROM opt_outs WHERE tenant_id=$1 AND contact IN ($2,$3)", tenant["id"], "+" + d, d):
        return "opted_out", ""
    return "ok", d


_WHY = {"no_whatsapp_consent": "This person has not agreed to WhatsApp messages. Record their opt-in first.",
        "no_valid_number": "There is no valid phone number for this person.", "opted_out": "This person has opted out.",
        "too_many": f"No more than {MAX_PER_WEEK} WhatsApp messages per number per week."}


async def queue(tenant: dict, lead_id, template_name: str, language: str = "en", variables: list[str] | None = None, source: str = "owner") -> dict:
    from . import addons
    await addons.require(tenant["id"], "whatsapp")        # no-op unless ADDONS_ENFORCED
    if not TEMPLATE_RE.fullmatch(template_name or "") or not LANG_RE.fullmatch(language or ""):
        raise HTTPException(400, "Invalid WhatsApp template name or language")
    variables = clean_vars(variables or [])
    lead = await db.pool().fetchrow("SELECT * FROM leads WHERE id=$1::uuid AND tenant_id=$2", str(lead_id), tenant["id"])
    if not lead:
        raise HTTPException(404, "Lead not found")
    why, digits = await eligibility(tenant, dict(lead))
    if why != "ok":
        raise HTTPException(409, _WHY[why])
    if await db.pool().fetchval("SELECT count(*) FROM whatsapp_outbound WHERE tenant_id=$1 AND to_number=$2 AND created_at>now()-interval '7 days' "
                                "AND status IN ('queued','sent')", tenant["id"], digits) >= MAX_PER_WEEK:
        raise HTTPException(409, _WHY["too_many"])
    when = next_allowed_send(ZoneInfo(tenant["timezone"]), datetime.now(timezone.utc), START_HOUR, END_HOUR)
    key = f"wa:{tenant['id']}:{source}:{lead['id']}:{template_name}" if source != "owner" else None      # workflow replays never double up
    row = await db.pool().fetchrow(
        "INSERT INTO whatsapp_outbound(tenant_id,lead_id,to_number,template_name,language,variables,send_at,source,dedupe_key) "
        "VALUES($1,$2,$3,$4,$5,$6::jsonb,$7,$8,$9) ON CONFLICT (dedupe_key) WHERE dedupe_key IS NOT NULL DO NOTHING RETURNING id",
        tenant["id"], lead["id"], digits, template_name, language, json.dumps(variables), when, source, key)
    if not row:
        return {"queued": False, "reason": "already queued"}
    return {"queued": True, "id": str(row["id"]), "send_at": when.isoformat(), "connected": await connected(tenant["id"])}


async def handle_stop(tenant_id, sender_digits: str) -> int:
    """A WhatsApp 'STOP': withdraw WhatsApp consent for matching leads and record the opt-out. Returns leads changed."""
    tail = sender_digits[-8:]
    if len(tail) < 7:
        return 0
    n = await db.pool().execute(
        "UPDATE leads SET consent_whatsapp=false WHERE tenant_id=$1 AND consent_whatsapp AND right(regexp_replace(phone,'[^0-9]','','g'),8)=$2", tenant_id, tail)
    await db.pool().execute("INSERT INTO opt_outs(tenant_id,contact) VALUES($1,$2) ON CONFLICT DO NOTHING", tenant_id, "+" + sender_digits)
    await db.pool().execute("UPDATE whatsapp_outbound SET status='cancelled', reason='opted_out' WHERE tenant_id=$1 AND to_number=$2 AND status='queued'", tenant_id, sender_digits)
    return int(n.split()[-1])


async def deliver_due(graph=None, limit: int = 20) -> int:
    """Send queued template messages that are due. Returns how many were accepted by Meta."""
    graph = graph or meta_inbound._graph_request
    sent = 0
    rows = await db.pool().fetch("SELECT * FROM whatsapp_outbound WHERE licence_access(tenant_id,'sms') AND status='queued' AND send_at<=now() ORDER BY send_at LIMIT $1", limit)
    for r in rows:
        if not await db.pool().fetchval("UPDATE whatsapp_outbound SET status='sending' WHERE id=$1 AND status='queued' RETURNING 1", r["id"]):
            continue
        async def done(status: str, reason: str = "", mid: str = "") -> None:
            await db.pool().execute("UPDATE whatsapp_outbound SET status=$2, reason=$3, external_message_id=$4, sent_at=CASE WHEN $2='sent' THEN now() END WHERE id=$1",
                                    r["id"], status, reason[:200], mid)
        tenant = await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", r["tenant_id"])
        lead = await db.pool().fetchrow("SELECT * FROM leads WHERE id=$1", r["lead_id"]) if r["lead_id"] else None
        if not (tenant and lead):
            await done("skipped", "missing_data")
            continue
        why, _ = await eligibility(dict(tenant), dict(lead))
        if why != "ok":
            await done("skipped", why)
            continue
        h = datetime.now(timezone.utc).astimezone(ZoneInfo(tenant["timezone"])).hour
        if not (START_HOUR <= h < END_HOUR):
            await db.pool().execute("UPDATE whatsapp_outbound SET status='queued' WHERE id=$1", r["id"])
            continue
        ch = await db.pool().fetchrow("SELECT external_id, access_token_enc FROM tenant_meta_channels WHERE tenant_id=$1 AND channel='whatsapp' AND enabled "
                                      "ORDER BY created_at DESC LIMIT 1", r["tenant_id"])
        if not (meta_inbound.is_enabled() and ch):
            await db.pool().execute("UPDATE whatsapp_outbound SET status='queued' WHERE id=$1", r["id"])      # not connected yet: wait, do not fail
            continue
        try:
            token = crypto_vault.decrypt_text(ch["access_token_enc"], aad=f"meta:{r['tenant_id']}:whatsapp")
            variables = json.loads(r["variables"]) if isinstance(r["variables"], str) else r["variables"]
            template = {"name": r["template_name"], "language": {"code": r["language"]}}
            if variables:
                template["components"] = [{"type": "body", "parameters": [{"type": "text", "text": v} for v in variables]}]
            status, resp = await graph("POST", f"{ch['external_id']}/messages", token=token,
                                       json_body={"messaging_product": "whatsapp", "to": r["to_number"], "type": "template", "template": template})
        except Exception:
            log.warning("whatsapp send %s failed", r["id"], exc_info=True)
            await done("failed", "send_error")
            continue
        if status >= 300:
            await done("failed", str(((resp.get("error") or {}).get("message")) or "rejected by Meta"))
            continue
        mid = str(((resp.get("messages") or [{}])[0] or {}).get("id") or "") or f"out:whatsapp:{secrets.token_hex(12)}"
        await done("sent", "", mid)
        await db.pool().execute(
            "INSERT INTO meta_inbound_messages(tenant_id,channel,channel_external_id,external_message_id,sender_id,sender_name,text,template_name,direction) "
            "VALUES($1,'whatsapp',$2,$3,$4,'',$5,$6,'out') ON CONFLICT DO NOTHING",
            r["tenant_id"], ch["external_id"], mid, r["to_number"], f"[Template: {r['template_name']}]", r["template_name"])
        sent += 1
    return sent


async def run_forever(stop, interval_seconds: int = 120) -> None:
    while not stop.is_set():
        try:
            await deliver_due()
        except Exception:
            log.exception("whatsapp sweep failed; will retry")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            pass


# ---- owner API ----------------------------------------------------------------------------------

@router.put("/consent/{lead_id}")
async def set_consent(lead_id: str, body: ConsentIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if body.consent and len(body.basis.strip()) < 5:
        raise HTTPException(400, "Say where this person agreed (for example: ticked the WhatsApp box on our contact form on 3 Dec)")
    try:
        ok = await db.pool().fetchval(
            "UPDATE leads SET consent_whatsapp=$3, consent_whatsapp_basis=$4, consent_whatsapp_at=CASE WHEN $3 THEN now() END "
            "WHERE id=$1::uuid AND tenant_id=$2 RETURNING 1", lead_id, user["tenant_id"], body.consent, body.basis.strip() if body.consent else "")
    except Exception:
        ok = None
    if not ok:
        raise HTTPException(404, "Lead not found")
    return {"ok": True, "consent": body.consent}


@router.post("/send")
async def send(body: SendIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    tenant = dict(await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", user["tenant_id"]))
    return await queue(tenant, body.lead_id, body.template_name.strip(), body.language.strip(), body.variables)


@router.get("")
async def list_outbound(user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch(
        "SELECT w.id,w.status,w.reason,w.template_name,w.send_at,l.name FROM whatsapp_outbound w LEFT JOIN leads l ON l.id=w.lead_id "
        "WHERE w.tenant_id=$1 ORDER BY w.created_at DESC LIMIT 100", user["tenant_id"])
    return {"connected": await connected(user["tenant_id"]),
            "messages": [{"id": str(r["id"]), "status": r["status"], "reason": r["reason"], "template": r["template_name"], "name": r["name"] or "",
                          "send_at": r["send_at"].isoformat()} for r in rows]}


@router.post("/{mid}/cancel")
async def cancel(mid: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    try:
        ok = await db.pool().fetchval("UPDATE whatsapp_outbound SET status='cancelled' WHERE id=$1::uuid AND tenant_id=$2 AND status='queued' RETURNING 1", mid, user["tenant_id"])
    except Exception:
        ok = None
    if not ok:
        raise HTTPException(404, "No queued message with that id")
    return {"ok": True}
