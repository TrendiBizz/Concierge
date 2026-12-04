"""A2P 10DLC registration helper: collects, checks and packages everything US carriers want before a business may text US numbers.

Nothing is submitted from here and nothing is spent. We hold the answers, run the checks that carriers reject on most often,
produce a paste-ready packet, and track status that the owner (or Jo) reports back (draft -> ready -> submitted -> approved/rejected).
Only needed when texting US numbers; NZ/AU/UK numbers have no such registration. Registration fees, if any, are paid by the owner
to the carrier/provider directly; a tool, not legal advice.
"""
import json
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import casetimeline, db, owner_auth

router = APIRouter(prefix="/owner/a2p", tags=["a2p"])
BUSINESS_TYPES = ("sole_proprietor", "llc", "corporation", "partnership", "nonprofit")
USE_CASES = ("customer_care", "account_notification", "low_volume_mixed", "marketing")
PROHIBITED = ("cannabis", "cbd", "vape", "firearm", "gambling", "casino", "payday", "loan offer", "sweepstake", "adult", "escort", "crypto giveaway")
SHORTENERS = ("bit.ly", "tinyurl", "t.co/", "goo.gl", "ow.ly", "is.gd", "rb.gy")
LOCKED = ("submitted", "approved")


class A2PIn(BaseModel):
    legal_name: str = Field(default="", max_length=120)
    business_type: str = Field(default="", max_length=30)
    tax_id: str = Field(default="", max_length=20)
    website: str = Field(default="", max_length=200)
    address: str = Field(default="", max_length=250)
    contact_name: str = Field(default="", max_length=100)
    contact_email: str = Field(default="", max_length=200)
    contact_phone: str = Field(default="", max_length=30)
    use_case: str = Field(default="", max_length=30)
    campaign_description: str = Field(default="", max_length=1000)
    sample_messages: list[str] = Field(default_factory=list, max_length=5)
    opt_in_description: str = Field(default="", max_length=1000)
    opt_in_url: str = Field(default="", max_length=250)
    privacy_url: str = Field(default="", max_length=250)
    terms_url: str = Field(default="", max_length=250)


FIELDS = tuple(A2PIn.model_fields)


def _https(u: str) -> bool:
    return bool(re.fullmatch(r"https://[^\s/]+\.[^\s/]+(/\S*)?", u.strip()))


def checks(d: dict, business: str = "") -> list[dict]:
    """The reasons carriers reject most often. A registration is 'ready' only when every one passes."""
    msgs = [m for m in d.get("sample_messages") or [] if m.strip()]
    text = " ".join([d.get("campaign_description", ""), d.get("opt_in_description", "")] + msgs).lower()
    name_bits = {w for w in re.findall(r"[a-z0-9]+", (d.get("legal_name") or business).lower()) if len(w) > 2}
    sole = d.get("business_type") == "sole_proprietor"
    out = [
        ("legal_name", bool(d.get("legal_name", "").strip()), "Enter the legal business name exactly as registered"),
        ("business_type", d.get("business_type") in BUSINESS_TYPES, "Choose the business type"),
        ("tax_id", sole or bool(re.fullmatch(r"\d{2}-?\d{7}", d.get("tax_id", "").strip())), "A US EIN looks like 12-3456789 (not needed for a sole proprietor)"),
        ("website", _https(d.get("website", "")), "Website must be a working https:// address"),
        ("address", len(d.get("address", "").strip()) >= 10, "Enter the full business address"),
        ("contact", bool(d.get("contact_name", "").strip()) and bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", d.get("contact_email", "").strip()))
                    and len(re.sub(r"\D", "", d.get("contact_phone", ""))) >= 7, "Contact name, email and phone are all needed"),
        ("use_case", d.get("use_case") in USE_CASES, "Choose what the texts are for"),
        ("campaign_description", len(d.get("campaign_description", "").strip()) >= 40, "Describe who you text and why, in at least 40 characters"),
        ("sample_count", len(msgs) >= 2 and all(len(m.strip()) >= 15 for m in msgs), "Give at least 2 real sample messages (15+ characters each)"),
        ("sample_business_name", any(name_bits & set(re.findall(r"[a-z0-9]+", m.lower())) for m in msgs) if name_bits else False,
         "At least one sample message must name your business"),
        ("sample_opt_out", any(re.search(r"\bstop\b", m, re.I) for m in msgs), "At least one sample message must say how to opt out (reply STOP)"),
        ("opt_in_description", len(d.get("opt_in_description", "").strip()) >= 40, "Explain exactly how people agree to get texts, in at least 40 characters"),
        ("opt_in_url", _https(d.get("opt_in_url", "")), "Link to the page or form where people agree (https://)"),
        ("privacy_terms", _https(d.get("privacy_url", "")) and _https(d.get("terms_url", "")), "Privacy policy and terms must be https:// links"),
        ("no_prohibited", not any(w in text for w in PROHIBITED), "Remove content carriers prohibit (cannabis, gambling, firearms, loans, adult)"),
        ("no_shorteners", not any(s in text for s in SHORTENERS), "Do not use link shorteners (bit.ly etc.) in sample messages"),
    ]
    return [{"key": k, "ok": bool(ok), "message": m} for k, ok, m in out]


