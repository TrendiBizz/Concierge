"""Voicemail drops: a pre-recorded message left on a contact's voicemail, never played to a person who answers.

Why it is strict (a drop is a phone call to a person, so telemarketing/consent rules apply: TCPA in the US, the Unsolicited
Electronic Messages / Telecommunications Information Privacy rules and Do Not Call register in NZ, Ofcom/PECR in the UK):
  * OFF by default. Nothing is dialled unless VOICEMAIL_DROPS_ENABLED=true AND Twilio is configured AND the business has a
    designated phone number. Without that, drops sit queued and the owner is told so. No money is spent by queueing.
  * Only to a lead who agreed to be contacted (consent_contact), never to a number in opt_outs, only if the owner has
    authorised the telephone channel, at most one drop per number per 7 days, only 09:00-19:00 local time.
  * Re-checked at dial time, not just when queued (a person who opts out after queueing is skipped).
  * Answering-machine detection: if a human answers, the call is hung up and nothing is played.
  * The business must be named and an opt-out given: spoken scripts get both added automatically; an uploaded audio file
    needs the owner to confirm it already says both.
Feature is a tool, not legal advice; owners remain responsible for their own consent records.
"""
import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape as xml_escape
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import casetimeline, channel_authorization, db, owner_auth
from .config import get_settings
from .contact import normalize_phone
from .outbox import next_allowed_send

log = logging.getLogger("concierge.voicemail_drops")
router = APIRouter(prefix="/owner/voicemail-drops", tags=["voicemail-drops"])
public_router = APIRouter(prefix="/api/v1/phone/twilio", tags=["voicemail-drops"])
START_HOUR, END_HOUR, MIN_GAP_DAYS, MAX_RECORDINGS = 9, 19, 7, 20
OPT_OUT_LINE = "To stop these calls, text STOP to this number or tell us and we will remove you."


class RecordingIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    script: str = Field(default="", max_length=500)
    audio_url: str = Field(default="", max_length=500)
    confirm_audio_names_business_and_opt_out: bool = False


class DropIn(BaseModel):
    lead_id: str
    recording_id: str


def delivery_ready(tenant_designated: str | None = None) -> bool:
    s = get_settings()
    return bool(s.voicemail_drops_enabled and s.twilio_account_sid.startswith("AC") and s.twilio_auth_token
                and s.public_base_url.startswith("https://") and (tenant_designated is None or tenant_designated))


async def eligibility(tenant: dict, lead: dict, now: datetime | None = None) -> tuple[str, str]:
    """('ok', e164) or (reason, ''). Used when queueing AND again just before dialling."""
    if not await channel_authorization.is_authorized(tenant["id"], "telephone"):
        return "telephone_not_authorised", ""
    if not lead.get("consent_contact"):
        return "no_consent", ""
    number = normalize_phone(lead.get("phone") or "", casetimeline.tenant_country_code(tenant))
    if not number or not re.fullmatch(r"\+[1-9]\d{6,14}", number):
        return "no_valid_number", ""
    if await db.pool().fetchval("SELECT 1 FROM opt_outs WHERE tenant_id=$1 AND contact IN ($2,$3)", tenant["id"], number, number.lstrip("+")):
        return "opted_out", ""
    since = (now or datetime.now(timezone.utc)) - timedelta(days=MIN_GAP_DAYS)
    if await db.pool().fetchval(
            "SELECT 1 FROM voicemail_drops WHERE tenant_id=$1 AND to_number=$2 AND created_at>$3 AND status IN ('queued','placed','delivered')",
            tenant["id"], number, since):
        return "too_soon", ""
    return "ok", number


_REASONS = {"telephone_not_authorised": "Authorise the telephone channel first (Permissions).",
            "no_consent": "This person has not agreed to be contacted.",
            "no_valid_number": "There is no valid phone number for this person.",
            "opted_out": "This person has opted out.",
            "too_soon": f"A voicemail drop was already queued or sent to this number in the last {MIN_GAP_DAYS} days."}


