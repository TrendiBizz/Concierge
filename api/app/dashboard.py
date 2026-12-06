"""One-call business dashboard, modelled on GoHighLevel's default widget set (research 2026-12-04).

Opportunity status and value, won/lost with lost reasons, conversion rate, stage distribution, lead
source, average sales duration, appointments by status with no-show rate, calls with missed-call
text-back, unanswered conversations, tasks, revenue trend, invoices and reviews. Every figure is
a count or sum over real rows for the period, with the previous period for a trend badge.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import db

STAGES = ("new", "contacted", "booked", "won", "lost")


def _rate(a: int, b: int) -> float:
    return round(100 * a / b, 1) if b else 0.0


async def _headline(tenant_id, s, e) -> dict:
    """The comparison figures for one window [s, e): the same definitions as the main view."""
    f1 = db.pool().fetchrow
    leads = await f1(
        "SELECT count(*) n, count(*) FILTER (WHERE status='won') won, count(*) FILTER (WHERE status='lost') lost, "
        "COALESCE(sum(value_cents) FILTER (WHERE status='won'),0) won_v FROM leads WHERE tenant_id=$1 AND created_at>=$2 AND created_at<$3",
        tenant_id, s, e)
    calls = await db.pool().fetchval(
        "SELECT count(*) FROM phone_calls WHERE tenant_id=$1 AND status='completed' AND started_at>=$2 AND started_at<$3", tenant_id, s, e)
    appts = await db.pool().fetchval(
        "SELECT count(*) FROM appointments WHERE tenant_id=$1 AND status='completed' AND starts_at>=$2 AND starts_at<$3", tenant_id, s, e)
    inv = await f1("SELECT COALESCE(sum(total_cents),0) t FROM invoices WHERE tenant_id=$1 AND created_at>=$2 AND created_at<$3", tenant_id, s, e)
    paid = await db.pool().fetchval(
        "SELECT COALESCE(sum(amount_cents),0) FROM invoice_payments WHERE tenant_id=$1 AND status='paid' AND paid_at>=$2 AND paid_at<$3", tenant_id, s, e)
    return {"enquiries": int(leads["n"]), "won": int(leads["won"]), "lost": int(leads["lost"]), "won_value_cents": int(leads["won_v"]),
            "conversion_rate": _rate(int(leads["won"]), int(leads["won"]) + int(leads["lost"])), "calls_answered": int(calls),
            "appointments_completed": int(appts), "invoiced_cents": int(inv["t"]), "paid_cents": int(paid)}


async def build(tenant_id, days: int = 30, start=None, end=None, compare: str = "previous") -> dict:
    """`start`/`end` (datetimes) give a custom range; otherwise the last `days`. `compare` is the window the
    trend is measured against: the equal-length period just before ("previous") or the same dates a year ago ("year")."""
    now = datetime.now(timezone.utc)
    custom = start is not None and end is not None
    if custom:
        if end <= start:
            raise ValueError("The end date must be after the start date")
        if end - start > timedelta(days=366):
            raise ValueError("Pick a range of a year or less")
        days = max(1, round((end - start).total_seconds() / 86400))
    else:
        days = min(max(int(days), 1), 365)
        start, end = now - timedelta(days=days), now
    appt_end = end if custom else now + timedelta(days=366)    # "last N days" still counts bookings still to come
    if compare == "year":
        prev_start, prev_end = start - timedelta(days=365), end - timedelta(days=365)
    else:
        prev_start, prev_end = start - (end - start), start
    cmp_now = await _headline(tenant_id, prev_start, prev_end)
    cur_head = await _headline(tenant_id, start, end)
    q = db.pool().fetch
    f1 = db.pool().fetchrow
    stages = {r["status"]: r for r in await q(
        "SELECT status, count(*) n, COALESCE(sum(value_cents),0) v FROM leads WHERE tenant_id=$1 AND created_at>=$2 AND created_at<$3 GROUP BY status",
        tenant_id, start, end)}
    prev = await f1(
        "SELECT count(*) n, COALESCE(sum(value_cents) FILTER (WHERE status='won'),0) won_v FROM leads "
        "WHERE tenant_id=$1 AND created_at>=$2 AND created_at<$3", tenant_id, prev_start, prev_end)
    cur_n = sum(int(r["n"]) for r in stages.values())
    pick = lambda s, k: int(stages[s][k]) if s in stages else 0
    won_n, lost_n = pick("won", "n"), pick("lost", "n")
    open_n = sum(pick(s, "n") for s in ("new", "contacted", "booked"))
    open_v = sum(pick(s, "v") for s in ("new", "contacted", "booked"))
    lost_reasons = [dict(r) for r in await q(
        "SELECT COALESCE(NULLIF(lost_reason,''),'No reason given') reason, count(*) n FROM leads "
        "WHERE tenant_id=$1 AND status='lost' AND created_at>=$2 AND created_at<$3 GROUP BY 1 ORDER BY 2 DESC", tenant_id, start, end)]
    sources = [dict(r) for r in await q(
        "SELECT channel, count(*) n, count(*) FILTER (WHERE status='won') won FROM leads WHERE tenant_id=$1 AND created_at>=$2 AND created_at<$3 "
        "GROUP BY channel ORDER BY n DESC", tenant_id, start, end)]
    sales_days = await db.pool().fetchval(
        "SELECT COALESCE(round(avg(extract(epoch FROM (won_at-created_at))/86400)::numeric,1),0) FROM leads "
        "WHERE tenant_id=$1 AND status='won' AND created_at>=$2 AND created_at<$3 AND won_at IS NOT NULL", tenant_id, start, end)
    appts = {r["status"]: int(r["n"]) for r in await q(
        "SELECT status, count(*) n FROM appointments WHERE tenant_id=$1 AND starts_at>=$2 AND starts_at<$3 GROUP BY status", tenant_id, start, appt_end)}
    upcoming = await db.pool().fetchval(
        "SELECT count(*) FROM appointments WHERE tenant_id=$1 AND status='booked' AND starts_at>=$2 AND starts_at<$3",
        tenant_id, now, now + timedelta(days=7))
    calls = await f1(
        "SELECT count(*) FILTER (WHERE status='completed') answered, count(*) FILTER (WHERE status IN ('no-answer','missed','busy')) missed, "
        "COALESCE(round(avg(extract(epoch FROM (ended_at-started_at))/60) FILTER (WHERE status='completed')::numeric,1),0) avg_min "
        "FROM phone_calls WHERE tenant_id=$1 AND started_at>=$2 AND started_at<$3", tenant_id, start, end)
    texted_back = await db.pool().fetchval(
        "SELECT count(*) FROM missed_call_recoveries WHERE tenant_id=$1 AND created_at>=$2 AND created_at<$3 AND status='sent'", tenant_id, start, end)
    unanswered = await db.pool().fetchval(
        "SELECT count(*) FROM case_events WHERE tenant_id=$1 AND direction='inbound' AND answered_at IS NULL", tenant_id)
    tasks = await f1(
        "SELECT count(*) FILTER (WHERE status='open') open, count(*) FILTER (WHERE status='open' AND due_at<now()) overdue "
        "FROM tasks WHERE tenant_id=$1", tenant_id)
    inv = await f1(
        "SELECT count(*) sent, COALESCE(sum(total_cents),0) invoiced, "
        "COALESCE(sum(total_cents) FILTER (WHERE EXISTS (SELECT 1 FROM invoice_payments p WHERE p.invoice_id=invoices.id AND p.status='paid')),0) paid, "
        "count(*) FILTER (WHERE due_on<current_date AND NOT EXISTS (SELECT 1 FROM invoice_payments p WHERE p.invoice_id=invoices.id AND p.status='paid')) overdue "
        "FROM invoices WHERE tenant_id=$1 AND created_at>=$2 AND created_at<$3", tenant_id, start, end)
    trend = [dict(r) for r in await q(
        "SELECT to_char(date_trunc('week', paid_at),'DD Mon') week, sum(amount_cents) cents FROM invoice_payments "
        "WHERE tenant_id=$1 AND status='paid' AND paid_at>=$2 AND paid_at<$3 GROUP BY date_trunc('week', paid_at) ORDER BY date_trunc('week', paid_at)",
        tenant_id, max(start, end - timedelta(weeks=8)), end)]
    rev = await f1("SELECT count(*) n, COALESCE(round(avg(rating)::numeric,1),0) avg, "
                   "count(*) FILTER (WHERE reply_status='pending') awaiting FROM gbp_reviews WHERE tenant_id=$1", tenant_id)
    csat = await db.pool().fetchval(
        "SELECT COALESCE(round(avg(rating)::numeric,1),0) FROM csat_responses WHERE tenant_id=$1 AND created_at>=$2 AND created_at<$3", tenant_id, start, end)
    counted = appts.get("completed", 0) + appts.get("no_show", 0)
    return {
        "days": days,
        "range": {"from": start.isoformat(), "to": end.isoformat(), "compare": compare,
                  "compare_from": prev_start.isoformat(), "compare_to": prev_end.isoformat()},
        "current": cur_head, "previous": cmp_now,
        "opportunities": {
            "total": cur_n, "previous_total": int(prev["n"]), "open": open_n, "open_value_cents": open_v,
            "won": won_n, "won_value_cents": pick("won", "v"), "previous_won_value_cents": int(prev["won_v"]),
            "lost": lost_n, "lost_value_cents": pick("lost", "v"), "conversion_rate": _rate(won_n, won_n + lost_n),
            "avg_sales_days": float(sales_days or 0),
            "stages": [{"stage": s, "count": pick(s, "n"), "value_cents": pick(s, "v")} for s in STAGES],
            "lost_reasons": lost_reasons, "sources": sources,
        },
        "appointments": {"by_status": appts, "upcoming_7d": int(upcoming), "no_show_rate": _rate(appts.get("no_show", 0), counted)},
        "calls": {"answered": int(calls["answered"]), "missed": int(calls["missed"]), "avg_minutes": float(calls["avg_min"] or 0),
                  "texted_back": int(texted_back)},
        "conversations": {"unanswered": int(unanswered)},
        "tasks": {"open": int(tasks["open"]), "overdue": int(tasks["overdue"])},
        "money": {"invoiced_cents": int(inv["invoiced"]), "paid_cents": int(inv["paid"]), "invoices": int(inv["sent"]),
                  "overdue_invoices": int(inv["overdue"]), "trend": trend},
        "reputation": {"reviews": int(rev["n"]), "avg_rating": float(rev["avg"]), "awaiting_reply": int(rev["awaiting"]),
                       "csat": float(csat or 0)},
    }


# ---- owner-configurable layout ------------------------------------------------------------------
WIDGETS = (
    ("enquiries", "New enquiries", "tile"), ("open_pipeline", "Open pipeline", "tile"), ("won", "Won", "tile"), ("lost", "Lost", "tile"),
    ("conversion", "Conversion rate", "tile"), ("unanswered", "Unanswered messages", "tile"), ("booked_7d", "Booked next 7 days", "tile"),
    ("calls", "Calls answered", "tile"), ("todos", "Open to-dos", "tile"), ("invoices_paid", "Invoices paid", "tile"),
    ("google_rating", "Google rating", "tile"), ("csat", "Customer satisfaction", "tile"),
    ("chart_stages", "Pipeline by stage", "chart"), ("chart_appointments", "Appointments by status", "chart"),
    ("chart_sources", "Lead source and wins", "chart"), ("chart_payments", "Payments received by week", "chart"),
    ("lost_reasons", "Why deals were lost", "chart"),
)
WIDGET_IDS = tuple(w[0] for w in WIDGETS)


def default_layout() -> list[dict]:
    return [{"id": i, "visible": True} for i in WIDGET_IDS]


def normalise_layout(items) -> list[dict]:
    """Known ids only, first occurrence wins, any widget the owner has not mentioned is appended visible
    (so a widget we add later shows up instead of being lost)."""
    seen, out = set(), []
    for it in items or []:
        wid = str(it.get("id", "")) if isinstance(it, dict) else ""
        if wid in WIDGET_IDS and wid not in seen:
            seen.add(wid)
            out.append({"id": wid, "visible": bool(it.get("visible", True))})
    out += [{"id": i, "visible": True} for i in WIDGET_IDS if i not in seen]
    return out


async def get_layout(tenant_id) -> list[dict]:
    import json
    raw = await db.pool().fetchval("SELECT widgets FROM dashboard_layouts WHERE tenant_id=$1", tenant_id)
    if raw is None:
        return default_layout()
    return normalise_layout(json.loads(raw) if isinstance(raw, str) else raw)


async def save_layout(tenant_id, items) -> list[dict]:
    import json
    bad = [i for i in items if not isinstance(i, dict) or str(i.get("id", "")) not in WIDGET_IDS]
    if bad:
        raise ValueError("Unknown widget")
    layout = normalise_layout(items)
    if not any(w["visible"] for w in layout):
        raise ValueError("Keep at least one widget showing")
    await db.pool().execute(
        "INSERT INTO dashboard_layouts(tenant_id,widgets) VALUES($1,$2::jsonb) "
        "ON CONFLICT (tenant_id) DO UPDATE SET widgets=EXCLUDED.widgets, updated_at=now()", tenant_id, json.dumps(layout))
    return layout
