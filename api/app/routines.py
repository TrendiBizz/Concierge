"""Time-based owner routines.

A routine is a trigger in the business's own timezone plus one action: create a to-do or start a
bounded agent run. The scheduler claims one due row at a time, advances `next_run_at` before running
the action, so a slow action or a restart cannot double-fire the same slot. Quiet hours defer a fire
to the end of the quiet window instead of dropping it.
"""
from __future__ import annotations

import asyncio
import calendar
import json
import logging
import re
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from . import db
from . import undo

log = logging.getLogger("concierge.routines")

KINDS = ("task", "agent_run")
TRIGGERS = ("once", "weekly", "monthly", "interval")
DAYS = tuple(range(1, 8))                    # ISO: 1 = Monday
MAX_NAME = 100
MAX_TEXT = 2000


def parse_hhmm(value) -> tuple[int, int]:
    text = str(value or "").strip().replace(".", ":")
    hour, _, minute = text.partition(":")
    try:
        hour, minute = int(hour), int(minute or 0)
    except ValueError:
        raise ValueError("time must be HH:MM") from None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("time must be HH:MM")
    return hour, minute


def parse_days(value) -> list[int]:
    if value in (None, "", []):
        return list(DAYS)
    items = value if isinstance(value, (list, tuple)) else re.split(r"[^\d]+", str(value))
    days = sorted({int(x) for x in items if str(x).strip().isdigit() and 1 <= int(x) <= 7})
    if not days:
        raise ValueError("days are numbers 1-7, where 1 is Monday")
    return days


def _quiet(value) -> dict:
    q = value or {}
    if not q:
        return {}
    start, end = str(q.get("start") or ""), str(q.get("end") or "")
    parse_hhmm(start); parse_hhmm(end)
    return {"start": start, "end": end}


def _in_quiet(local: datetime, quiet: dict) -> bool:
    if not quiet:
        return False
    sh, sm = parse_hhmm(quiet["start"])
    eh, em = parse_hhmm(quiet["end"])
    minute = local.hour * 60 + local.minute
    start, end = sh * 60 + sm, eh * 60 + em
    if start == end:
        return False
    if start < end:
        return start <= minute < end
    return minute >= start or minute < end


def _after_quiet(local: datetime, quiet: dict) -> datetime:
    """The first moment at or after `local` that is outside the quiet window."""
    if not _in_quiet(local, quiet):
        return local
    eh, em = parse_hhmm(quiet["end"])
    end = local.replace(hour=eh, minute=em, second=0, microsecond=0)
    if end <= local:
        end += timedelta(days=1)
    return end


