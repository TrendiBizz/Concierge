"""Newsletter builder: an owner composes an email from simple blocks, previews who it reaches, sends, and sees per-campaign stats.

It is a front door to the existing campaign engine (app/campaigns.py), so every safety rule there still applies and cannot be
skipped from here: only leads with recorded MARKETING consent, opted-out people never mailed, unsubscribe link and one-click
header on every email, recipient cap, cooldown between campaigns, sends spread over time, preview-then-confirm with the exact
audience count, and the per-business `campaigns_enabled` switch (off until the operator turns it on).

Content is blocks, never raw HTML (heading, text, button, image, divider), so nothing an owner types can inject markup or script.
Links must be https; images must be https. Stats: sent / failed / waiting, unique people who clicked and per-link clicks (needs
TRACKED_LINKS_BASE; otherwise the page says clicks are not being tracked), and "opens" from the mail provider, labelled as a soft
signal because Apple/Gmail privacy proxies open mail automatically. We deliberately add no tracking pixel.
"""
import html as h
import json
import string
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import campaigns, db, engagement, owner_auth
from .config import get_settings

router = APIRouter(prefix="/owner/newsletters", tags=["newsletters"])
MAX_BLOCKS, MAX_TEXT = 20, 1500
FONT = "-apple-system,Segoe UI,Helvetica,Arial,sans-serif"


class Block(BaseModel):
    type: Literal["heading", "text", "button", "image", "divider"]
    text: str = Field(default="", max_length=MAX_TEXT)     # heading/text body, button label, image alt
    url: str = Field(default="", max_length=500)           # button link or image address


class NewsletterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=1, max_length=200)
    blocks: list[Block] = Field(min_length=1, max_length=MAX_BLOCKS)
    older_than_days: int = Field(default=0, ge=0, le=3650)
    statuses: list[Literal["new", "contacted", "booked", "won", "lost"]] = ["new", "contacted", "booked", "won", "lost"]
    min_score: int = Field(default=0, ge=0, le=100)
    max_recipients: int | None = Field(default=None, ge=1)


class SendIn(BaseModel):
    expected_recipients: int = Field(ge=0)


def validate_blocks(blocks: list[dict]) -> None:
    """Raise campaigns.CampaignError for anything we will not put in a customer's inbox."""
    for b in blocks:
        t = b["type"]
        if t in ("heading", "text") and not b["text"].strip():
            raise campaigns.CampaignError(f"A {t} block is empty")
        if t == "button" and not (b["text"].strip() and engagement.clean_url(b["url"]) and b["url"].startswith("https://")):
            raise campaigns.CampaignError("A button needs a label and an https:// link")
        if t == "image" and not (b["url"].startswith("https://") and engagement.clean_url(b["url"])):
            raise campaigns.CampaignError("An image needs an https:// address")
        for field in ("text", "url"):
            try:
                names = [f for _, f, _, _ in string.Formatter().parse(b[field]) if f is not None]
            except ValueError as exc:
                raise campaigns.CampaignError(f"Bad placeholder syntax: {exc}")
            bad = [n for n in names if n not in campaigns.PLACEHOLDERS]
            if bad:
                raise campaigns.CampaignError(f"Unknown placeholder {{{bad[0]}}}. Allowed: {{first}}, {{business}}")


def plain_text(blocks: list[dict]) -> str:
    out = []
    for b in blocks:
        t = b["type"]
        if t == "heading":
            out.append(b["text"].strip())   # not upper-cased: that would turn {first} into {FIRST}
        elif t == "text":
            out.append(b["text"].strip())
        elif t == "button":
            out.append(f"{b['text'].strip()}: {b['url']}")
        elif t == "image" and b["text"].strip():
            out.append(f"[{b['text'].strip()}]")
        elif t == "divider":
            out.append("----")
    return "\n\n".join(out)