def suggest(tenant: dict, use_case: str = "customer_care") -> dict:
    """Plain-language starting wording from the business name; the owner must check it matches how they really text."""
    n = tenant.get("name") or "our business"
    return {
        "use_case": use_case,
        "campaign_description": f"{n} texts existing customers and people who enquired: replies to their questions, appointment confirmations and reminders, and quote follow-ups. No bulk promotions.",
        "sample_messages": [
            f"Hi Sam, thanks for contacting {n}. We can book you in Tuesday at 10am. Reply YES to confirm. Reply STOP to opt out.",
            f"{n} reminder: your appointment is tomorrow at 10am. Reply STOP to opt out.",
        ],
        "opt_in_description": f"People give their phone number on the {n} website contact form or booking page and tick a box agreeing to be contacted by text about their enquiry or booking. Message and data rates may apply; they can reply STOP at any time.",
    }


async def _load(tenant_id) -> dict:
    r = await db.pool().fetchrow("SELECT * FROM a2p_registrations WHERE tenant_id=$1", tenant_id)
    return dict(r) if r else {}


def _data(r: dict) -> dict:
    d = {k: r.get(k, "") for k in FIELDS if k != "sample_messages"}
    sm = r.get("sample_messages") or []
    d["sample_messages"] = json.loads(sm) if isinstance(sm, str) else list(sm)
    return d


