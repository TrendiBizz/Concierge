"""What happens after a lead is captured or an appointment changes: owner alerts, texts, reminders, reviews, webhooks."""

import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import casetimeline, enquiry_alerts, events, outbox, sales, scoring, tasks
from .config import get_settings
from .contact import is_email, normalize_phone

log = logging.getLogger("concierge.automation")


def _first_name(name: str) -> str:
    return (name or "").strip().split(" ")[0] or "there"


def fmt_local(tenant: dict, moment: datetime) -> str:
    local = moment.astimezone(ZoneInfo(tenant["timezone"]))
    hour12 = local.hour % 12 or 12
    suffix = "AM" if local.hour < 12 else "PM"
    return f"{local:%A, %B} {local.day} at {hour12}:{local:%M} {suffix} {local:%Z}"


def _score_tag(lead: dict) -> str:
    label = lead.get("score_label")
    return f"[{label.upper()}] " if label in ("hot", "warm") else ""


def _score_lines(lead: dict) -> str:
    if lead.get("score") is None:
        return ""
    why = "; ".join(scoring.reasons_of(lead)) or "-"
    return f"Score: {lead['score']}/100 ({lead.get('score_label')})\nWhy: {why}\n\n"


def _sms_target(tenant: dict, phone: str, consent: bool) -> str | None:
    """A phone number we may text: SMS enabled for the client, visitor consented, number valid."""
    if not (tenant.get("sms_enabled") and consent and phone):
        return None
    return normalize_phone(phone, casetimeline.tenant_country_code(tenant))


async def _owner_alert(tenant: dict, subject: str, body: str, dedupe: str) -> None:
    from . import owner_notifications
    await owner_notifications.queue(tenant, subject, body, dedupe)


async def on_lead_created(tenant: dict, lead: dict, *, message_key: str | None = None) -> None:
    # Scoring reloads the persisted row, which excludes transient ingress flags.
    owner_notice_queued = bool(lead.get("_owner_notice_queued"))
    try:
        lead = await scoring.apply(lead, weights=scoring.weights_for(tenant))
    except Exception:  # scoring must never stop a lead from being handled
        log.exception("lead scoring failed for %s", lead.get("id"))
    try:
        await tasks.create_follow_up(tenant, lead, message_key=message_key)
    except Exception:
        log.exception("follow-up to-do failed for %s", lead.get("id"))
    try:
        from . import case_planner
        note = case_planner.note_for(lead)
        if note:
            await tasks.create(
                tenant["id"], note["title"], notes=note["notes"], source="planner", kind="manual",
                lead_id=lead.get("id"), case_id=lead.get("case_id"),
            )
    except Exception:
        log.exception("case planner failed for %s", lead.get("id"))
    try:
        from . import round_robin
        await round_robin.assign(tenant, lead)
    except Exception:  # assignment must never stop a lead from being handled
        log.exception("round-robin assignment failed for %s", lead.get("id"))
    events.emit(tenant, "lead.created", lead_id=lead["id"], lead=events.lead_view(lead))

    contact = lead["phone"] or lead["email"] or "-"
    if not owner_notice_queued:
        from . import automated_mail
        alert_subject = f"{_score_tag(lead)}New lead for {tenant['name']}: {lead['name'] or contact}"
        alert_body = (
            f"{_score_lines(lead)}Name: {lead['name']}\nPhone: {lead['phone']}\nEmail: {lead['email']}\n"
            f"Channel: {lead['channel']}\nPage: {lead.get('page_url') or '-'}\n\n{lead['message']}\n"
        )
        # Defence in depth: ingest should already have dropped robot mail. If a verification
        # or platform message still became a lead, do not text or email it to the owner.
        if automated_mail.classify(lead.get("email") or "", alert_subject, body=alert_body):
            log.info("suppressed owner alert for automated lead %s", lead.get("id"))
        else:
            await enquiry_alerts.notify(
                tenant, lead["channel"] or "", lead["message"] or "", lead_id=lead["id"],
                contact={"name": lead["name"], "email": lead["email"], "phone": lead["phone"]})

    await lead_followup(tenant, lead)
    from . import workflows
    await workflows.run(tenant, "lead_created", lead)


async def lead_followup(tenant: dict, lead: dict) -> None:
    # Contact consent permits follow-up, but is not a request for an acknowledgement.
    # The explicit request_enquiry_acknowledgement tool queues the visitor's copy.
    return


