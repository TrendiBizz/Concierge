"""What did the customer ask for? Callback, text back, email back, or a complaint: recorded on the lead and turned into owner work.

Works on every channel (chat, SMS, email, call notes, forms) from the words alone, and also takes what the chat model
decided (capture_lead arguments). Nothing is sent to the customer here: the owner gets a task, and for a complaint an
alert, so a person acts. Deduped: one open task of each kind per lead, so a repeated message never piles up work.
"""
import logging
import re
from datetime import datetime, timedelta, timezone

from . import db, owner_notifications, tasks

log = logging.getLogger("concierge.intent")
CATEGORIES = ("question", "quote", "booking", "complaint", "callback", "other")
PREFS = ("call", "sms", "email")

_CALLBACK = re.compile(r"\b(call|ring|phone)\s+(me|us)\b|\bcall[\s-]*back\b|\bgive\s+(me|us)\s+a\s+(call|ring|buzz)\b|\bcan\s+someone\s+(call|ring|phone)\b", re.I)
_SMS = re.compile(r"\b(text|sms)\s+(me|us|back)\b|\bby\s+(text|sms)\b|\bsend\s+(me\s+)?a\s+text\b", re.I)
_EMAIL = re.compile(r"\be-?mail\s+(me|us|back)\b|\bby\s+e-?mail\b|\bsend\s+(it|me|us|a\s+quote|the\s+quote).{0,25}\be-?mail\b", re.I)
_COMPLAINT = re.compile(
    r"\bcomplain\w*|\bunhappy\b|\bnot\s+(happy|satisfied|impressed)\b|\bdisappoint\w*|\bfurious\b|\bangry\b|\bappalling\b|\bunacceptable\b|"
    r"\b(terrible|awful|poor|shoddy|dreadful)\s+(service|work|job|workmanship)\b|\brip[\s-]?off\b|\bnever\s+(turned|showed)\s+up\b|\bno[\s-]?show\b|"
    r"\bwant\s+my\s+money\s+back\b|\bleft\s+(a\s+)?mess\b", re.I)
_WHEN = re.compile(
    r"\b(tomorrow|today|tonight|this\s+(?:morning|afternoon|evening)|(?:mon|tues?|wednes|thurs?|fri|satur|sun)day|next\s+week|"
    r"(?:after|before|around|at|by)\s+\d{1,2}(?::\d\d)?\s*(?:am|pm)?|\d{1,2}(?::\d\d)?\s*(?:am|pm)|in\s+the\s+(?:morning|afternoon|evening)|after\s+work|lunch\s?time)", re.I)


def detect(text: str) -> dict:
    t = text or ""
    when = " ".join(dict.fromkeys(m.group(0).lower() for m in _WHEN.finditer(t)))[:80]
    pref = "sms" if _SMS.search(t) else "email" if _EMAIL.search(t) else "call" if _CALLBACK.search(t) else ""
    return {"category": "complaint" if _COMPLAINT.search(t) else "",
            "contact_preference": pref,
            "callback_requested": bool(_CALLBACK.search(t)),
            "callback_when": when if (_CALLBACK.search(t) or pref) else ""}


async def _open_task(lead_id, title_prefix: str) -> bool:
    return bool(await db.pool().fetchval(
        "SELECT 1 FROM tasks WHERE lead_id=$1 AND source='intent' AND status='open' AND title LIKE $2 LIMIT 1", lead_id, title_prefix + "%"))


async def apply(tenant: dict, lead: dict, *, text: str = "", category: str = "", contact_preference: str = "",
                callback_requested: bool = False, callback_when: str = "") -> dict:
    """Record the customer's request on the lead and create the owner work it implies. Never raises."""
    try:
        seen = detect(text)
        category = category if category in CATEGORIES else ""
        category = "complaint" if "complaint" in (category, seen["category"]) else (category or seen["category"])
        pref = contact_preference if contact_preference in PREFS else seen["contact_preference"]
        callback = bool(callback_requested or seen["callback_requested"])
        when = (callback_when or seen["callback_when"] or "")[:80]
        if callback and not category:
            category = "callback"
        if not (category or pref or callback):
            return {}
        row = await db.pool().fetchrow(
            "UPDATE leads SET category=CASE WHEN $2='complaint' OR category='' THEN COALESCE(NULLIF($2,''),category) ELSE category END, "
            "contact_preference=CASE WHEN $3<>'' THEN $3 ELSE contact_preference END, "
            "callback_requested=callback_requested OR $4, callback_when=CASE WHEN $5<>'' THEN $5 ELSE callback_when END, updated_at=now() "
            "WHERE id=$1 RETURNING id,name,phone,email,message,case_id,category,contact_preference,callback_requested,callback_when",
            lead["id"], category, pref, callback, when)
        if row is None:
            return {}
        who = row["name"] or row["phone"] or row["email"] or "new enquiry"
        how = {"sms": row["phone"], "email": row["email"], "call": row["phone"]}.get(row["contact_preference"] or "call") or row["phone"] or row["email"] or "no contact details yet"
        notes = f"{(row['message'] or '')[:400]}\nContact: {how}" + (f"\nWhen: {row['callback_when']}" if row["callback_when"] else "")
        now = datetime.now(timezone.utc)
        made = []
        async def task(prefix, title, due):
            if not await _open_task(row["id"], prefix):
                await tasks.create(tenant["id"], title, notes=notes, due_at=due, source="intent", kind="manual",
                                   lead_id=row["id"], case_id=row["case_id"])
                made.append(prefix)
        if row["category"] == "complaint":
            await task("Complaint", f"Complaint from {who}", now + timedelta(minutes=30))
            await owner_notifications.queue(tenant, f"Complaint from {who}", f"{(row['message'] or '')[:500]}\nContact: {how}", f"complaint:{row['id']}")
        if row["callback_requested"]:
            await task("Call back", f"Call back {who}" + (f" ({row['callback_when']})" if row["callback_when"] else ""), now + timedelta(hours=1))
        elif row["contact_preference"] == "sms":
            await task("Text", f"Text {who}", now + timedelta(hours=1))
        elif row["contact_preference"] == "email":
            await task("Email", f"Email {who}", now + timedelta(hours=2))
        return {"category": row["category"], "contact_preference": row["contact_preference"], "tasks": made}
    except Exception:
        log.exception("intent handling failed for lead %s", lead.get("id"))
        return {}