async def _view(user) -> dict:
    tenant = dict(await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", user["tenant_id"]))
    r = await _load(user["tenant_id"])
    d = _data(r)
    if not r:
        d.update(legal_name=tenant.get("name") or "", website=tenant.get("site_url") or "", address=tenant.get("business_address") or "",
                 contact_email=user.get("email") or "", contact_phone=tenant.get("business_phone") or "")
    cs = checks(d, tenant.get("name") or "")
    ready = all(c["ok"] for c in cs)
    status = r.get("status") or "draft"
    if status in ("draft", "ready"):
        status = "ready" if ready else "draft"
    cc = casetimeline.tenant_country_code(tenant)
    return {"status": status, "data": d, "checks": cs, "ready": ready, "provider_ref": r.get("provider_ref", ""),
            "rejection_reason": r.get("rejection_reason", ""), "needed": cc == "1",
            "note": "Required only for texting US numbers." + ("" if cc == "1" else " Your business country does not need it yet."),
            "suggestion": suggest(tenant)}


@router.get("")
async def get_registration(user: dict = Depends(owner_auth.current_user)):
    return await _view(user)


@router.put("")
async def save_registration(body: A2PIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    cur = (await _load(user["tenant_id"])).get("status") or "draft"
    if cur in LOCKED:
        raise HTTPException(409, f"This registration is {cur}. Mark it rejected first if you need to change it.")
    d = body.model_dump()
    d["sample_messages"] = [m.strip() for m in d["sample_messages"] if m.strip()][:5]
    await db.pool().execute(
        """INSERT INTO a2p_registrations(tenant_id,legal_name,business_type,tax_id,website,address,contact_name,contact_email,contact_phone,use_case,
               campaign_description,sample_messages,opt_in_description,opt_in_url,privacy_url,terms_url,status,updated_at)
           VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12::jsonb,$13,$14,$15,$16,'draft',now())
           ON CONFLICT (tenant_id) DO UPDATE SET legal_name=$2,business_type=$3,tax_id=$4,website=$5,address=$6,contact_name=$7,contact_email=$8,
               contact_phone=$9,use_case=$10,campaign_description=$11,sample_messages=$12::jsonb,opt_in_description=$13,opt_in_url=$14,
               privacy_url=$15,terms_url=$16,status='draft',updated_at=now()""",
        user["tenant_id"], d["legal_name"].strip(), d["business_type"], d["tax_id"].strip(), d["website"].strip(), d["address"].strip(), d["contact_name"].strip(),
        d["contact_email"].strip(), d["contact_phone"].strip(), d["use_case"], d["campaign_description"].strip(), json.dumps(d["sample_messages"]),
        d["opt_in_description"].strip(), d["opt_in_url"].strip(), d["privacy_url"].strip(), d["terms_url"].strip())
    return await _view(user)


@router.get("/packet")
async def packet(user: dict = Depends(owner_auth.current_user)):
    v = await _view(user)
    if not v["ready"]:
        raise HTTPException(409, "Fix the checklist items first: " + "; ".join(c["message"] for c in v["checks"] if not c["ok"]))
    d = v["data"]
    lines = ["A2P 10DLC REGISTRATION PACKET (copy into your SMS provider's brand + campaign forms)", "",
             "BRAND", f"Legal name: {d['legal_name']}", f"Business type: {d['business_type']}", f"Tax ID (EIN): {d['tax_id'] or 'n/a (sole proprietor)'}",
             f"Website: {d['website']}", f"Address: {d['address']}", f"Contact: {d['contact_name']} / {d['contact_email']} / {d['contact_phone']}", "",
             "CAMPAIGN", f"Use case: {d['use_case']}", f"Description: {d['campaign_description']}", "Sample messages:"]
    lines += [f"  {i}. {m}" for i, m in enumerate(d["sample_messages"], 1)]
    lines += ["", f"How people opt in: {d['opt_in_description']}", f"Opt-in page: {d['opt_in_url']}", f"Privacy policy: {d['privacy_url']}", f"Terms: {d['terms_url']}",
              "Opt-out keywords: STOP, END, CANCEL, UNSUBSCRIBE, QUIT", "Help keyword: HELP", ""]
    return {"packet": "\n".join(lines)}


class SubmittedIn(BaseModel):
    provider_ref: str = Field(default="", max_length=120)


@router.post("/submitted")
async def mark_submitted(body: SubmittedIn, user: dict = Depends(owner_auth.current_user)):
    """The owner (or Jo) reports they submitted the packet to the provider. We do not submit anything."""
    owner_auth.require_role(user, "owner")
    v = await _view(user)
    if v["status"] != "ready":
        raise HTTPException(409, "Only a ready registration can be marked submitted")
    await db.pool().execute("UPDATE a2p_registrations SET status='submitted', provider_ref=$2, updated_at=now() WHERE tenant_id=$1", user["tenant_id"], body.provider_ref.strip())
    return await _view(user)


class ResultIn(BaseModel):
    approved: bool
    reason: str = Field(default="", max_length=500)


@router.post("/result")
async def mark_result(body: ResultIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    cur = (await _load(user["tenant_id"])).get("status")
    if cur != "submitted":
        raise HTTPException(409, "Only a submitted registration can be approved or rejected")
    if not body.approved and not body.reason.strip():
        raise HTTPException(400, "Say why it was rejected so the next try can fix it")
    # A rejection returns to draft (editable) and keeps the carrier's reason on screen.
    await db.pool().execute("UPDATE a2p_registrations SET status=$2, rejection_reason=$3, updated_at=now() WHERE tenant_id=$1",
                            user["tenant_id"], "approved" if body.approved else "draft", "" if body.approved else body.reason.strip())
    return await _view(user)
