"""Voicemail taken by the PBX when the AI voice link is down (N3).

The dialplan (scripts/asterisk/render_routes.py --voicemail-dir) records the caller into a spool
directory as `<tenant-slug>__<call-uuid>__<caller-digits>.wav`. This worker turns each file into the
same things a normal call produces: a phone_calls row, a CRM enquiry for the caller's number, the
stored recording, and the owner alert (which goes out through the owner's paired phone like every
other alert). Off unless VOICEMAIL_SPOOL_DIR is set. Idempotent: the call_sid is unique and a file is
only removed once it is stored; a file that cannot be stored yet stays for the next sweep.

The same directory holds the PBX's own note of every call: an empty `<slug>__<uuid>__<digits>.<state>`
file written as the call arrives. Any note with no saved call behind it becomes a missed call here, which
is how a call survives the bridge, the API or the database being down when it came in.
"""

import asyncio
import logging
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

from . import caller_id, casetimeline, convo, db, enquiries, enquiry_alerts, missed_calls, tenants, voice_records, voicemail_text
from .config import get_settings

log = logging.getLogger("concierge.voicemail")

NAME = re.compile(r"^(?P<slug>[a-z0-9][a-z0-9-]{0,79})__(?P<call>[0-9a-f-]{8,64})__(?P<num>\d{0,15})\.wav$")
CALL_NOTE = re.compile(NAME.pattern.replace(r"\.wav", r"\.(?P<state>ai|ring|missed|owner|blocked)"))
# How old a note must be before it can be judged. `ai`: the bridge saves a call within seconds, and a
# voicemail takes under five minutes. `ring`: the owner may still be talking; only a PBX crash leaves one.
NOTE_WAIT = {"ai": 300, "ring": 4 * 3600}
NOTE_STATUS = {"owner": "answered", "blocked": "blocked"}
SETTLE_SECONDS = 15        # Asterisk may still be writing a file this young
MIN_BYTES = 8000 + 44      # about one second of 8 kHz PCM: shorter is silence or a hang-up click
MAX_BYTES = 8 * 1024 * 1024


def parse_name(name: str) -> dict | None:
    m = NAME.match(name)
    return m.groupdict() if m else None


async def _process(path: Path, tenant: dict, parts: dict) -> str:
    call_id = "vm:" + parts["call"]
    raw_num = parts["num"] or ""
    cc = casetimeline.tenant_country_code(tenant)
    caller = caller_id.clean(raw_num, cc)
    body = path.read_bytes()
    async with db.pool().acquire() as c:
        existing = await c.fetchrow(
            "SELECT ended_at FROM phone_calls WHERE tenant_id=$1 AND call_sid=$2",
            tenant["id"], call_id)
        if existing and existing["ended_at"] is not None:
            return "duplicate"
        if not existing:
            await c.execute(
                "INSERT INTO phone_calls(tenant_id,call_sid,from_number,to_number,status) VALUES($1,$2,$3,$4,'voicemail') "
                "ON CONFLICT DO NOTHING", tenant["id"], call_id, caller, "")
    conversation = await convo.get_or_create(tenant, call_id, "phone", None, None)
    capability = await voice_records.start(tenant, call_id, channel="phone")
    session = await voice_records.authenticate(capability["id"], capability["token"])
    # The caller was told by the pre-recorded greeting that a message would be recorded.
    session["recording_consent"] = True
    await db.pool().execute("UPDATE voice_sessions SET recording_consent=true WHERE id=$1", session["id"])
    transcript = await voicemail_text.transcribe(body)
    # The CRM enquiry and the timeline carry the caller's actual words when we can read them.
    note = ("Voicemail: " + transcript) if transcript else "Voicemail left while the AI receptionist was unavailable"
    prefer = tenant.get("voicemail_delivery") if tenant.get("voicemail_delivery") in ("sms", "email") else None
    lead = await enquiries.capture(tenant, "phone", call_id, note, conversation_id=conversation, phone=caller,
                                   alert_prefer=prefer)
    tail = "Voicemail received: our AI receptionist could not take this call, so the caller left a message."
    tail += ("\n\nWhat they said: " + transcript) if transcript else "\n\n(We could not turn the recording into words; listen to it below.)"
    try:
        await voice_records.store_audio(session, body, "audio/wav", is_voicemail=True)
        token = secrets.token_urlsafe(32)
        await db.pool().execute(
            "INSERT INTO voice_recording_shares(token_hash,session_id,tenant_id) VALUES($1,$2,$3)",
            voice_records.digest(token), session["id"], tenant["id"])
        tail += "\n\nRecording (private link expires in 24 hours): " + \
            get_settings().public_base_url.rstrip("/") + "/api/v1/voice/recordings/shared/" + token
        stored = True
    except HTTPException as error:
        stored = False
        tail += f"\n\nThe recording could not be stored ({error.detail}). The file is kept on the server for you to collect."
    owner = await db.pool().fetchval("SELECT owner_number FROM managed_phone_setups WHERE tenant_id=$1", tenant["id"])
    owner = owner or tenant.get("notify_phone")
    lead_id = lead.get("id") if isinstance(lead, dict) else None
    await enquiry_alerts.notify(tenant, "phone", tail + "\n\nCaller: " + (caller or "number withheld"),
                                lead_id=lead_id, conversation_id=conversation, finalize=True, owner_phone=owner,
                                prefer=prefer)
    await db.pool().execute("UPDATE phone_calls SET ended_at=now() WHERE tenant_id=$1 AND call_sid=$2", tenant["id"], call_id)
    return "stored" if stored else "kept"


