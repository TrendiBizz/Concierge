"""Owner portal, auth/session, team management, push notifications, onboarding, knowledge base,
channel authorizations, pause switch, install requests, and release notice routes.

Moved out of app/main.py unchanged; paths and behaviour are identical. main.py re-exports the
handlers, helpers, and request models so existing imports (tests, tooling) keep working.
"""
import asyncio
from datetime import datetime, timezone
import json
import logging
import sys
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .. import (
    brand_from_site, channel_authorization, channel_health, db, inbound_policy,
    inbound_readiness, ingest, install_requests, owner_auth, owner_knowledge,
    owner_onboarding, provider_readiness, releases, reply_address, tenant_pause,
    tenants, webpush,
)

log = logging.getLogger("concierge")
router = APIRouter()


def _main():
    return sys.modules[__package__.rsplit(".", 1)[0] + ".main"]


class OwnerInvite(BaseModel):
    email: str = Field(max_length=320)
    role: Literal["viewer", "editor", "owner"] = "viewer"
    # Opt-in: email the single-use link to the invitee. Off by default so the operator can still
    # deliver it over a channel they have verified themselves.
    send_email: bool = False


COUNTRY_LOCALE = {
    "FR": "fr-FR", "BE": "fr-FR", "CA": "fr-FR", "CH": "fr-FR",
    "ES": "es-ES", "MX": "es-ES", "AR": "es-ES", "CO": "es-ES", "CL": "es-ES",
    "DE": "de-DE", "AT": "de-DE",
    "BR": "pt-BR", "PT": "pt-BR",
    "CN": "zh-CN", "TW": "zh-CN", "HK": "zh-CN", "SG": "zh-CN",
    "JP": "ja-JP", "KR": "ko-KR",
    "SA": "ar-SA", "AE": "ar-SA", "EG": "ar-SA", "QA": "ar-SA",
    "NL": "nl-NL",
    "IT": "it-IT",
    "PL": "pl-PL",
}


@router.get("/owner/locale")
async def owner_locale(request: Request):
    country = (request.headers.get("cf-ipcountry") or "").upper()
    return {"country": country, "locale": COUNTRY_LOCALE.get(country, "en"),
            "supported": ["en", "fr-FR", "es-ES", "de-DE", "pt-BR", "zh-CN", "ja-JP", "ko-KR", "ar-SA", "nl-NL", "it-IT", "pl-PL"]}


@router.get("/owner/me")
async def owner_me(user: dict = Depends(owner_auth.current_user)):
    return {"email": user["email"], "role": user["role"], "tenant": user["slug"]}


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class PushSubscribe(BaseModel):
    endpoint: str = Field(min_length=20, max_length=1000)
    keys: PushKeys
    user_agent: str = Field(default="", max_length=300)


class PushEndpoint(BaseModel):
    endpoint: str = Field(min_length=20, max_length=1000)


@router.get("/owner/sw.js", include_in_schema=False)
async def owner_service_worker():
    """The owner page's alert worker. Served under /owner/ (the only prefix the public proxy forwards)
    and allowed to control /owner-ui, which a worker at this path could not otherwise do."""
    return FileResponse(_main().STATIC_DIR / "owner-sw.min.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff",
                                 "Service-Worker-Allowed": "/owner-ui"})


@router.get("/owner/push/key")
async def owner_push_key(user: dict = Depends(owner_auth.current_user)):
    if not webpush.configured():
        raise HTTPException(503, "Phone alerts are not set up on this server yet")
    return {"public_key": _main().settings.vapid_public_key}