async def render_html(blocks: list[dict], tenant: dict, lead: dict, to_addr: str, outbox_id: int | None) -> str:
    """The email as HTML. Buttons go through the click tracker when it is configured; nothing is ever unescaped."""
    base, parts = engagement.tracking_base(), []

    async def link(url: str) -> str:
        if base and outbox_id:
            token = await engagement.remember_link(outbox_id, tenant["id"], url)
            if token:
                return f"{base}{engagement.TRACKED_PATH}/{token}"
        return url

    def fill(s: str) -> str:
        return campaigns.render(s, lead, tenant)

    for b in blocks:
        t = b["type"]
        if t == "heading":
            parts.append(f'<h2 style="margin:24px 0 8px;font-size:22px">{h.escape(fill(b["text"]))}</h2>')
        elif t == "text":
            parts.append(f'<p style="margin:0 0 16px">{h.escape(fill(b["text"])).replace(chr(10), "<br>")}</p>')
        elif t == "button":
            href = await link(fill(b["url"]))
            parts.append(f'<p style="margin:16px 0"><a href="{h.escape(href)}" style="background:#1c1c1e;color:#fff;text-decoration:none;'
                         f'padding:12px 22px;border-radius:8px;display:inline-block">{h.escape(fill(b["text"]))}</a></p>')
        elif t == "image":
            parts.append(f'<p style="margin:16px 0"><img src="{h.escape(b["url"])}" alt="{h.escape(fill(b["text"]))}" style="max-width:100%;height:auto;border-radius:8px"></p>')
        elif t == "divider":
            parts.append('<hr style="border:none;border-top:1px solid #ddd;margin:24px 0">')
    footer = h.escape(campaigns.email_footer(tenant, to_addr).strip()).replace("\n", "<br>")
    import re
    footer = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', footer)
    return (f'<!doctype html><html><body style="font-family:{FONT};font-size:16px;line-height:1.5;color:#1c1c1e;max-width:600px;margin:0 auto;padding:16px">'
            + "".join(parts) + f'<p style="margin-top:32px;font-size:12px;color:#777">{footer}</p></body></html>')


async def html_for_outbox_row(row: dict, tenant: dict) -> str | None:
    """Called by the outbox sender for campaign mail: the block-built HTML, or None for an ordinary text campaign."""
    if not row.get("campaign_id"):
        return None
    blocks = await db.pool().fetchval("SELECT blocks FROM campaigns WHERE id=$1", row["campaign_id"])
    if not blocks:
        return None
    blocks = json.loads(blocks) if isinstance(blocks, str) else blocks
    lead = dict(await db.pool().fetchrow("SELECT name FROM leads WHERE id=$1", row["lead_id"]) or {}) if row.get("lead_id") else {}
    return await render_html(blocks, tenant, lead, row["to_addr"], row["id"])


def _view(c, delivery: dict | None = None) -> dict:
    return {"id": c["id"], "name": c["name"], "subject": c["subject"], "status": c["status"], "recipient_count": c["recipient_count"],
            "created_at": c["created_at"].isoformat(), "queued_at": c["queued_at"].isoformat() if c["queued_at"] else None,
            "blocks": json.loads(c["blocks"]) if isinstance(c["blocks"], str) else c["blocks"], **({"stats": delivery} if delivery is not None else {})}


async def stats(campaign_id: int, tenant_id) -> dict:
    d = await campaigns.stats(campaign_id)
    sent, failed = d.get("sent", 0), d.get("failed", 0)
    clickers = await db.pool().fetchval(
        "SELECT count(DISTINCT e.outbox_id) FROM email_engagement e JOIN outbox o ON o.id=e.outbox_id "
        "WHERE o.campaign_id=$1 AND o.tenant_id=$2 AND e.kind='click'", campaign_id, tenant_id)
    opens = await db.pool().fetchval(
        "SELECT count(DISTINCT e.outbox_id) FROM email_engagement e JOIN outbox o ON o.id=e.outbox_id "
        "WHERE o.campaign_id=$1 AND o.tenant_id=$2 AND e.kind='open'", campaign_id, tenant_id)
    links = await db.pool().fetch(
        "SELECT e.url, count(*) AS n FROM email_engagement e JOIN outbox o ON o.id=e.outbox_id "
        "WHERE o.campaign_id=$1 AND o.tenant_id=$2 AND e.kind='click' GROUP BY e.url ORDER BY n DESC LIMIT 10", campaign_id, tenant_id)
    return {"sent": sent, "failed": failed, "waiting": d.get("pending", 0) + d.get("sending", 0), "cancelled": d.get("cancelled", 0),
            "skipped": d.get("skipped", 0), "unique_clicks": clickers, "click_rate": round(clickers / sent, 3) if sent else 0.0,
            "soft_opens": opens, "open_rate_soft": round(opens / sent, 3) if sent else 0.0,
            "links": [{"url": r["url"], "clicks": r["n"]} for r in links], "click_tracking": bool(engagement.tracking_base()),
            "note": "Opens come from the mail provider and are a soft signal (privacy proxies open mail automatically); clicks are people choosing to follow a link."}