async def _save_note(path: Path, parts: dict) -> bool:
    """Settle one call note. Returns True when it saved a call nothing else had saved."""
    started = path.stat().st_mtime
    if time.time() - started < NOTE_WAIT.get(parts["state"], SETTLE_SECONDS):
        return False
    if path.with_suffix(".wav").exists():         # a voicemail for this call is still to be stored
        return False
    tenant = await tenants.get_by_slug(parts["slug"])
    if not tenant:
        return False
    call = parts["call"]
    saved = False
    if not await db.pool().fetchval("SELECT 1 FROM phone_calls WHERE call_sid = ANY($1::text[])",
                                    ["ast:" + call, "vm:" + call]):
        status = NOTE_STATUS.get(parts["state"], "missed")
        saved = await missed_calls.save_unanswered(
            tenant, "ast:" + call, status=status, started_at=datetime.fromtimestamp(started, timezone.utc),
            from_number=caller_id.clean(parts["num"], casetimeline.tenant_country_code(tenant)),
            reason={"ai": "the phone assistant could not be reached",
                    "missed": "the caller hung up while your phone was ringing"}.get(parts["state"], ""))
    path.unlink()
    return saved


async def sweep(directory: str | None = None) -> dict:
    raw_dir = (directory if directory is not None else get_settings().voicemail_spool_dir) or ""
    result = {"stored": 0, "kept": 0, "duplicate": 0, "skipped": 0, "errors": 0}
    if not raw_dir.strip():
        return result
    root = Path(raw_dir)
    if not root.is_dir():
        return result
    kept = root / "kept"
    for path in sorted(root.glob("*.wav")):
        parts = parse_name(path.name)
        stat = path.stat()
        if not parts or time.time() - stat.st_mtime < SETTLE_SECONDS or stat.st_size > MAX_BYTES:
            result["skipped"] += 1
            continue
        if stat.st_size < MIN_BYTES:
            path.unlink()        # no message: a hang-up click is not a voicemail
            result["skipped"] += 1
            continue
        try:
            tenant = await tenants.get_by_slug(parts["slug"])
            if not tenant or ("licence_mode" in tenant and not await db.pool().fetchval(
                    "SELECT licence_access($1,'voice')", tenant["id"])):
                result["skipped"] += 1
                continue
            outcome = await _process(path, tenant, parts)
            if outcome == "kept":
                kept.mkdir(exist_ok=True)
                path.rename(kept / path.name)
            else:
                path.unlink()
            result[outcome] += 1
        except Exception:
            result["errors"] += 1
            log.exception("Voicemail %s will be retried", path.name)
    for path in sorted(root.iterdir()):
        note = CALL_NOTE.match(path.name)
        if not note:
            continue
        try:
            result["stored"] += await _save_note(path, note.groupdict())
        except Exception:
            result["errors"] += 1
            log.exception("Call note %s will be retried", path.name)
    return result


async def run_forever(stop: asyncio.Event, interval: float = 30.0) -> None:
    if not get_settings().voicemail_spool_dir:
        return
    while not stop.is_set():
        try:
            await sweep()
        except Exception:
            log.warning("Voicemail sweep will retry", exc_info=True)
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except asyncio.TimeoutError:
            pass
