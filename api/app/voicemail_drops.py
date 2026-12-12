"""Voicemail drops: a pre-recorded message left on a contact's voicemail, never played to a person who answers.

Why it is strict (a drop is a phone call to a person, so telemarketing/consent rules apply: TCPA in the US, the Unsolicited
Electronic Messages / Telecommunications Information Privacy rules and Do Not Call register in NZ, Ofcom/PECR in the UK):
  * OFF by default. Nothing is dialled unless VOICEMAIL_DROPS_ENABLED=true AND the Asterisk PBX is reachable (AMI configured, a
    shared VMDROP_SPOOL_DIR set) AND the business has a designated phone number. Everything runs on our own Asterisk: no Twilio. Without that, drops sit queued and the owner is told so. No money is spent by queueing.
  * Only to a lead who agreed to be contacted (consent_contact), never to a number in opt_outs, only if the owner has
    authorised the telephone channel, at most one drop per number per 7 days, only 09:00-19:00 local time.
  * Re-checked at dial time, not just when queued (a person who opts out after queueing is skipped).
  * Answering-machine detection (Asterisk AMD in the `concierge-vmdrop` dialplan context): only a MACHINE hears the message; a
    human, an unsure result or a hang-up gets silence and the call is ended.
  * The business must be named and an opt-out given: spoken scripts get both added automatically; an uploaded audio file
    needs the owner to confirm it already says both.
Feature is a tool, not legal advice; owners remain responsible for their own consent records.
"""
import asyncio
import hmac
import logging
import re
from hashlib import sha256
from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import asterisk_ami, casetimeline, channel_authorization, db, owner_auth
from .config import get_settings
from .contact import normalize_phone
from .outbox import next_allowed_send

log = logging.getLogger("concierge.voicemail_drops")
router = APIRouter(prefix="/owner/voicemail-drops", tags=["voicemail-drops"])
public_router = APIRouter(prefix="/api/v1/phone/asterisk", tags=["voicemail-drops"])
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
    return bool(s.voicemail_drops_enabled and asterisk_ami.from_settings(s) and s.vmdrop_spool_dir
                and (tenant_designated is None or tenant_designated))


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

def drop_sig(drop_id: str) -> str:
    """Proof the PBX callback is ours: HMAC of the drop id under the AMI secret (only the PBX and this API know it)."""
    return hmac.new(get_settings().ami_secret.encode(), f"vmdrop:{drop_id}".encode(), sha256).hexdigest()


async def _stage(drop_id: str, business: str, rec: dict) -> None:
    """Write the message where the PBX can read it: <id>.txt (spoken text) or <id>.src (downloaded audio)."""
    spool = Path(get_settings().vmdrop_spool_dir)
    if rec["audio_url"]:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as c:
            r = await c.get(rec["audio_url"])
        if r.status_code != 200 or not r.content or len(r.content) > 5_000_000:
            raise RuntimeError("audio not fetchable")
        (spool / f"{drop_id}.src").write_bytes(r.content)
    else:
        (spool / f"{drop_id}.txt").write_text(f"Hello, this is a message from {business}. {rec['script']} {OPT_OUT_LINE}")


async def _place(from_number: str, to_number: str, drop_id: str) -> str:
    """Ring the contact through our own Asterisk trunk. The call lands in the `concierge-vmdrop` dialplan context (AMD there)."""
    s = get_settings()
    config = asterisk_ami.from_settings(s)
    if not config:
        raise RuntimeError("AMI not configured")
    channel = s.asterisk_channel_dial.replace("<number>", to_number.lstrip("+"))
    await asterisk_ami.originate(config, channel, "Goto", "concierge-vmdrop,s,1", caller_id=from_number,
                                 variables={"DROP_ID": drop_id, "VMSIG": drop_sig(drop_id)}, timeout_ms=30000)
    return drop_id


async def deliver_due(place=None, limit: int = 20) -> int:
    """Dial due drops. Returns how many calls were placed. A no-op unless delivery is explicitly enabled."""
    place = place or _place
    if not delivery_ready():
        return 0
    placed = 0
    # AMI returns as soon as the call is queued; a call nobody answered never reports back, so close it out here.
    await db.pool().execute("UPDATE voicemail_drops SET status='failed', reason='no_answer' WHERE status='placed' AND placed_at<now()-interval '15 minutes'")
    rows = await db.pool().fetch(
        "SELECT * FROM voicemail_drops WHERE licence_access(tenant_id,'voice') AND status='queued' AND scheduled_for<=now() ORDER BY scheduled_for LIMIT $1", limit)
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
            rec = await db.pool().fetchrow("SELECT script, audio_url FROM voicemail_recordings WHERE id=$1", d["recording_id"])
            if not rec:
                raise RuntimeError("recording gone")
            await _stage(str(d["id"]), tenant["name"], dict(rec))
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


_OUTCOME = {"machine": ("delivered", "machine"), "prepfail": ("failed", "prepare_failed")}


@public_router.post("/vmdrop/{drop_id}/result")
async def vmdrop_result(drop_id: str, request: Request):
    """Callback from the PBX dialplan once AMD has decided. Signed; only MACHINE counts as delivered."""
    from . import forms
    form = {k: str(v) for k, v in (await forms.read_form(request)).items()}
    if not get_settings().ami_secret or not hmac.compare_digest(form.get("sig", ""), drop_sig(drop_id)):
        raise HTTPException(403, "Invalid signature")
    by = re.sub(r"[^a-z]", "", (form.get("answered_by") or "").lower())[:30]
    status, reason = _OUTCOME.get(by, ("skipped", "not_a_machine"))
    try:
        ok = await db.pool().fetchval("UPDATE voicemail_drops SET status=$2, reason=$3, answered_by=$4 WHERE id=$1::uuid AND status='placed' RETURNING 1",
                                      drop_id, status, "" if status == "delivered" else reason, by)
    except Exception:
        ok = None
    return {"ok": bool(ok)}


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
