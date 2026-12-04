"""Add-ons catalogue: every extra GoHighLevel charges for, mapped to what we have, with a per-business switch.

This is a catalogue and an entitlement switch, NOT a shop. Nothing here charges a card, buys a domain, rents an IP or signs a
contract. Each add-on says how it is provisioned:
  * 'included'      - already part of the product; the owner just opens it.
  * 'operator'      - needs us to switch it on or do some work; no third-party cost.
  * 'purchase'      - costs real money or needs a third party (a domain, a dedicated IP, an app store account, a compliance audit).
                      Enabling one needs an operator to record WHO approved the spend; even then, this module buys nothing.
`build` says honestly how much of it exists today. Prices are not set here (Jo decides). `ADDONS_ENFORCED` (default off) decides
whether built paid features (WhatsApp) require the switch; off means nothing existing changes for any business.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import db, owner_auth
from .config import get_settings
from .security import require_admin

router = APIRouter(prefix="/owner/addons", tags=["addons"])
admin_router = APIRouter(prefix="/admin", tags=["addons"], dependencies=[Depends(require_admin)])

# key -> (name, what it is, provisioning, build status, where in Studio / what is missing)
CATALOGUE: dict[str, dict] = {
    "ai_employee": {"name": "AI Employee", "provisioning": "included", "build": "built", "tab": "setup",
                    "what": "AI that answers chat, phone calls and email, books appointments and captures every enquiry.", "missing": ""},
    "whatsapp": {"name": "WhatsApp", "provisioning": "operator", "build": "built", "tab": "whatsapp",
                 "what": "WhatsApp inbox, replies, and approved-template messages to people who opted in.", "missing": "Meta may bill the owner's WhatsApp account for conversations."},
    "branded_portal": {"name": "Branded client portal", "provisioning": "operator", "build": "partial", "tab": "setup",
                       "what": "Studio shows the business's own name, logo and colours.", "missing": "No custom domain for the portal and no full white-label (our name still appears)."},
    "online_listings": {"name": "Online listings", "provisioning": "operator", "build": "partial", "tab": "reviews",
                        "what": "Review tracking and AI-drafted replies, Google Business Profile reviews.", "missing": "No listing sync to directories (Google, Facebook, Apple, Bing)."},
    "seo": {"name": "SEO", "provisioning": "operator", "build": "partial", "tab": "reports",
            "what": "Site checks and SEO reporting for the owner's website.", "missing": "No rank tracking or content tools inside Studio."},
    "premium_support": {"name": "Premium support", "provisioning": "operator", "build": "built", "tab": "",
                        "what": "Priority help from a person.", "missing": "Staffing decision: who answers and how fast is Jo's call."},
    "dedicated_email_ip": {"name": "Dedicated email IP", "provisioning": "purchase", "build": "not_built", "tab": "",
                           "what": "A sending IP used only by this business, for better email delivery at high volume.", "missing": "Needs a paid dedicated IP from the email provider and a warm-up plan."},
    "hipaa": {"name": "HIPAA compliance", "provisioning": "purchase", "build": "not_built", "tab": "",
              "what": "Health-data handling with a signed Business Associate Agreement.", "missing": "Needs legal agreements, audited hosting and provider BAAs. Do not promise this to anyone yet."},
    "premium_prospecting": {"name": "Premium prospecting", "provisioning": "purchase", "build": "not_built", "tab": "",
                            "what": "Find and enrich new business leads from a data source.", "missing": "Needs a paid data provider and a lawful-basis review before any cold contact."},
    "white_label_app": {"name": "White-label mobile app", "provisioning": "purchase", "build": "not_built", "tab": "",
                        "what": "The owner's own branded phone app.", "missing": "Needs app-store developer accounts, review and per-business builds."},
    "hosting": {"name": "Website hosting", "provisioning": "purchase", "build": "not_built", "tab": "",
                "what": "Host the owner's website for them.", "missing": "Needs hosting capacity and a support/uptime promise."},
    "domain_purchasing": {"name": "Domain purchasing", "provisioning": "purchase", "build": "not_built", "tab": "",
                          "what": "Buy and manage a domain name inside Studio.", "missing": "Needs a registrar account and payment. Connecting an EXISTING domain for email already works."},
}


def is_enforced() -> bool:
    return bool(getattr(get_settings(), "addons_enforced", False))


async def is_enabled(tenant_id, key: str) -> bool:
    return bool(await db.pool().fetchval("SELECT 1 FROM tenant_addons WHERE tenant_id=$1 AND addon_key=$2 AND status='enabled'", tenant_id, key))


async def require(tenant_id, key: str) -> None:
    """Gate a built paid feature. A no-op while ADDONS_ENFORCED is off, so enabling this code changes nothing by itself."""
    if is_enforced() and CATALOGUE[key]["provisioning"] != "included" and not await is_enabled(tenant_id, key):
        raise HTTPException(402, f"{CATALOGUE[key]['name']} is an add-on. Request it from Add-ons and we will switch it on.")


async def _states(tenant_id) -> dict:
    rows = await db.pool().fetch("SELECT addon_key,status,requested_at,enabled_at,approved_by FROM tenant_addons WHERE tenant_id=$1", tenant_id)
    return {r["addon_key"]: r for r in rows}


def _item(key: str, st) -> dict:
    c = CATALOGUE[key]
    status = st["status"] if st else ("included" if c["provisioning"] == "included" else "off")
    return {"key": key, "name": c["name"], "what": c["what"], "provisioning": c["provisioning"], "build": c["build"], "missing": c["missing"],
            "tab": c["tab"], "status": status, "can_request": status == "off" and c["build"] != "not_built",
            "requested_at": st["requested_at"].isoformat() if st and st["requested_at"] else None}


@router.get("")
async def list_addons(user: dict = Depends(owner_auth.current_user)):
    st = await _states(user["tenant_id"])
    return {"enforced": is_enforced(), "addons": [_item(k, st.get(k)) for k in CATALOGUE],
            "note": "Nothing here is charged automatically. Price and setup are agreed with you before anything is switched on."}


@router.post("/{key}/request")
async def request_addon(key: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    c = CATALOGUE.get(key)
    if not c:
        raise HTTPException(404, "Unknown add-on")
    if c["provisioning"] == "included":
        raise HTTPException(409, "This is already part of your plan")
    if c["build"] == "not_built":
        raise HTTPException(409, "We have not built this yet. We will tell you when it is available.")
    await db.pool().execute(
        "INSERT INTO tenant_addons(tenant_id,addon_key,status) VALUES($1,$2,'requested') ON CONFLICT (tenant_id,addon_key) DO UPDATE SET "
        "requested_at=now() WHERE tenant_addons.status='disabled'", user["tenant_id"], key)
    return _item(key, (await _states(user["tenant_id"])).get(key))


# ---- operator side ------------------------------------------------------------------------------

class EnableIn(BaseModel):
    approved_by: str = Field(default="", max_length=120)    # who OK'd any spend; required for 'purchase' add-ons


async def _tenant_id(slug: str):
    tid = await db.pool().fetchval("SELECT id FROM tenants WHERE slug=$1", slug)
    if not tid:
        raise HTTPException(404, "Unknown business")
    return tid


@admin_router.get("/addons/requests")
async def admin_requests():
    rows = await db.pool().fetch("SELECT t.slug,a.addon_key,a.requested_at FROM tenant_addons a JOIN tenants t ON t.id=a.tenant_id WHERE a.status='requested' ORDER BY a.requested_at")
    return [{"slug": r["slug"], "addon": r["addon_key"], "name": CATALOGUE[r["addon_key"]]["name"], "requested_at": r["requested_at"].isoformat()} for r in rows]


@admin_router.post("/tenants/{slug}/addons/{key}/enable")
async def admin_enable(slug: str, key: str, body: EnableIn, request: Request):
    c = CATALOGUE.get(key)
    if not c:
        raise HTTPException(404, "Unknown add-on")
    if c["build"] == "not_built":
        raise HTTPException(409, "This add-on is not built yet, so there is nothing to switch on")
    if c["provisioning"] == "purchase" and len(body.approved_by.strip()) < 2:
        raise HTTPException(400, "This add-on costs real money to provide. Record who approved the spend in approved_by.")
    op = getattr(request.state, "admin_operator", None) or {}
    tid = await _tenant_id(slug)
    await db.pool().execute(
        "INSERT INTO tenant_addons(tenant_id,addon_key,status,enabled_at,approved_by,enabled_by) VALUES($1,$2,'enabled',now(),$3,$4) "
        "ON CONFLICT (tenant_id,addon_key) DO UPDATE SET status='enabled', enabled_at=now(), approved_by=$3, enabled_by=$4",
        tid, key, body.approved_by.strip(), str(op.get("name") or "operator"))
    return {"ok": True, "addon": key, "status": "enabled", "charged": False}


@admin_router.post("/tenants/{slug}/addons/{key}/disable")
async def admin_disable(slug: str, key: str):
    if key not in CATALOGUE:
        raise HTTPException(404, "Unknown add-on")
    tid = await _tenant_id(slug)
    await db.pool().execute("UPDATE tenant_addons SET status='disabled' WHERE tenant_id=$1 AND addon_key=$2", tid, key)
    return {"ok": True, "addon": key, "status": "disabled"}