async def _own(user, cid: int) -> dict:
    c = await campaigns.get(cid)
    if not c or str(c["tenant_id"]) != str(user["tenant_id"]) or not c.get("blocks"):
        raise HTTPException(404, "Newsletter not found")
    return c


async def _tenant(user) -> dict:
    return dict(await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", user["tenant_id"]))


class EnableIn(BaseModel):
    i_hold_marketing_consent: bool = False


@router.post("/enable")
async def enable_newsletters(body: EnableIn, user: dict = Depends(owner_auth.current_user)):
    """Owner turns campaigns on for their own business after attesting that the people they email agreed to marketing."""
    owner_auth.require_role(user, "owner")
    if not body.i_hold_marketing_consent:
        raise HTTPException(400, "Confirm you hold marketing consent from the people you will email")
    t = await _tenant(user)
    if t.get("campaigns_locked"):
        raise HTTPException(409, "Campaigns were switched off by Trendi for this business. Contact support to have them switched on.")
    await db.pool().execute("UPDATE tenants SET campaigns_enabled=true, campaigns_attested_at=now(), campaigns_attested_by=$2 WHERE id=$1",
                            user["tenant_id"], str(user.get("email") or user.get("id") or "owner")[:120])
    return {"enabled": True, "note": "Only contacts with recorded marketing consent are ever emailed, every email has an unsubscribe link, and nobody gets two newsletters within "
                                     f"{get_settings().newsletter_cooldown_days} days."}


@router.post("/disable")
async def disable_newsletters(user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    await db.pool().execute("UPDATE tenants SET campaigns_enabled=false WHERE id=$1", user["tenant_id"])
    return {"enabled": False}


@router.get("")
async def list_newsletters(user: dict = Depends(owner_auth.current_user)):
    t = await _tenant(user)
    rows = await db.pool().fetch("SELECT * FROM campaigns WHERE tenant_id=$1 AND blocks IS NOT NULL ORDER BY created_at DESC LIMIT 50", user["tenant_id"])
    return {"ready": campaigns.readiness(t, "email"), "enabled": bool(t.get("campaigns_enabled")), "locked": bool(t.get("campaigns_locked")), "newsletters": [_view(r, await stats(r["id"], user["tenant_id"])) for r in rows]}


@router.post("", status_code=201)
async def create_newsletter(body: NewsletterIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    blocks = [b.model_dump() for b in body.blocks]
    try:
        validate_blocks(blocks)
        campaigns.validate_template(body.subject)
        text = plain_text(blocks)
    except campaigns.CampaignError as exc:
        raise HTTPException(400, str(exc))
    t = await _tenant(user)
    filters = campaigns.clean_filters({"older_than_days": body.older_than_days, "statuses": body.statuses, "min_score": body.min_score,
                                       "max_recipients": body.max_recipients})
    row = await db.pool().fetchrow(
        "INSERT INTO campaigns (tenant_id,name,channel,subject,body,filters,blocks) VALUES ($1,$2,'email',$3,$4,$5::jsonb,$6::jsonb) RETURNING *",
        t["id"], body.name.strip()[:120], body.subject.strip()[:200], text, json.dumps(filters), json.dumps(blocks))
    c = dict(row)
    return {"newsletter": _view(c), "preview": await campaigns.preview(t, c)}


@router.get("/{cid}/preview")
async def preview(cid: int, user: dict = Depends(owner_auth.current_user)):
    c = await _own(user, cid)
    t = await _tenant(user)
    blocks = json.loads(c["blocks"]) if isinstance(c["blocks"], str) else c["blocks"]
    sample = {"name": "Alex Sample"}
    return {"audience": await campaigns.preview(t, c), "ready": campaigns.readiness(t, "email"),
            "html": await render_html(blocks, t, sample, "alex@example.com", None)}


@router.post("/{cid}/send")
async def send_newsletter(cid: int, body: SendIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    c = await _own(user, cid)
    try:
        return await campaigns.send(await _tenant(user), c, body.expected_recipients)
    except campaigns.CampaignError as exc:
        raise HTTPException(409, str(exc))


@router.post("/{cid}/cancel")
async def cancel_newsletter(cid: int, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    c = await _own(user, cid)
    return {"cancelled_pending": await campaigns.cancel(c)}


@router.get("/{cid}/stats")
async def newsletter_stats(cid: int, user: dict = Depends(owner_auth.current_user)):
    await _own(user, cid)
    return await stats(cid, user["tenant_id"])
