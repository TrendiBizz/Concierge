#!/usr/bin/env python3
"""Copy the trendi-nz page posts onto page 147051434.

The source content is captured in `marketing/linkedin/trendi-nz-posts.json` from the public
trendi-nz page (10 posts, text only; the cards carried no media beyond the page logo).

The merge deletes the old page's posts, so this must run before LinkedIn completes the merge.
Dry-run is the default: it prints exactly what would be created and touches nothing. Nothing is
published unless `--schedule --yes` is passed, and even then the posts go through the app's
submit -> approval -> scheduler path, spaced by `--interval-hours`.

Run inside the API container (after the organisation page is connected):

    podman cp marketing/linkedin/trendi-nz-posts.json trendi-api-1:/tmp/
    podman cp scripts/social/repost-linkedin-posts.py trendi-api-1:/tmp/
    podman exec trendi-api-1 python3 /tmp/repost-linkedin-posts.py \
        --json /tmp/trendi-nz-posts.json --dry-run

Then `--create-drafts` and review in Studio, or `--schedule --start ... --yes` to approve and
queue them. A dry run is free and safe; scheduling is a public side effect.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import sys
from pathlib import Path

CUSTOMER = "trendi-support"
PAGE = "urn:li:organization:147051434"
DEFAULT_JSON = Path(__file__).resolve().parents[2] / "marketing/linkedin/trendi-nz-posts.json"


def load_posts(path: Path) -> list[dict]:
    posts = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(posts, list) or not posts:
        raise SystemExit(f"no posts in {path}")
    seen = set()
    for index, post in enumerate(posts, 1):
        text = (post.get("text") or "").strip()
        if not text:
            raise SystemExit(f"post {index} has no text")
        if len(text) > 10000:
            raise SystemExit(f"post {index} is {len(text)} chars; the app limit is 10000")
        if text in seen:
            raise SystemExit(f"post {index} duplicates an earlier post; dedupe before migrating")
        seen.add(text)
        post["text"] = text
    return posts


def preview(posts: list[dict]) -> None:
    print(f"{len(posts)} posts from trendi-nz; nothing will be published by this mode.\n")
    for index, post in enumerate(posts, 1):
        published = (post.get("published_at") or "")[:10]
        first = post["text"].splitlines()[0][:90]
        print(f"{index:2}. {published}  {len(post['text']):4} chars  {first}")
        print(f"    {post.get('url', '')}")


async def create(posts: list[dict], *, schedule: bool, start: dt.datetime,
                 interval_hours: float, label_original_date: bool) -> int:
    sys.path.insert(0, os.environ.get("APP_ROOT", "/srv"))
    from app import db
    from app.social import store

    await db.init()
    try:
        account = await db.pool().fetchrow(
            """SELECT id FROM social_accounts
               WHERE customer_slug=$1 AND network='linkedin_organization'
                 AND external_id=$2 AND disconnected_at IS NULL AND NOT needs_reauth""",
            CUSTOMER, PAGE,
        )
        if not account:
            raise SystemExit(
                "The LinkedIn company page is not connected. Connect it in Studio -> Social "
                "accounts and drafts -> Connect LinkedIn company Pages, then re-run."
            )
        account_id = account["id"]
        failures = 0
        for index, post in enumerate(posts, 1):
            text = post["text"]
            if label_original_date:
                stamp = (post.get("published_at") or "")[:10]
                text = f"Originally published {stamp}.\n\n{text}"
            try:
                draft = await store.create_draft(
                    CUSTOMER, content=text, account_ids=[account_id])
                status = draft.get("status", "draft")
                if schedule:
                    await store.submit_draft(CUSTOMER, draft["id"])
                    when = start + dt.timedelta(hours=interval_hours * (index - 1))
                    approval = await store.request_approval(
                        CUSTOMER, draft["id"], int(when.timestamp()))
                    await store.decide_approval(CUSTOMER, approval["token"], True)
                    status = "scheduled"
                print(f"{index:2}. {status:12} {draft['id']}  {text.splitlines()[0][:70]}")
            except Exception as error:  # noqa: BLE001 - report every post, keep going
                failures += 1
                print(f"{index:2}. FAILED       {type(error).__name__}: {error}", file=sys.stderr)
        return failures
    finally:
        await db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--create-drafts", action="store_true",
                        help="create drafts for the connected company page")
    parser.add_argument("--schedule", action="store_true",
                        help="also submit, approve and schedule (needs --yes)")
    parser.add_argument("--yes", action="store_true", help="confirm the public side effect")
    parser.add_argument("--start", default="",
                        help="first scheduled time, ISO 8601 (default: tomorrow 09:00 UTC)")
    parser.add_argument("--interval-hours", type=float, default=24.0,
                        help="gap between posts when scheduling (default 24)")
    parser.add_argument("--label-original-date", action="store_true",
                        help="prefix each post with 'Originally published YYYY-MM-DD.'")
    args = parser.parse_args()

    posts = load_posts(args.json)
    if args.schedule and not args.yes:
        print("Refusing to schedule without --yes: this publishes to the live page.", file=sys.stderr)
        return 2
    if not args.create_drafts and not args.schedule:
        preview(posts)
        return 0
    start = (dt.datetime.fromisoformat(args.start.replace("Z", "+00:00"))
             if args.start else
             dt.datetime.now(dt.timezone.utc).replace(hour=9, minute=0, second=0, microsecond=0)
             + dt.timedelta(days=1))
    if start.tzinfo is None:
        start = start.replace(tzinfo=dt.timezone.utc)
    failures = asyncio.run(create(
        posts, schedule=args.schedule, start=start,
        interval_hours=args.interval_hours, label_original_date=args.label_original_date))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
