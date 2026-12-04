"""Recurring social posts. A series turns each due date into ONE draft; the owner still approves it, so nothing is ever auto-published.

At-most-once: the date moves in the same transaction that picks the row, then the draft is created. A crash in between
skips one post, never duplicates one. A missed stretch makes one draft, not a burst.
"""
import json
import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import db, owner_auth, social_bridge
from ..invoices import advance
from . import store

log = logging.getLogger(__name__)
router = APIRouter(prefix="/owner/social/series", tags=["social"])
EVERY = ("weekly", "fortnightly", "monthly", "quarterly", "yearly")


class SeriesIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    account_ids: list[str] = Field(min_length=1, max_length=10)
    every: str
    link: str = Field(default="", max_length=2048)
    hashtags: str = Field(default="", max_length=500)
    start_on: date | None = None
    max_runs: int | None = Field(default=None, ge=1, le=120)


@router.get("")
async def list_series(user: dict = Depends(owner_auth.current_user)):
    slug = await social_bridge.ensure_tenant(user)
    rows = await db.pool().fetch(
        "SELECT id::text, content, every, next_on, runs, max_runs, active, account_ids FROM social_series "
        "WHERE customer_slug=$1 ORDER BY created_at DESC", slug)
    return {"series": [{**dict(r), "next_on": str(r["next_on"]),
                        "account_ids": json.loads(r["account_ids"]) if isinstance(r["account_ids"], str) else r["account_ids"]} for r in rows]}


@router.post("")
async def create_series(body: SeriesIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if body.every not in EVERY:
        raise HTTPException(400, "every must be one of: " + ", ".join(EVERY))
    start = body.start_on or advance(date.today(), body.every)
    if start < date.today():
        raise HTTPException(400, "Start date cannot be in the past")
    slug = await social_bridge.ensure_tenant(user)
    ok = await db.pool().fetchval(
        "SELECT count(*) FROM social_accounts WHERE customer_slug=$1 AND id = ANY($2::text[]) AND disconnected_at IS NULL",
        slug, body.account_ids)
    if ok != len(set(body.account_ids)):
        raise HTTPException(400, "One or more selected social accounts are not connected to this business")
    sid = await db.pool().fetchval(
        "INSERT INTO social_series(customer_slug,content,link,hashtags,account_ids,every,next_on,max_runs) "
        "VALUES($1,$2,$3,$4,$5::jsonb,$6,$7,$8) RETURNING id::text",
        slug, body.content.strip(), body.link.strip(), body.hashtags.strip(), json.dumps(body.account_ids),
        body.every, start, body.max_runs)
    return {"id": sid, "next_on": str(start)}


@router.put("/{sid}/active")
async def set_active(sid: str, active: bool, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    slug = await social_bridge.ensure_tenant(user)
    try:
        row = await db.pool().fetchval("UPDATE social_series SET active=$3 WHERE id=$1::uuid AND customer_slug=$2 RETURNING 1", sid, slug, active)
    except Exception:
        row = None
    if not row:
        raise HTTPException(404, "Series not found")
    return {"ok": True}


@router.delete("/{sid}")
async def delete_series(sid: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    slug = await social_bridge.ensure_tenant(user)
    try:
        row = await db.pool().fetchval("DELETE FROM social_series WHERE id=$1::uuid AND customer_slug=$2 RETURNING 1", sid, slug)
    except Exception:
        row = None
    if not row:
        raise HTTPException(404, "Series not found")
    return {"ok": True}


async def run_due_series(today: date | None = None) -> int:
    """Make one draft per due series and move its date. Returns drafts made."""
    today = today or date.today()
    picked = []
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            for s in await conn.fetch("SELECT * FROM social_series WHERE active AND next_on <= $1 FOR UPDATE SKIP LOCKED", today):
                runs = s["runs"] + 1
                done = s["max_runs"] is not None and runs >= s["max_runs"]
                nxt = advance(s["next_on"], s["every"])
                while nxt <= today:
                    nxt = advance(nxt, s["every"])
                await conn.execute("UPDATE social_series SET runs=$2, next_on=$3, active=$4 WHERE id=$1", s["id"], runs, nxt, not done)
                picked.append(s)
    made = 0
    for s in picked:
        ids = json.loads(s["account_ids"]) if isinstance(s["account_ids"], str) else s["account_ids"]
        try:
            await store.create_draft(s["customer_slug"], content=s["content"], account_ids=ids, link=s["link"], hashtags=s["hashtags"],
                                     options={"series_id": str(s["id"])})
            made += 1
        except Exception as exc:  # e.g. an account was disconnected: record it, keep the series
            log.warning("recurring social draft failed for series %s: %s", s["id"], exc)
            await store.record_event(s["customer_slug"], None, "series.draft_failed", f"series={s['id']} {str(exc)[:200]}")
    return made
