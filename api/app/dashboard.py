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


async def build(tenant_id, days: int = 30) -> dict:
    days = min(max(int(days), 1), 365)
    now = datetime.now(timezone.utc)
    start, prev_start = now - timedelta(days=days), now - timedelta(days=2 * days)
    q = db.pool().fetch
    f1 = db.pool().fetchrow
    stages = {r["status"]: r for r in await q(
        "SELECT status, count(*) n, COALESCE(sum(value_cents),0) v FROM leads WHERE tenant_id=$1 AND created_at>=$2 GROUP BY status",
        tenant_id, start)}
    prev = await f1(
        "SELECT count(*) n, COALESCE(sum(value_cents) FILTER (WHERE status='won'),0) won_v FROM leads "
        "WHERE tenant_id=$1 AND created_at>=$2 AND created_at<$3", tenant_id, prev_start, start)
    cur_n = sum(int(r["n"]) for r in stages.values())
    pick = lambda s, k: int(stages[s][k]) if s in stages else 0
    won_n, lost_n = pick("won", "n"), pick("lost", "n")
    open_n = sum(pick(s, "n") for s in ("new", "contacted", "booked"))
    open_v = sum(pick(s, "v") for s in ("new", "contacted", "booked"))
    lost_reasons = [dict(r) for r in await q(
        "SELECT COALESCE(NULLIF(lost_reason,''),'No reason given') reason, count(*) n FROM leads "
        "WHERE tenant_id=$1 AND status='lost' AND created_at>=$2 GROUP BY 1 ORDER BY 2 DESC", tenant_id, start)]
    sources = [dict(r) for r in await q(
        "SELECT channel, count(*) n, count(*) FILTER (WHERE status='won') won FROM leads WHERE tenant_id=$1 AND created_at>=$2 "
        "GROUP BY channel ORDER BY n DESC", tenant_id, start)]
    sales_days = await db.pool().fetchval(
        "SELECT COALESCE(round(avg(extract(epoch FROM (won_at-created_at))/86400)::numeric,1),0) FROM leads "
        "WHERE tenant_id=$1 AND status='won' AND created_at>=$2 AND won_at IS NOT NULL", tenant_id, start)
    appts = {r["status"]: int(r["n"]) for r in await q(
        "SELECT status, count(*) n FROM appointments WHERE tenant_id=$1 AND starts_at>=$2 GROUP BY status", tenant_id, start)}
    upcoming = await db.pool().fetchval(
        "SELECT count(*) FROM appointments WHERE tenant_id=$1 AND status='booked' AND starts_at>=$2 AND starts_at<$3",
        tenant_id, now, now + timedelta(days=7))
    calls = await f1(
        "SELECT count(*) FILTER (WHERE status='completed') answered, count(*) FILTER (WHERE status IN ('no-answer','missed','busy')) missed, "
        "COALESCE(round(avg(extract(epoch FROM (ended_at-started_at))/60) FILTER (WHERE status='completed')::numeric,1),0) avg_min "
        "FROM phone_calls WHERE tenant_id=$1 AND started_at>=$2", tenant_id, start)
    texted_back = await db.pool().fetchval(
        "SELECT count(*) FROM missed_call_recoveries WHERE tenant_id=$1 AND created_at>=$2 AND status='sent'", tenant_id, start)
    unanswered = await db.pool().fetchval(
        "SELECT count(*) FROM case_events WHERE tenant_id=$1 AND direction='inbound' AND answered_at IS NULL", tenant_id)
    tasks = await f1(
        "SELECT count(*) FILTER (WHERE status='open') open, count(*) FILTER (WHERE status='open' AND due_at<now()) overdue "
        "FROM tasks WHERE tenant_id=$1", tenant_id)
    inv = await f1(
        "SELECT count(*) sent, COALESCE(sum(total_cents),0) invoiced, "
        "COALESCE(sum(total_cents) FILTER (WHERE EXISTS (SELECT 1 FROM invoice_payments p WHERE p.invoice_id=invoices.id AND p.status='paid')),0) paid, "
        "count(*) FILTER (WHERE due_on<current_date AND NOT EXISTS (SELECT 1 FROM invoice_payments p WHERE p.invoice_id=invoices.id AND p.status='paid')) overdue "
        "FROM invoices WHERE tenant_id=$1 AND created_at>=$2", tenant_id, start)
    trend = [dict(r) for r in await q(
        "SELECT to_char(date_trunc('week', paid_at),'DD Mon') week, sum(amount_cents) cents FROM invoice_payments "
        "WHERE tenant_id=$1 AND status='paid' AND paid_at>=$2 GROUP BY date_trunc('week', paid_at) ORDER BY date_trunc('week', paid_at)",
        tenant_id, now - timedelta(weeks=8))]
    rev = await f1("SELECT count(*) n, COALESCE(round(avg(rating)::numeric,1),0) avg, "
                   "count(*) FILTER (WHERE reply_status='pending') awaiting FROM gbp_reviews WHERE tenant_id=$1", tenant_id)
    csat = await db.pool().fetchval(
        "SELECT COALESCE(round(avg(rating)::numeric,1),0) FROM csat_responses WHERE tenant_id=$1 AND created_at>=$2", tenant_id, start)
    counted = appts.get("completed", 0) + appts.get("no_show", 0)
    return {
        "days": days,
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