def next_fire(trigger: dict, tz: ZoneInfo, after: datetime) -> datetime | None:
    """First fire strictly after `after`, returned in UTC. Triggers are wall-clock in `tz`."""
    if not isinstance(trigger, dict):
        raise ValueError("trigger must be an object")
    kind = trigger.get("type")
    if kind not in TRIGGERS:
        raise ValueError("trigger type must be once, weekly, monthly or interval")
    local = after.astimezone(tz)
    if kind == "once":
        raw = str(trigger.get("at") or "").strip()
        if not raw:
            raise ValueError("once needs at")
        try:
            at = datetime.fromisoformat(raw)
        except ValueError:
            raise ValueError("once at must be an ISO date/time") from None
        if at.tzinfo is None:
            at = at.replace(tzinfo=tz)
        return at.astimezone(timezone.utc) if at > after else None
    days = set(parse_days(trigger.get("days")))
    if kind == "weekly":
        hour, minute = parse_hhmm(trigger.get("time"))
        for i in range(8):
            cand = (local + timedelta(days=i)).replace(hour=hour, minute=minute, second=0, microsecond=0)
            if cand > local and cand.isoweekday() in days:
                return cand.astimezone(timezone.utc)
        return None
    if kind == "monthly":
        hour, minute = parse_hhmm(trigger.get("time"))
        want = int(trigger.get("day") or 1)
        if not 1 <= want <= 31:
            raise ValueError("monthly day must be 1-31")
        year, month = local.year, local.month
        for _ in range(14):
            day = min(want, calendar.monthrange(year, month)[1])
            cand = datetime(year, month, day, hour, minute, tzinfo=tz)
            if cand > local:
                return cand.astimezone(timezone.utc)
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        return None
    step = max(5, int(trigger.get("minutes") or 30))
    sh, sm = parse_hhmm(trigger.get("start") or "00:00")
    eh, em = parse_hhmm(trigger.get("end") or "23:59")
    for i in range(8):
        base = (local + timedelta(days=i)).replace(hour=0, minute=0, second=0, microsecond=0)
        if base.isoweekday() not in days:
            continue
        start = base.replace(hour=sh, minute=sm)
        end = base.replace(hour=eh, minute=em)
        cand = start
        if local >= start:
            cand = start + timedelta(minutes=step * (int((local - start).total_seconds() // (step * 60)) + 1))
        if start <= cand <= end and cand > local:
            return cand.astimezone(timezone.utc)
    return None


def clean(tenant_id, body: dict) -> dict:
    """Validate an API body into a storable routine. Raises ValueError with a readable message."""
    name = " ".join(str(body.get("name") or "").split())
    if not name:
        raise ValueError("a routine needs a name")
    if len(name) > MAX_NAME:
        raise ValueError(f"name is too long ({MAX_NAME} characters max)")
    trigger = body.get("trigger")
    if not isinstance(trigger, dict):
        raise ValueError("trigger must be an object")
    action = body.get("action")
    if not isinstance(action, dict):
        raise ValueError("action must be an object")
    kind = action.get("type")
    if kind not in KINDS:
        raise ValueError("action type must be task or agent_run")
    if kind == "task":
        title = " ".join(str(action.get("title") or "").split())
        if not title:
            raise ValueError("a task action needs a title")
        action = {"type": "task", "title": title[:200], "notes": str(action.get("notes") or "")[:MAX_TEXT]}
    else:
        task = " ".join(str(action.get("task") or "").split())
        if not task:
            raise ValueError("an agent_run action needs a task")
        action = {"type": "agent_run", "task": task[:8000],
                  "profile": str(action.get("profile") or "general")[:32],
                  "minutes": max(1, min(30, int(action.get("minutes") or 10))),
                  "rounds": max(1, min(60, int(action.get("rounds") or 20)))}
    return {"name": name, "trigger": trigger, "action": action,
            "quiet": _quiet(body.get("quiet")), "enabled": bool(body.get("enabled", True))}


def _decode(row) -> dict:
    d = dict(row)
    for key in ("trigger", "action", "quiet"):
        if isinstance(d.get(key), str):
            try:
                d[key] = json.loads(d[key])
            except json.JSONDecodeError:
                d[key] = {} if key == "quiet" else None
    return d


async def _tenant_tz(tenant_id) -> tuple[dict, ZoneInfo]:
    tenant = await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", tenant_id)
    if not tenant:
        raise ValueError("business not found")
    try:
        tz = ZoneInfo((tenant["timezone"] or "UTC"))
    except Exception:
        tz = ZoneInfo("UTC")
    return dict(tenant), tz


async def next_for(tenant_id, trigger: dict, quiet: dict, after: datetime | None = None) -> datetime | None:
    _, tz = await _tenant_tz(tenant_id)
    when = next_fire(trigger, tz, after or datetime.now(timezone.utc))
    return _after_quiet(when.astimezone(tz), quiet).astimezone(timezone.utc) if when else None


async def create(tenant_id, body: dict) -> dict:
    data = clean(tenant_id, body)
    when = await next_for(tenant_id, data["trigger"], data["quiet"])
    row = await db.pool().fetchrow(
        "INSERT INTO routines (tenant_id,name,trigger,action,enabled,quiet,next_run_at) "
        "VALUES ($1,$2,$3,$4,$5,$6,$7) RETURNING *",
        tenant_id, data["name"], json.dumps(data["trigger"]), json.dumps(data["action"]),
        data["enabled"], json.dumps(data["quiet"]), when)
    return _decode(row)


async def update(tenant_id, routine_id, body: dict) -> dict | None:
    current = await db.pool().fetchrow("SELECT * FROM routines WHERE id=$1 AND tenant_id=$2", routine_id, tenant_id)
    if not current:
        return None
    current = _decode(current)
    merged = {"name": body.get("name", current["name"]), "trigger": body.get("trigger", current["trigger"]),
              "action": body.get("action", current["action"]), "quiet": body.get("quiet", current["quiet"]),
              "enabled": body.get("enabled", current["enabled"])}
    data = clean(tenant_id, merged)
    when = await next_for(tenant_id, data["trigger"], data["quiet"]) if data["enabled"] else None
    row = await db.pool().fetchrow(
        "UPDATE routines SET name=$2, trigger=$3, action=$4, enabled=$5, quiet=$6, next_run_at=$7, updated_at=now() "
        "WHERE id=$1 AND tenant_id=$8 RETURNING *",
        routine_id, data["name"], json.dumps(data["trigger"]), json.dumps(data["action"]),
        data["enabled"], json.dumps(data["quiet"]), when, tenant_id)
    return _decode(row)


async def list_routines(tenant_id) -> list[dict]:
    rows = await db.pool().fetch("SELECT * FROM routines WHERE tenant_id=$1 ORDER BY created_at DESC", tenant_id)
    return [_decode(r) for r in rows]


async def delete(tenant_id, routine_id) -> bool:
    result = await db.pool().execute("DELETE FROM routines WHERE id=$1 AND tenant_id=$2", routine_id, tenant_id)
    return result.endswith(" 1")


async def _execute(tenant_id, routine: dict) -> str:
    action = routine["action"]
    if action["type"] == "task":
        from . import tasks
        row = await tasks.create(tenant_id, action["title"], action.get("notes") or "", source="routine", kind="manual")
        await undo.push(tenant_id, actor=f"routine:{routine['name']}", label=f"Created to-do: {row['title']}",
                        kind="delete_task", payload={"task_id": row["id"], "title": row["title"]})
        return f"created to-do {row['id']}: {row['title']}"
    from . import agent_runtime
    run = await agent_runtime.create_run(tenant_id, action.get("profile") or "general", action["task"],
                                         minutes=action.get("minutes"), rounds=action.get("rounds"))
    agent_runtime.start(run["id"], tenant_id)
    return f"started agent run {run['id']}"


async def tick(now: datetime | None = None) -> int:
    """Fire every due routine once. Returns how many fired."""
    now = now or datetime.now(timezone.utc)
    rows = await db.pool().fetch(
        "SELECT r.*, t.timezone FROM routines r JOIN tenants t ON t.id=r.tenant_id "
        "WHERE licence_allowed(t,'concierge') AND r.enabled AND r.next_run_at IS NOT NULL AND r.next_run_at <= $1 "
        "ORDER BY r.next_run_at LIMIT 20", now)
    fired = 0
    for row in rows:
        routine = _decode(row)
        tz = ZoneInfo(routine.get("timezone") or "UTC")
        nxt = next_fire(routine["trigger"], tz, now)
        if nxt:
            nxt = _after_quiet(nxt.astimezone(tz), routine.get("quiet") or {}).astimezone(timezone.utc)
        claimed = await db.pool().fetchval(
            "UPDATE routines SET next_run_at=$2, last_run_at=$3, updated_at=now() "
            "WHERE id=$1 AND next_run_at=$4 RETURNING id",
            routine["id"], nxt, now, routine["next_run_at"])
        if not claimed:
            continue
        try:
            summary = await _execute(routine["tenant_id"], routine)
            await db.pool().execute("UPDATE routines SET last_result=$2, last_error='' WHERE id=$1",
                                    routine["id"], summary[:1000])
        except Exception as e:
            log.warning("Routine %s failed: %s", routine["id"], e)
            await db.pool().execute("UPDATE routines SET last_error=$2 WHERE id=$1", routine["id"], str(e)[:1000])
        fired += 1
    return fired


async def run_forever(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await tick()
        except Exception:
            log.warning("Routine scheduler tick failed; retrying")
        try:
            await asyncio.wait_for(stop.wait(), timeout=30)
        except asyncio.TimeoutError:
            pass
