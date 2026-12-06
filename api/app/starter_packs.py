"""Industry starter packs ("snapshots"): structure only, never contacts.

A pack presets pipeline stage names, follow-up workflows, saved replies, an enquiry form, price-list items and review
settings for a trade. Applying is additive and idempotent: anything the owner already has (same name / sku / key) is left
alone, nothing is deleted or overwritten except the stage names when the owner has not set their own, and nothing is
sent. Products are created INACTIVE at price 0 so a placeholder price can never reach a customer by accident.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException

from . import db, owner_auth
from .workflow_templates import build as build_workflows

router = APIRouter(prefix="/owner/starter-packs", tags=["starter-packs"])
STAGES = ("new", "contacted", "booked", "won", "lost")

_FORM_BASE = [
    {"key": "name", "label": "Your name", "type": "text", "required": True, "options": []},
    {"key": "phone", "label": "Phone", "type": "phone", "required": False, "options": []},
    {"key": "email", "label": "Email", "type": "email", "required": False, "options": []},
]
_CONSENT = {"key": "consent", "label": "Yes, you may contact me about this enquiry", "type": "consent", "required": True, "options": []}


def _pack(label, stages, workflow_trade, replies, form_extra, products, fields):
    return {"label": label, "stage_labels": dict(zip(STAGES, stages)), "workflow_trade": workflow_trade, "replies": replies,
            "form": {"name": f"{label} enquiry", "fields": _FORM_BASE + form_extra + [_CONSENT]},
            "products": products, "custom_fields": fields}


PACKS = {
    "plumber": _pack("Plumber", ("New call", "Quoted", "Job booked", "Job done", "Lost"), "plumber",
                     [("Quote follow-up", "Following up on your plumbing quote", "Hi {first_name}, just checking you received our quote. Happy to answer questions or book a time."),
                      ("Running late", "We are running a little late", "Hi {first_name}, our plumber is running a little late and will be with you shortly. Sorry for the wait."),
                      ("Job complete", "Your plumbing job is complete", "Hi {first_name}, thanks for choosing us. Everything is finished; please call if anything is not right.")],
                     [{"key": "problem", "label": "What is the problem?", "type": "select", "required": False, "options": ["Leak", "Blocked drain", "Hot water", "New install", "Other"]},
                      {"key": "details", "label": "Tell us more", "type": "textarea", "required": False, "options": []}],
                     [("CALLOUT", "Call-out fee", "each"), ("LABOUR", "Labour", "hour"), ("PARTS", "Parts and materials", "each")],
                     [("property_type", "Property type", "select", ["House", "Flat", "Commercial"]), ("access_notes", "Access notes", "text", [])]),
    "electrician": _pack("Electrician", ("New call", "Quoted", "Job booked", "Job done", "Lost"), "electrician",
                         [("Quote follow-up", "Following up on your electrical quote", "Hi {first_name}, checking you got our quote. Let us know if you would like to go ahead."),
                          ("Safety certificate", "Your electrical certificate", "Hi {first_name}, your certificate of compliance is attached. Keep it with your property records."),
                          ("Running late", "We are running a little late", "Hi {first_name}, our electrician is running late and will be with you shortly.")],
                         [{"key": "work", "label": "What do you need?", "type": "select", "required": False, "options": ["Power point or light", "Switchboard", "Heat pump", "Fault finding", "Other"]},
                          {"key": "details", "label": "Tell us more", "type": "textarea", "required": False, "options": []}],
                         [("CALLOUT", "Call-out fee", "each"), ("LABOUR", "Labour", "hour"), ("MATERIALS", "Materials", "each")],
                         [("property_type", "Property type", "select", ["House", "Flat", "Commercial"]), ("switchboard_age", "Switchboard age", "text", [])]),
    "builder": _pack("Builder", ("Enquiry", "Site visit", "Quote accepted", "Job done", "Lost"), "builder",
                     [("Site visit confirmation", "Your site visit", "Hi {first_name}, confirming our site visit. Please make sure we can get access."),
                      ("Quote follow-up", "Following up on your building quote", "Hi {first_name}, checking in on the quote we sent. Happy to talk through any part of it."),
                      ("Progress update", "Progress on your project", "Hi {first_name}, a quick update on your project. Call us any time with questions.")],
                     [{"key": "project", "label": "Type of project", "type": "select", "required": False, "options": ["New build", "Renovation", "Deck or fence", "Repairs", "Other"]},
                      {"key": "details", "label": "Tell us about the project", "type": "textarea", "required": False, "options": []}],
                     [("SITEVISIT", "Site visit and measure", "each"), ("LABOUR", "Labour", "hour"), ("MATERIALS", "Materials", "each")],
                     [("site_address", "Site address", "text", []), ("consent_needed", "Building consent needed", "checkbox", [])]),
    "cleaner": _pack("Cleaner", ("New enquiry", "Quoted", "Clean booked", "Clean done", "Lost"), "cleaner",
                     [("Quote follow-up", "Your cleaning quote", "Hi {first_name}, checking you received our cleaning quote. Reply to book a day."),
                      ("Booking confirmed", "Your clean is booked", "Hi {first_name}, your clean is booked. Please leave access details if you will be out."),
                      ("After the clean", "Thanks for choosing us", "Hi {first_name}, thanks for having us. Let us know if anything needs a second look.")],
                     [{"key": "service", "label": "Type of clean", "type": "select", "required": False, "options": ["Regular", "One-off", "End of tenancy", "Office", "Other"]},
                      {"key": "bedrooms", "label": "Bedrooms", "type": "text", "required": False, "options": []}],
                     [("REGULAR", "Regular clean", "hour"), ("DEEP", "Deep clean", "hour"), ("EXTRAS", "Extras (oven, windows)", "each")],
                     [("property_size", "Property size", "text", []), ("pets", "Pets at home", "checkbox", [])]),
    "dentist": _pack("Dentist", ("New patient enquiry", "Contacted", "Appointment booked", "Seen", "Lost"), "dentist",
                     [("Appointment confirmation", "Your dental appointment", "Hi {first_name}, your appointment is confirmed. Please arrive 5 minutes early."),
                      ("Recall reminder", "Time for your check-up", "Hi {first_name}, it is time for your regular check-up. Reply to book a time."),
                      ("After treatment", "After your visit", "Hi {first_name}, thanks for visiting. If you have any discomfort, please call us.")],
                     [{"key": "reason", "label": "Reason for visit", "type": "select", "required": False, "options": ["Check-up and clean", "Toothache", "Cosmetic", "Child", "Other"]},
                      {"key": "details", "label": "Anything we should know", "type": "textarea", "required": False, "options": []}],
                     [("CHECKUP", "Check-up and clean", "each"), ("XRAY", "X-ray", "each"), ("FILLING", "Filling", "each")],
                     [("date_of_birth", "Date of birth", "date", []), ("allergies", "Allergies", "text", [])]),
}


def summary(pid: str) -> dict:
    p = PACKS[pid]
    wf = build_workflows(p["workflow_trade"])
    return {"id": pid, "label": p["label"], "stages": list(p["stage_labels"].values()), "workflows": [w["name"] for w in wf],
            "saved_replies": [r[0] for r in p["replies"]], "form": p["form"]["name"],
            "products": [x[1] for x in p["products"]], "custom_fields": [c[1] for c in p["custom_fields"]],
            "reviews": "Draft a reply to every new review for you to approve"}


@router.get("")
async def list_packs(user: dict = Depends(owner_auth.current_user)):
    cur = await db.pool().fetchval("SELECT starter_pack FROM tenants WHERE id=$1", user["tenant_id"])
    return {"packs": [summary(p) for p in PACKS], "applied": cur or ""}


@router.post("/{pack_id}/apply")
async def apply(pack_id: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    if pack_id not in PACKS:
        raise HTTPException(404, "Unknown starter pack")
    p, t = PACKS[pack_id], user["tenant_id"]
    added = {"stages": 0, "workflows": 0, "saved_replies": 0, "forms": 0, "products": 0, "custom_fields": 0, "reviews": 0}
    skipped = {k: 0 for k in added}
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow("SELECT stage_labels, review_reply_mode FROM tenants WHERE id=$1 FOR UPDATE", t)
            labels = row["stage_labels"]
            labels = json.loads(labels) if isinstance(labels, str) else dict(labels or {})
            if labels:
                skipped["stages"] = 1               # the owner already named their stages: never overwrite
            else:
                labels = p["stage_labels"]
                added["stages"] = 1
            if row["review_reply_mode"] == "manual":
                await conn.execute("UPDATE tenants SET review_reply_mode='draft' WHERE id=$1", t)
                added["reviews"] = 1
            else:
                skipped["reviews"] = 1
            await conn.execute("UPDATE tenants SET stage_labels=$2::jsonb, starter_pack=$3 WHERE id=$1", t, json.dumps(labels), pack_id)
            have = {r["name"] for r in await conn.fetch("SELECT name FROM workflows WHERE tenant_id=$1", t)}
            for wf in build_workflows(p["workflow_trade"]):
                if wf["name"] in have:
                    skipped["workflows"] += 1
                    continue
                await conn.execute("INSERT INTO workflows(tenant_id,name,trigger,conditions,actions) VALUES($1,$2,$3,'{}'::jsonb,$4::jsonb)",
                                   t, wf["name"], wf["trigger"], json.dumps(wf["actions"]))
                added["workflows"] += 1
            for name, subject, body in p["replies"]:
                r = await conn.execute("INSERT INTO email_templates(tenant_id,name,subject,body) VALUES($1,$2,$3,$4) ON CONFLICT (tenant_id,name) DO NOTHING", t, name, subject, body)
                added["saved_replies"] += int(r.endswith("1")); skipped["saved_replies"] += int(not r.endswith("1"))
            if await conn.fetchval("SELECT 1 FROM forms WHERE tenant_id=$1 AND name=$2", t, p["form"]["name"]):
                skipped["forms"] = 1
            else:
                await conn.execute("INSERT INTO forms(tenant_id,name,fields) VALUES($1,$2,$3::jsonb)", t, p["form"]["name"], json.dumps(p["form"]["fields"]))
                added["forms"] = 1
            for sku, name, unit in p["products"]:
                r = await conn.execute(
                    "INSERT INTO products(tenant_id,sku,name,description,unit,sale_price_cents,active) "
                    "VALUES($1,$2,$3,'Set your price, then switch this on.',$4,0,false) ON CONFLICT (tenant_id,sku) DO NOTHING", t, sku, name, unit)
                added["products"] += int(r.endswith("1")); skipped["products"] += int(not r.endswith("1"))
            for key, label, typ, opts in p["custom_fields"]:
                r = await conn.execute("INSERT INTO custom_field_defs(tenant_id,key,label,type,options) VALUES($1,$2,$3,$4,$5::jsonb) ON CONFLICT (tenant_id,key) DO NOTHING",
                                       t, key, label, typ, json.dumps(opts))
                added["custom_fields"] += int(r.endswith("1")); skipped["custom_fields"] += int(not r.endswith("1"))
    return {"pack": pack_id, "added": added, "already_had": skipped,
            "note": "Structure only. No contacts were added and nothing was sent. Products are switched off until you set a price."}