async def on_appointment_booked(tenant: dict, appt: dict, lead: dict | None) -> None:
    if lead:
        try:
            lead = await scoring.apply(lead, booked=True, weights=scoring.weights_for(tenant))
        except Exception:
            log.exception("lead scoring failed for %s", lead.get("id"))
    if lead:  # a booking is a deal that has reached the 'booked' stage
        try:
            await sales.change_status(lead["id"], "booked")
        except Exception:
            log.exception("could not move lead to booked: %s", lead.get("id"))
    events.emit(
        tenant, "appointment.booked",
        appointment=events.appointment_view(appt, tenant["timezone"]),
        lead=events.lead_view(lead) if lead else None,
    )
    when = fmt_local(tenant, appt["starts_at"])
    await _owner_alert(
        tenant,
        f"New appointment for {tenant['name']}: {appt['name']} - {when}",
        f"{appt['name']} booked {when}.\nPhone: {appt['phone']}\nEmail: {appt['email']}\n"
        f"Notes: {appt['notes']}\n",
        f"appt:{appt['id']}:owner",
    )

    now = datetime.now(timezone.utc)
    sms_to = _sms_target(tenant, appt["phone"], appt["consent_contact"])
    email_to = appt["email"] if appt["consent_contact"] and is_email(appt["email"]) else None
    first = _first_name(appt["name"])
    from . import booking_links
    manage = booking_links.manage_url(tenant["id"], appt["id"])

    # Confirmation + two reminders, on whichever channels we are allowed to use.
    plan = [("confirm", now, f"Hi {first}, you're booked with {tenant['name']} for {when}. Manage or reschedule: {manage}"),
            ("rem24", appt["starts_at"] - timedelta(hours=24), f"Reminder: your appointment with {tenant['name']} is tomorrow, {when}. Manage: {manage}"),
            ("rem2", appt["starts_at"] - timedelta(hours=2), f"Reminder: your appointment with {tenant['name']} is today, {when}.")]
    for tag, send_at, text in plan:
        if tag != "confirm" and send_at <= now:
            continue
        if sms_to:
            await outbox.enqueue(
                tenant["id"], f"appt_{tag}", "sms", sms_to, f"{text} Reply STOP to opt out.",
                send_at=send_at, dedupe_key=f"appt:{appt['id']}:{tag}:sms", appointment_id=appt["id"],
            )
        if email_to:
            await outbox.enqueue(
                tenant["id"], f"appt_{tag}", "email", email_to, text,
                subject=f"Your appointment with {tenant['name']}", send_at=send_at,
                dedupe_key=f"appt:{appt['id']}:{tag}:email", appointment_id=appt["id"],
            )
    from . import workflows
    await workflows.run(tenant, "appointment_booked", appt)


async def on_appointment_status(tenant: dict, appt: dict, status: str) -> None:
    events.emit(tenant, f"appointment.{status}", appointment=events.appointment_view(appt, tenant["timezone"]))

    if status in ("cancelled", "no_show"):
        await outbox.cancel_for_appointment(appt["id"])
        from . import workflows
        await workflows.run(tenant, f"appointment_{status}", appt)   # after the cancel, so its own steps are kept
        return

    if status == "completed":
        from . import workflows
        await workflows.run(tenant, "appointment_completed", appt)

    if status == "completed" and tenant.get("review_url"):
        send_at = datetime.now(timezone.utc) + timedelta(hours=1)
        first = _first_name(appt["name"])
        text = (f"Thanks for visiting {tenant['name']}, {first}! If we did a good job, would you leave a "
                f"quick review? {tenant['review_url']}")
        sms_to = _sms_target(tenant, appt["phone"], appt["consent_contact"])
        if sms_to:
            await outbox.enqueue(
                tenant["id"], "review_request", "sms", sms_to, f"{text} Reply STOP to opt out.",
                send_at=send_at, dedupe_key=f"appt:{appt['id']}:review:sms", appointment_id=appt["id"],
            )
        if appt.get("consent_contact") and is_email(appt["email"]):
            await outbox.enqueue(
                tenant["id"], "review_request", "email", appt["email"], text,
                subject=f"How was your visit to {tenant['name']}?", send_at=send_at,
                dedupe_key=f"appt:{appt['id']}:review:email", appointment_id=appt["id"],
            )