async def queue(tenant: dict, lead_id, recording_id, source: str = "owner") -> dict:
    lead = await db.pool().fetchrow("SELECT * FROM leads WHERE id=$1::uuid AND tenant_id=$2", str(lead_id), tenant["id"])
    rec = await db.pool().fetchrow("SELECT * FROM voicemail_recordings WHERE id=$1::uuid AND tenant_id=$2", str(recording_id), tenant["id"])
    if not (lead and rec):
        raise HTTPException(404, "Lead or recording not found")
    why, number = await eligibility(tenant, dict(lead))
    if why != "ok":
        raise HTTPException(409, _REASONS[why])
    when = next_allowed_send(ZoneInfo(tenant["timezone"]), datetime.now(timezone.utc), START_HOUR, END_HOUR)
    row = await db.pool().fetchrow(
        "INSERT INTO voicemail_drops(tenant_id,lead_id,recording_id,to_number,scheduled_for,source) VALUES($1,$2,$3,$4,$5,$6) RETURNING id",
        tenant["id"], lead["id"], rec["id"], number, when, source)
    return {"id": str(row["id"]), "scheduled_for": when.isoformat(), "delivery_enabled": delivery_ready()}


# ---- dialling (only when explicitly enabled) --------------------------------------------------------------------

async def _place(from_number: str, to_number: str, drop_id: str) -> str:
    s = get_settings()
    base = s.public_base_url.rstrip("/")
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as c:
        r = await c.post(f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}/Calls.json",
                         auth=(s.twilio_account_sid, s.twilio_auth_token),
                         data={"From": from_number, "To": to_number, "Url": f"{base}/api/v1/phone/twilio/vmdrop/{drop_id}",
                               "MachineDetection": "DetectMessageEnd", "Timeout": "30"})
    if r.status_code not in (200, 201):
        raise RuntimeError(f"provider rejected call ({r.status_code})")
    return r.json().get("sid", "")


async def deliver_due(place=None, limit: int = 20) -> int:
    """Dial due drops. Returns how many calls were placed. A no-op unless delivery is explicitly enabled."""
    place = place or _place
    if not delivery_ready():
        return 0
    placed = 0
    rows = await db.pool().fetch(
        "SELECT * FROM voicemail_drops WHERE status='queued' AND scheduled_for<=now() ORDER BY scheduled_for LIMIT $1", limit)
    for d in rows:
        tenant = await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", d["tenant_id"])
        lead = await db.pool().fetchrow("SELECT * FROM leads WHERE id=$1", d["lead_id"]) if d["lead_id"] else None
        setup = await db.pool().fetchrow("SELECT designated_number FROM managed_phone_setups WHERE tenant_id=$1", d["tenant_id"])
        claimed = await db.pool().fetchval("UPDATE voicemail_drops SET status='placing' WHERE id=$1 AND status='queued' RETURNING 1", d["id"])
        if not claimed:
            continue
        why = "ok"
        if not (tenant and lead and setup):
            why = "missing_data"
        else:
            # re-check consent/opt-out now; our own queued row must not trip the frequency cap
            why, _ = await eligibility(dict(tenant), dict(lead))
            if why == "too_soon":
                why = "ok"
            h = datetime.now(timezone.utc).astimezone(ZoneInfo(tenant["timezone"])).hour
            if why == "ok" and not (START_HOUR <= h < END_HOUR):
                await db.pool().execute("UPDATE voicemail_drops SET status='queued' WHERE id=$1", d["id"])   # outside hours: try later
                continue
        if why != "ok":
            await db.pool().execute("UPDATE voicemail_drops SET status='skipped', reason=$2 WHERE id=$1", d["id"], why)
            continue
        try:
            sid = await place(setup["designated_number"], d["to_number"], str(d["id"]))
            await db.pool().execute("UPDATE voicemail_drops SET status='placed', call_sid=$2, placed_at=now() WHERE id=$1", d["id"], sid)
            placed += 1
        except Exception:
            log.warning("voicemail drop %s not placed", d["id"], exc_info=True)
            await db.pool().execute("UPDATE voicemail_drops SET status='failed', reason='provider_error' WHERE id=$1", d["id"])
    return placed


async def run_forever(stop, interval_seconds: int = 120) -> None:
    while not stop.is_set():
        try:
            await deliver_due()
        except Exception:
            log.exception("voicemail drop sweep failed; will retry")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            pass


def twiml_for(business: str, rec: dict, answered_by: str) -> str:
    """Machine -> play the message. Anything else (human, unknown, fax) -> hang up, play nothing."""
    if not answered_by.startswith("machine_end"):
        return '<?xml version="1.0" encoding="UTF-8"?><Response><Hangup/></Response>'
    if rec["audio_url"]:
        say = f"<Play>{xml_escape(rec['audio_url'])}</Play>"
    else:
        text = f"Hello, this is a message from {business}. {rec['script']} {OPT_OUT_LINE}"
        say = f"<Say>{xml_escape(text)}</Say>"
    return f'<?xml version="1.0" encoding="UTF-8"?><Response><Pause length="1"/>{say}</Response>'