@router.post("/owner/push/subscribe", status_code=201)
async def owner_push_subscribe(body: PushSubscribe, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    if not webpush.allowed_endpoint(body.endpoint):
        raise HTTPException(400, "That device's push service is not supported")
    await webpush.save(user["tenant_id"], body.endpoint, body.keys.p256dh, body.keys.auth, body.user_agent)
    return {"subscribed": True}


@router.post("/owner/push/unsubscribe")
async def owner_push_unsubscribe(body: PushEndpoint, user: dict = Depends(owner_auth.current_user)):
    await webpush.remove(user["tenant_id"], body.endpoint)
    return {"subscribed": False}


@router.post("/owner/push/test", status_code=202)
async def owner_push_test(body: PushEndpoint, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    return await webpush.send_test(user["tenant_id"], body.endpoint)


@router.get("/owner/channel-health")
async def owner_channel_health(user: dict = Depends(owner_auth.current_user)):
    """Plain status of email alerts, the SMS phone and voice calls for this business."""
    return await channel_health.channel_report(user["tenant_id"])


@router.post("/owner/alerts/test", status_code=202)
async def owner_test_alert(user: dict = Depends(owner_auth.current_user)):
    """Send a test alert to the owner's own email and mobile so they can confirm it arrives."""
    owner_auth.require_role(user, "owner")
    tenant = await _main()._require_tenant(user["slug"])
    return await channel_health.send_test_alert(tenant)


class InstallRequest(BaseModel):
    website: str = Field(default="", max_length=300)
    platform: str = Field(default="unsure", max_length=30)
    contact_name: str = Field(default="", max_length=120)
    contact_phone: str = Field(default="", max_length=40)
    note: str = Field(default="", max_length=1000)


@router.post("/owner/install-request")
async def owner_install_request(body: InstallRequest, user: dict = Depends(owner_auth.current_user)):
    """The customer asks us to put the chat on their site. No code, no third party."""
    owner_auth.require_role(user, "editor")
    return await install_requests.create(
        user["tenant_id"], body.website, body.platform, body.contact_name, body.contact_phone,
        body.note)


@router.get("/owner/install-requests")
async def owner_install_requests(user: dict = Depends(owner_auth.current_user)):
    return await install_requests.for_tenant(user["tenant_id"])


@router.get("/version")
@router.get("/owner/version")  # the public edge only forwards /owner/*, so the Studio footer reads this one
async def public_version():
    """Which release is live. Public on purpose: it names a number, nothing about any business."""
    return {"version": releases.CURRENT_VERSION, "label": releases.label()}


@router.get("/owner/release")
async def owner_release(user: dict = Depends(owner_auth.current_user)):
    seen = await db.pool().fetchval("SELECT last_seen_version FROM tenant_users WHERE id=$1", user["id"])
    return releases.notice(int(seen or 0))


@router.post("/owner/release/seen")
async def owner_release_seen(user: dict = Depends(owner_auth.current_user)):
    await releases.mark_seen(user["id"])
    return {"seen": releases.CURRENT_VERSION}


@router.get("/owner/provider-readiness")
async def owner_provider_readiness(user: dict = Depends(owner_auth.current_user)):
    """What is blocking each provider, and which steps need a person rather than a deployment.

    Reads configuration only and changes nothing. A step marked ready means the software side is
    satisfied; it is NOT a claim that the provider has accepted anything, which only the provider
    can confirm.
    """
    owner_auth.require_role(user, "owner")
    return provider_readiness.report()


@router.post("/owner/auth/logout")
async def owner_logout(request: Request, user: dict = Depends(owner_auth.current_user)):
    await owner_auth.logout(owner_auth.session_token(
        request.headers.get("authorization", ""), request.cookies.get(owner_auth.SESSION_COOKIE, "")))
    response = JSONResponse({"ok": True})
    response.delete_cookie(owner_auth.SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return response


@router.get("/owner/onboarding")
async def owner_onboarding_overview(user: dict = Depends(owner_auth.current_user)):
    try:
        return await owner_onboarding.overview(user["tenant_id"])
    except ValueError:
        raise HTTPException(404, "Business not found") from None


@router.patch("/owner/onboarding/profile")
async def owner_onboarding_update(
    body: owner_onboarding.OwnerBusinessProfile,
    user: dict = Depends(owner_auth.current_user),
):
    owner_auth.require_role(user, "owner")
    try:
        return await owner_onboarding.update_profile(user["slug"], body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.get("/owner/onboarding/authorizations")
async def owner_channel_authorizations(user: dict = Depends(owner_auth.current_user)):
    return await channel_authorization.authorizations(user["tenant_id"])


@router.post("/owner/knowledge/import-website")
async def owner_import_website(user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    tenant = await tenants.get_by_id(user['tenant_id'])
    try:
        async with asyncio.timeout(55):
            result = await ingest.ingest_site(tenant, max_pages=15)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except Exception:
        raise HTTPException(503, "Website import could not finish. Existing knowledge is retained; retry or upload business information.") from None
    if not result['chunks']:
        raise HTTPException(422, "No readable pages were imported. Check robots.txt or upload business information.")
    return result


@router.get("/owner/knowledge")
async def owner_knowledge_list(user: dict = Depends(owner_auth.current_user)):
    return await owner_knowledge.documents(user["tenant_id"])


@router.post("/owner/knowledge", status_code=201)
async def owner_knowledge_save(body: owner_knowledge.BusinessDocument,
                               user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    try:
        return await owner_knowledge.save(user["tenant_id"], body)
    except ValueError:
        raise HTTPException(400, "Business document could not be saved") from None
    except Exception:
        # Do not disclose document text, model/network diagnostics or DB errors.
        raise HTTPException(503, "Document processing is unavailable; your saved information is unchanged") from None


@router.delete("/owner/knowledge/{document_id}")
async def owner_knowledge_delete(document_id: str,
                                 user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if not await owner_knowledge.remove(user["tenant_id"], document_id):
        raise HTTPException(404, "Business document not found")
    return {"ok": True}


@router.get("/owner/onboarding/brand-suggestion")
async def owner_brand_suggestion(website: str = "",
                                 user: dict = Depends(owner_auth.current_user)):
    """Read the business's own public website and propose its brand.

    The review screen shows this proposal so the owner confirms rather than types.
    Nothing is written: no tenant field, no brand row, no consent. Every uncertain
    answer comes back as a note instead of a guess.
    """
    owner_auth.require_role(user, "owner")
    if not website.strip():
        tenant = await tenants.get_by_id(user["tenant_id"])
        website = (tenant or {}).get("site_url") or ""
    try:
        async with asyncio.timeout(40):
            return await brand_from_site.suggest(website)
    except TimeoutError:
        raise HTTPException(504, "That website took too long to answer. Try again, or enter your details yourself.") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except Exception:
        log.exception("brand suggestion failed")
        raise HTTPException(503, "We could not read that website just now. Enter your details yourself; nothing was saved.") from None


@router.get("/owner/onboarding/booking-suggestion")
async def owner_booking_suggestion(user: dict = Depends(owner_auth.current_user)):
    """Hours read from the business's own website, so the owner confirms instead of typing.

    Read-only and never fatal: an unreadable or hour-less site returns empty hours and the
    Bookings screen asks the owner directly. No tenant field is written here.
    """
    tenant = await tenants.get_by_id(user["tenant_id"])
    site = (tenant or {}).get("site_url") or ""
    if not site:
        return {"site_url": "", "host": "", "business_hours": {}}
    try:
        async with asyncio.timeout(25):
            return await brand_from_site.suggest_hours(site)
    except Exception:
        log.info("booking hours suggestion unavailable for %s", user["tenant_id"], exc_info=True)
        return {"site_url": site, "host": "", "business_hours": {}}


@router.get("/owner/onboarding/install-check")
async def owner_install_check(website: str = "",
                              user: dict = Depends(owner_auth.current_user)):
    """Is the chat widget actually on the customer's live page? Read-only.

    Combines live HTML + CSP inspection with real browser heartbeats recorded when widget.js
    boots on the customer's domain (so GTM / SPA / Cloudflare-gated installs still verify).
    """
    owner_auth.require_role(user, "owner")
    tenant = await tenants.get_by_id(user["tenant_id"]) or {}
    site = website.strip() or (tenant.get("site_url") or "")
    hb = await db.pool().fetchrow(
        "SELECT widget_last_seen_at, widget_seen_origin FROM onboarding_progress WHERE tenant_id=$1",
        user["tenant_id"],
    )
    last_seen = hb["widget_last_seen_at"].isoformat() if hb and hb["widget_last_seen_at"] else None
    seen_origin = (hb["widget_seen_origin"] or "") if hb else ""

    if not site and last_seen:
        return {
            "url": seen_origin,
            "found": True,
            "script": True,
            "key": True,
            "csp_blocks": [],
            "cache_stale": False,
            "live_heartbeat": True,
            "widget_last_seen_at": last_seen,
            "widget_seen_origin": seen_origin,
            "detail": f"Live chat widget confirmed running on {seen_origin}.",
        }
    try:
        async with asyncio.timeout(30):
            res = await brand_from_site.check_install(site, tenant.get("public_key") or "")
    except TimeoutError:
        if last_seen:
            return {
                "url": seen_origin or site, "found": True, "script": True, "key": True,
                "csp_blocks": [], "cache_stale": False, "live_heartbeat": True,
                "widget_last_seen_at": last_seen, "widget_seen_origin": seen_origin,
                "detail": f"Live chat widget confirmed running on {seen_origin} (direct page scan timed out).",
            }
        raise HTTPException(504, "Your website took too long to answer. Try again in a moment.") from None
    except ValueError as exc:
        if last_seen and site:
            return {
                "url": seen_origin or site, "found": True, "script": True, "key": True,
                "csp_blocks": [], "cache_stale": False, "live_heartbeat": True,
                "widget_last_seen_at": last_seen, "widget_seen_origin": seen_origin,
                "detail": f"Live chat widget confirmed running on {seen_origin}.",
            }
        raise HTTPException(400, str(exc)) from None
    except Exception:
        if last_seen:
            return {
                "url": seen_origin or site, "found": True, "script": True, "key": True,
                "csp_blocks": [], "cache_stale": False, "live_heartbeat": True,
                "widget_last_seen_at": last_seen, "widget_seen_origin": seen_origin,
                "detail": f"Live chat widget confirmed running on {seen_origin}.",
            }
        log.exception("install check failed")
        raise HTTPException(503, "We could not read your website just now. Try again in a moment.") from None

    res["live_heartbeat"] = bool(last_seen)
    res["widget_last_seen_at"] = last_seen
    res["widget_seen_origin"] = seen_origin
    if not res.get("found") and last_seen and not res.get("csp_blocks"):
        res["found"] = True
        res["detail"] = f"Live chat widget confirmed running on {seen_origin} (loaded via tag manager or script)."
    return res


@router.get("/owner/onboarding/inbound-readiness")
async def owner_inbound_readiness(user: dict = Depends(owner_auth.current_user)):
    """Whole-chain check for this tenant's inbound email. Onboarding must not claim
    email is ready unless every link is green: a missing consent row drops real mail."""
    return await inbound_readiness.check(user["tenant_id"])


@router.get("/owner/inbound-audit")
async def owner_inbound_audit(limit: int = 50, user: dict = Depends(owner_auth.current_user)):
    """Refused and blocked inbound mail for this tenant: who, what and why.

    A count alone told the owner that mail was lost but never which customer sent it.
    """
    _main()._email_feature_gate()
    return await inbound_policy.recent(user["tenant_id"], max(1, min(limit, 200)))


@router.get("/owner/onboarding/authorization-audit")
async def owner_authorization_audit(
    limit: int = 50, user: dict = Depends(owner_auth.current_user),
):
    """Who granted or revoked each channel, and how. The database writes these rows, so a
    direct-SQL change is recorded too (actor_kind='direct') instead of vanishing."""
    return await channel_authorization.audit_log(user["tenant_id"], max(1, min(limit, 200)))


class PauseRequest(BaseModel):
    paused: bool


@router.get("/owner/pause")
async def owner_pause_state(user: dict = Depends(owner_auth.current_user)):
    """Always readable, so the Studio can show the switch without hunting for a permission."""
    return await tenant_pause.state(user["tenant_id"])


@router.post("/owner/pause")
async def owner_set_pause(body: PauseRequest, user: dict = Depends(owner_auth.current_user)):
    """Stop or resume Concierge for this business only.

    Never the operator's deployment-wide kill switch (flood_guard): one customer must not be able
    to silence another. Also never allows bypassing a billing suspension.
    """
    owner_auth.require_role(user, "owner")
    if not body.paused:
        current = await tenant_pause.state(user["tenant_id"])
        if current.get("paused") and current.get("by") == "billing":
            raise HTTPException(402, "Update your payment method under Billing to resume")
    return await tenant_pause.set_paused(
        user["tenant_id"], body.paused, user.get("email") or "owner")


@router.post("/owner/onboarding/authorizations")
async def owner_channel_authorization_update(
    body: channel_authorization.ChannelAuthorization,
    user: dict = Depends(owner_auth.current_user),
):
    owner_auth.require_role(user, "owner")
    try:
        result = await channel_authorization.record_authorization(
            user["tenant_id"], user["id"], body,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    # Consenting to read email is useless if the inbox is still switched off. A mailbox that was
    # registered before consent existed stays disabled until something re-enables it, which used to
    # mean the operator running SQL by hand while the customer saw "email is not ready".
    if body.authorized and body.channel == "email_read":
        tenant = await tenants.get_by_id(user["tenant_id"])
        if tenant and (tenant.get("reply_address") or "").strip():
            try:
                await reply_address.ensure(tenant)
                result["mailbox"] = "enabled"
            except Exception:  # noqa: BLE001 - the consent must not fail on a routing problem
                log.exception("reply mailbox could not be re-enabled for %s", user.get("slug"))
                result["mailbox"] = "could not be re-enabled automatically"
    return result


class EmailAutoReplyRequest(BaseModel):
    enabled: bool
    acknowledgement: bool = False


@router.post("/owner/onboarding/email-auto-reply")
async def owner_set_email_auto_reply(
    body: EmailAutoReplyRequest,
    user: dict = Depends(owner_auth.current_user),
):
    """Turn automatic email replies on or off for this business, as one auditable action.

    Enabling requires acknowledgement and sets the flag plus BOTH channel authorizations, because a
    reply is only delivered when all three agree. The response reports whether the channel is
    actually ready rather than implying success from the flag alone.
    """
    owner_auth.require_role(user, "owner")
    tenant = await tenants.get_by_id(user["tenant_id"])
    if tenant is None:
        raise HTTPException(404, "Business not found")
    try:
        return await owner_onboarding.set_email_auto_reply(
            tenant, enabled=body.enabled, actor_id=user["id"], acknowledgement=body.acknowledgement,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


class NativeBookingRequest(BaseModel):
    enabled: bool
    acknowledgement: bool = False


@router.post("/owner/onboarding/native-booking")
async def owner_set_native_booking(
    body: NativeBookingRequest,
    user: dict = Depends(owner_auth.current_user),
):
    """Turn customer booking on or off, refusing an enable that could never book anything.

    Enabling requires acknowledgement and usable opening hours. Without that check an owner could
    switch booking on with every day closed, and the assistant would answer "no free times" for
    every date the customer asked about -- silent breakage, because nothing raises.
    """
    owner_auth.require_role(user, "owner")
    tenant = await tenants.get_by_id(user["tenant_id"])
    if tenant is None:
        raise HTTPException(404, "Business not found")
    try:
        return await owner_onboarding.set_native_booking(
            tenant, enabled=body.enabled, acknowledgement=body.acknowledgement,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.get("/owner/onboarding/readiness")
async def owner_channel_readiness(user: dict = Depends(owner_auth.current_user)):
    status = await owner_onboarding.overview(user["tenant_id"])
    declarations = await channel_authorization.authorizations(user["tenant_id"])
    settings = _main().get_settings()
    checks = {
        "telephone": status["channels"]["telephone"]["configured"],
        "call_recording": bool(
            (settings.voice_recording_enabled and status["channels"].get("website_voice", {}).get("configured"))
            or (settings.phone_recording_enabled and settings.twilio_account_sid and settings.twilio_auth_token)
        ),
        "email_read": bool(settings.inbound_cloudflare_enabled),
        "email_send": status["channels"]["email"]["configured"],
        "sms_read": status["channels"]["sms"]["configured"],
        "sms_send": status["channels"]["sms"]["configured"],
        "social": status["channels"]["social"]["configured"],
    }
    return {
        "business": status["business"]["name"],
        "channels": channel_authorization.readiness(declarations, checks),
        "customer_activation_enabled": False,
    }


class OnboardingProgressUpdate(BaseModel):
    completed_steps: list[str] | None = None
    current_stage: int | None = Field(default=None, ge=1, le=7)
    launched: bool | None = None


class OnboardingTestChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=600)


async def _onboarding_auto_checks(tid) -> dict:
    """Server-verified readiness facts shared by GET progress and the launch gate."""
    overview = await owner_onboarding.overview(tid)
    biz = overview.get("business") or {}
    channels = overview.get("channels") or {}
    doc_count = await db.pool().fetchval(
        "SELECT count(DISTINCT url) FROM chunks WHERE tenant_id=$1", tid
    ) or 0
    cal_connected = bool(await db.pool().fetchval(
        "SELECT 1 FROM calendar_connections WHERE tenant_id=$1 AND enabled LIMIT 1", tid
    ))
    int_connected = await db.pool().fetchval(
        "SELECT count(*) FROM tenant_integrations WHERE tenant_id=$1 AND status='connected'", tid
    ) or 0
    pause_state = await tenant_pause.state(tid)

    auto_checks = {
        "identity": bool((biz.get("name") or "").strip() and (biz.get("site_url") or "").strip()),
        "name_set": bool((biz.get("name") or "").strip()),
        "knowledge_docs": int(doc_count),
        "alerts_configured": bool((biz.get("notify_email") or "").strip()),
        "widget_verified": bool((channels.get("website_chat") or {}).get("verified")),
        "booking_enabled": bool(biz.get("native_booking")),
        "calendar_connected": cal_connected,
        "phone_configured": bool((channels.get("telephone") or {}).get("configured")),
        "email_configured": bool((channels.get("email") or {}).get("configured")),
        "sms_configured": bool((channels.get("sms") or {}).get("configured")),
        "integrations_connected": int(int_connected),
        "paused": bool(pause_state.get("paused")),
    }
    return auto_checks


@router.get("/owner/onboarding/progress")
async def owner_onboarding_progress(user: dict = Depends(owner_auth.current_user)):
    """Return saved 7-stage onboarding progress plus live server-verified readiness checks."""
    tid = user["tenant_id"]
    row = await db.pool().fetchrow(
        "SELECT completed_steps, current_stage, launched_at, app_installed_at, updated_at "
        "FROM onboarding_progress WHERE tenant_id=$1",
        tid,
    )
    completed = []
    current_stage = 1
    launched_at = None
    app_installed_at = None
    if row:
        app_installed_at = row["app_installed_at"].isoformat() if row["app_installed_at"] else None
        raw_steps = row["completed_steps"]
        completed = json.loads(raw_steps) if isinstance(raw_steps, str) else list(raw_steps or [])
        current_stage = int(row["current_stage"] or 1)
        launched_at = row["launched_at"].isoformat() if row["launched_at"] else None

    auto_checks = await _onboarding_auto_checks(tid)
    return {
        "completed_steps": completed,
        "current_stage": current_stage,
        "launched_at": launched_at,
        "app_installed_at": app_installed_at,
        "auto_checks": auto_checks,
        "needs_setup": needs_setup(completed, launched_at, auto_checks),
    }


@router.post("/owner/onboarding/app-installed")
async def owner_app_installed(user: dict = Depends(owner_auth.current_user)):
    """The Studio calls this when it is running as an app installed on a phone. First time wins."""
    await db.pool().execute(
        """INSERT INTO onboarding_progress(tenant_id, app_installed_at) VALUES($1, now())
           ON CONFLICT (tenant_id) DO UPDATE
           SET app_installed_at=COALESCE(onboarding_progress.app_installed_at, now())""",
        user["tenant_id"])
    return {"ok": True}


def needs_setup(completed: list, launched_at, auto_checks: dict) -> bool:
    """Should the Studio open the Setup assistant? Asked of the business, not the browser.

    It used to hang on a per-tab sessionStorage flag set only by a fresh link, so a new owner who
    came back any other way landed on an empty dashboard (Jo, 2026-12-04). A business is set up
    once the assistant (or the hub's first stage) is done, it has launched, or it already has a
    name, a website and knowledge from that website.
    """
    if launched_at or "identity" in completed:
        return False
    return not (auto_checks.get("identity") and auto_checks.get("knowledge_docs"))


@router.put("/owner/onboarding/progress")
async def owner_onboarding_progress_save(
    body: OnboardingProgressUpdate,
    user: dict = Depends(owner_auth.current_user),
):
    """Persist the owner's 7-stage onboarding progress so they can pause and resume anywhere."""
    owner_auth.require_role(user, "editor")
    tid = user["tenant_id"]
    existing = await db.pool().fetchrow(
        "SELECT completed_steps, current_stage, launched_at FROM onboarding_progress WHERE tenant_id=$1",
        tid,
    )
    cur_steps = []
    cur_stage = 1
    launched_at = None
    if existing:
        raw = existing["completed_steps"]
        cur_steps = json.loads(raw) if isinstance(raw, str) else list(raw or [])
        cur_stage = int(existing["current_stage"] or 1)
        launched_at = existing["launched_at"]

    if body.completed_steps is not None:
        allowed = {"identity", "alerts", "widget", "bookings", "phone", "channels", "launch"}
        cur_steps = sorted({s for s in body.completed_steps if s in allowed})
    if body.current_stage is not None:
        cur_stage = body.current_stage
    if body.launched is True and launched_at is None:
        checks = await _onboarding_auto_checks(tid)
        missing = []
        if not checks["name_set"]:
            missing.append("business name")
        if not checks["knowledge_docs"]:
            missing.append("knowledge (read your website or add a note)")
        if not checks["alerts_configured"]:
            missing.append("an alert email")
        if missing:
            raise HTTPException(409, "Before you launch, add: " + ", ".join(missing) + ".")
        launched_at = datetime.now(timezone.utc)
    if body.launched is True:
        if "launch" not in cur_steps:
            cur_steps.append("launch")
    elif body.launched is False:
        launched_at = None

    row = await db.pool().fetchrow(
        """INSERT INTO onboarding_progress(tenant_id, completed_steps, current_stage, launched_at, updated_at)
           VALUES($1, $2::jsonb, $3, $4, now())
           ON CONFLICT (tenant_id) DO UPDATE
           SET completed_steps=EXCLUDED.completed_steps,
               current_stage=EXCLUDED.current_stage,
               launched_at=EXCLUDED.launched_at,
               updated_at=now()
           RETURNING completed_steps, current_stage, launched_at""",
        tid, json.dumps(cur_steps), cur_stage, launched_at,
    )
    raw_out = row["completed_steps"]
    steps_out = json.loads(raw_out) if isinstance(raw_out, str) else list(raw_out or [])
    return {
        "completed_steps": steps_out,
        "current_stage": int(row["current_stage"]),
        "launched_at": row["launched_at"].isoformat() if row["launched_at"] else None,
    }


@router.post("/owner/onboarding/test-chat")
async def owner_onboarding_test_chat(
    body: OnboardingTestChatRequest,
    user: dict = Depends(owner_auth.current_user),
):
    """Run a safe dry-run chat turn against this business's knowledge base without creating CRM leads or alerts."""
    from .. import chat as chat_mod
    tenant = await tenants.get_by_id(user["tenant_id"])
    if tenant is None:
        raise HTTPException(404, "Business not found")
    res = await chat_mod.run_turn(
        tenant,
        f"onboarding-sandbox:{tenant['id']}",
        "chat",
        body.message.strip(),
        dry_run=True,
    )
    return {"reply": res.get("reply") or "", "dry_run": True}


@router.post("/owner/onboarding/test-alert")
async def owner_onboarding_test_alert(user: dict = Depends(owner_auth.current_user)):
    """Queue a clearly labeled [TEST] owner alert email to verify alert routing (never sends real SMS/calls)."""
    owner_auth.require_role(user, "editor")
    from .. import outbox as outbox_mod
    from ..contact import is_email
    tenant = await tenants.get_by_id(user["tenant_id"])
    if tenant is None:
        raise HTTPException(404, "Business not found")
    to_addr = (tenant.get("notify_email") or "").strip()
    if not is_email(to_addr):
        raise HTTPException(422, "Add a valid notification email address first.")
    subj = f"[TEST] Concierge alert check for {tenant.get('name') or 'your business'}"
    body_txt = (
        f"This is a test alert from Trendi Concierge for {tenant.get('name') or 'your business'}.\n\n"
        "When a real customer enquires via website chat, phone, voicemail, SMS, or email, "
        "you will receive one clear summary alert here with their details and a link to Studio.\n\n"
        "No action is needed — your alert inbox is connected."
    )
    await outbox_mod.enqueue(
        tenant["id"], "owner_alert", "email", to_addr, body_txt,
        subject=subj, dedupe_key=f"onboarding-test:{tenant['id']}:{int(datetime.now(timezone.utc).timestamp() // 30)}",
    )
    return {"queued": True, "channel": "email", "to": to_addr}


@router.get("/owner/onboarding/preview-slots")
async def owner_onboarding_preview_slots(days: int = 7, user: dict = Depends(owner_auth.current_user)):
    """Preview the business's next available booking slots based on opening hours and connected calendars."""
    from .. import booking as booking_mod
    tenant = await tenants.get_by_id(user["tenant_id"])
    if tenant is None:
        raise HTTPException(404, "Business not found")
    slots = await booking_mod.next_slots(tenant, days=days, limit=24)
    return {"timezone": tenant.get("timezone") or "UTC", "slots": slots}


@router.post("/owner/invitations", status_code=201)
async def owner_invite(body: OwnerInvite, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    try:
        token = await owner_auth.make_invite(user["tenant_id"], body.email, body.role)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"invitation_token": token, "invitation_url": owner_auth.invitation_link(token),
            "expires_in_hours": 24}


class TeamRoleIn(BaseModel):
    role: Literal["viewer", "editor", "owner"]


async def _team_member(tenant_id, user_id):
    row = await db.pool().fetchrow(
        "SELECT id, email, role, active FROM tenant_users WHERE tenant_id=$1 AND id=$2",
        tenant_id, user_id)
    if not row:
        raise HTTPException(404, "That person is not on this account")
    return dict(row)


async def _other_active_owner_exists(tenant_id, user_id) -> bool:
    return bool(await db.pool().fetchval(
        "SELECT 1 FROM tenant_users WHERE tenant_id=$1 AND role='owner' AND active AND id<>$2",
        tenant_id, user_id))


@router.get("/owner/team")
async def owner_team(user: dict = Depends(owner_auth.current_user)):
    """Who can get into this workspace, and who has been invited but not arrived yet.

    The list is deliberately plain: email, role, state. A business that shares access needs to see
    it and take it away again -- without this, a departed staff member kept their login forever.
    """
    members = await db.pool().fetch(
        "SELECT id, email, role, active, created_at FROM tenant_users "
        "WHERE tenant_id=$1 ORDER BY active DESC, email", user["tenant_id"])
    invites = await db.pool().fetch(
        "SELECT email, role, expires_at FROM tenant_invites "
        "WHERE tenant_id=$1 AND used_at IS NULL AND expires_at > now() ORDER BY created_at DESC",
        user["tenant_id"])
    return {
        "members": [{"id": str(m["id"]), "email": m["email"], "role": m["role"],
                     "active": m["active"], "created_at": m["created_at"].isoformat()}
                    for m in members],
        "invitations": [{"email": i["email"], "role": i["role"],
                         "expires_at": i["expires_at"].isoformat()} for i in invites],
        "you": str(user["id"]),
    }


@router.patch("/owner/team/{user_id}")
async def owner_team_role(user_id: uuid.UUID, body: TeamRoleIn,
                          user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    target = await _team_member(user["tenant_id"], user_id)
    if target["role"] == "owner" and body.role != "owner":
        if not await _other_active_owner_exists(user["tenant_id"], user_id):
            raise HTTPException(400, "A business needs at least one owner")
    await db.pool().execute(
        "UPDATE tenant_users SET role=$3 WHERE tenant_id=$1 AND id=$2",
        user["tenant_id"], user_id, body.role)
    return {"id": str(user_id), "role": body.role}


@router.post("/owner/team/{user_id}/deactivate")
async def owner_team_deactivate(user_id: uuid.UUID, user: dict = Depends(owner_auth.current_user)):
    """Take a person's access away. Their history stays; their login stops working immediately."""
    owner_auth.require_role(user, "owner")
    if str(user_id) == str(user["id"]):
        raise HTTPException(400, "You cannot remove your own access")
    target = await _team_member(user["tenant_id"], user_id)
    if target["role"] == "owner" and not await _other_active_owner_exists(user["tenant_id"], user_id):
        raise HTTPException(400, "A business needs at least one owner")
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "UPDATE tenant_users SET active=false WHERE tenant_id=$1 AND id=$2",
                user["tenant_id"], user_id)
            # Sessions check `active`, but kill them outright and revoke any outstanding invites/
            # recovery links/codes so a deactivated member cannot self-reactivate.
            await conn.execute("DELETE FROM tenant_sessions WHERE user_id=$1", user_id)
            await conn.execute(
                "DELETE FROM tenant_invites WHERE tenant_id=$1 AND lower(email)=lower($2)",
                user["tenant_id"], target["email"])
    return {"id": str(user_id), "active": False}


@router.post("/owner/team/{user_id}/reactivate")
async def owner_team_reactivate(user_id: uuid.UUID, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    target = await _team_member(user["tenant_id"], user_id)
    await db.pool().execute(
        "UPDATE tenant_users SET active=true WHERE tenant_id=$1 AND id=$2",
        user["tenant_id"], user_id)
    return {"id": str(user_id), "active": True, "email": target["email"]}
