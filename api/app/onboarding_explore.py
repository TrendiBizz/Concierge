"""Onboarding "more you can switch on": every feature beyond the core setup, with whether this business has actually used it.

Done is read from real data (a workflow exists, a contract was made, WhatsApp is connected), never from a click, the same rule the
launch checklist follows. Each item names the Studio tab that opens it; tests keep this list and the Studio menu in step, so a new
feature cannot ship without appearing here. Optional items never count against the launch checklist.
"""
from fastapi import APIRouter, Depends

from . import addons, casetimeline, db, owner_auth

router = APIRouter(prefix="/owner/onboarding", tags=["onboarding"])

# key, label, why it helps, Studio tab, SQL that is true (non-zero) once this business has used it, {args: tenant_id}
FEATURES = [
    ("agentruns", "AI runs", "Give Concierge one bounded job, see every step, stop it, and undo a to-do it made.",
     "agentruns", "SELECT count(*) FROM agent_runs WHERE tenant_id=$1"),
    ("routines", "Scheduled routines", "To-dos and AI runs that happen on a weekly, monthly or interval schedule in your timezone.",
     "routines", "SELECT count(*) FROM routines WHERE tenant_id=$1"),
    ("workflows", "Automatic follow-ups", "Texts, emails and to-dos that happen on their own when an enquiry, booking, missed call or accepted quote arrives.",
     "workflows", "SELECT count(*) FROM workflows WHERE tenant_id=$1"),
    ("reviews", "Review replies", "Collect reviews, get AI-drafted replies, and show the best on your website.",
     "reviews", "SELECT count(*) FROM gbp_reviews WHERE tenant_id=$1"),
    ("newsletters", "Newsletters", "Email the people who agreed to hear from you and see who clicked.",
     "newsletters", "SELECT count(*) FROM campaigns WHERE tenant_id=$1 AND blocks IS NOT NULL"),
    ("contracts", "Contracts to sign online", "Send an agreement by link and see when it is signed.",
     "contracts", "SELECT count(*) FROM contracts WHERE tenant_id=$1"),
    ("whatsapp", "WhatsApp messages", "Start WhatsApp conversations with approved templates, only with people who agreed.",
     "whatsapp", "SELECT count(*) FROM tenant_meta_channels WHERE tenant_id=$1 AND channel='whatsapp' AND enabled"),
    ("voicemaildrops", "Voicemail drops", "Leave a recorded message on voicemail for people who agreed to be contacted.",
     "voicemaildrops", "SELECT count(*) FROM voicemail_recordings WHERE tenant_id=$1"),
    ("a2p", "US text registration", "Required before you can text US numbers. We check your answers and prepare the form.",
     "a2p", "SELECT count(*) FROM a2p_registrations WHERE tenant_id=$1 AND status IN ('submitted','approved')"),
    ("giftcards", "Gift cards", "Make gift cards with a balance and take money off when they are used.",
     "giftcards", "SELECT count(*) FROM gift_cards WHERE tenant_id=$1"),
    ("invoices", "Repeating invoices", "Bill the same customer on a schedule and email each invoice automatically.",
     "invoices", "SELECT count(*) FROM invoice_schedules WHERE tenant_id=$1"),
    ("forms", "Website forms", "Paste one line on your site and every submission becomes an enquiry.",
     "forms", "SELECT count(*) FROM forms WHERE tenant_id=$1"),
    ("addons", "Add-ons", "See the extras on offer, what is ready and what is not, and ask for one.",
     "addons", "SELECT count(*) FROM tenant_addons WHERE tenant_id=$1"),
]


async def explore(tenant: dict) -> list[dict]:
    out = []
    us = casetimeline.tenant_country_code(tenant) == "1"
    states = {r["addon_key"]: r["status"] for r in await db.pool().fetch("SELECT addon_key,status FROM tenant_addons WHERE tenant_id=$1", tenant["id"])}
    for key, label, why, tab, sql in FEATURES:
        if key == "a2p" and not us:
            continue                                   # only US numbers need it
        used = int(await db.pool().fetchval(sql, tenant["id"]) or 0) > 0
        if key == "reviews":
            used = used or (tenant.get("review_reply_mode") or "manual") != "manual"
        out.append({"key": key, "label": label, "why": why, "tab": tab, "done": used})
    out.append({"key": "addon_status", "label": "Your add-ons", "why": "Switched on: " + (", ".join(
        addons.CATALOGUE[k]["name"] for k, s in states.items() if s == "enabled" and k in addons.CATALOGUE) or "none yet"),
        "tab": "addons", "done": any(s == "enabled" for s in states.values())})
    return out


@router.get("/explore")
async def owner_explore(user: dict = Depends(owner_auth.current_user)):
    tenant = dict(await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", user["tenant_id"]))
    items = await explore(tenant)
    return {"items": items, "done": sum(1 for i in items if i["done"]), "total": len(items)}