@public_router.post("/vmdrop/{drop_id}")
async def vmdrop_twiml(drop_id: str, request: Request):
    from . import forms, phone_relay
    form = {k: str(v) for k, v in (await forms.read_form(request)).items()}
    url = phone_relay.external_url(f"/api/v1/phone/twilio/vmdrop/{drop_id}")
    if not phone_relay.signed(url, form, request.headers.get("x-twilio-signature", "")):
        raise HTTPException(403, "Invalid signature")
    try:
        d = await db.pool().fetchrow(
            "SELECT d.*, t.name AS business, r.script, r.audio_url FROM voicemail_drops d JOIN tenants t ON t.id=d.tenant_id "
            "JOIN voicemail_recordings r ON r.id=d.recording_id WHERE d.id=$1::uuid", drop_id)
    except Exception:
        d = None
    if not d or d["status"] not in ("placed", "delivered"):
        return Response('<?xml version="1.0" encoding="UTF-8"?><Response><Hangup/></Response>', media_type="text/xml")
    by = (form.get("AnsweredBy") or "").lower()
    xml = twiml_for(d["business"], dict(d), by)
    await db.pool().execute("UPDATE voicemail_drops SET status=$2, answered_by=$3 WHERE id=$1 AND status='placed'",
                            d["id"], "delivered" if by.startswith("machine_end") else "skipped", by[:30])
    return Response(xml, media_type="text/xml")


# ---- owner API ---------------------------------------------------------------------------------------------------

@router.get("/recordings")
async def list_recordings(user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch("SELECT id,name,script,audio_url FROM voicemail_recordings WHERE tenant_id=$1 ORDER BY created_at DESC", user["tenant_id"])
    return {"recordings": [{**dict(r), "id": str(r["id"])} for r in rows]}


@router.post("/recordings")
async def add_recording(body: RecordingIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    script, url = body.script.strip(), body.audio_url.strip()
    if bool(script) == bool(url):
        raise HTTPException(400, "Give either spoken text or an audio link, not both")
    if url and not (url.startswith("https://") and re.search(r"\.(mp3|wav)(\?|$)", url, re.I)):
        raise HTTPException(400, "Audio must be an https link to an mp3 or wav file")
    if url and not body.confirm_audio_names_business_and_opt_out:
        raise HTTPException(400, "Confirm the recording names your business and tells people how to stop calls")
    if await db.pool().fetchval("SELECT count(*) FROM voicemail_recordings WHERE tenant_id=$1", user["tenant_id"]) >= MAX_RECORDINGS:
        raise HTTPException(400, f"Up to {MAX_RECORDINGS} recordings")
    r = await db.pool().fetchrow("INSERT INTO voicemail_recordings(tenant_id,name,script,audio_url) VALUES($1,$2,$3,$4) RETURNING id",
                                 user["tenant_id"], body.name.strip(), script, url)
    return {"id": str(r["id"])}


@router.delete("/recordings/{rid}")
async def delete_recording(rid: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    try:
        ok = await db.pool().fetchval("DELETE FROM voicemail_recordings WHERE id=$1::uuid AND tenant_id=$2 RETURNING 1", rid, user["tenant_id"])
    except Exception:
        ok = None
    if not ok:
        raise HTTPException(404, "Recording not found")
    return {"ok": True}


@router.post("")
async def create_drop(body: DropIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    tenant = dict(await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", user["tenant_id"]))
    return await queue(tenant, body.lead_id, body.recording_id)


@router.get("")
async def list_drops(user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch(
        "SELECT d.id,d.status,d.reason,d.to_number,d.scheduled_for,l.name FROM voicemail_drops d LEFT JOIN leads l ON l.id=d.lead_id "
        "WHERE d.tenant_id=$1 ORDER BY d.created_at DESC LIMIT 100", user["tenant_id"])
    return {"delivery_enabled": delivery_ready(),
            "drops": [{"id": str(r["id"]), "status": r["status"], "reason": r["reason"], "name": r["name"] or "",
                       "scheduled_for": r["scheduled_for"].isoformat()} for r in rows]}


@router.post("/{did}/cancel")
async def cancel_drop(did: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    try:
        ok = await db.pool().fetchval("UPDATE voicemail_drops SET status='cancelled' WHERE id=$1::uuid AND tenant_id=$2 AND status='queued' RETURNING 1",
                                      did, user["tenant_id"])
    except Exception:
        ok = None
    if not ok:
        raise HTTPException(404, "No queued drop with that id")
    return {"ok": True}
