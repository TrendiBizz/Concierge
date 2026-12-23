"""Durable CRM capture at authenticated channel ingress, independent of AI replies."""
import hashlib
import json

from . import automation, casetimeline, db, email_signature, identity, enquiry_alerts, intent, scoring, tasks


async def capture(tenant: dict, channel: str, source: str, message: str, *,
                  conversation_id=None, email: str = "", phone: str = "",
                  name: str = "", company: str = "",
                  consent_contact: bool = False, automated: bool = False,
                  page_url: str | None = None, utm: dict | None = None,
                  hold_seconds: float | None = None, alert_prefer: str | None = None,
                  alert_push: bool | None = None) -> dict:
    if channel not in ("email", "sms", "phone", "chat", "form") or not source:
        raise ValueError("Authenticated channel event required")

    if "licence_mode" in tenant:
        from . import licensing
        await licensing.require(tenant["id"], {"chat": "concierge", "phone": "voice", "form": "crm"}.get(channel, channel))
    # Whatever the person plainly told us is captured, on every channel. A chat visitor who writes
    # "it's Sarah from Acme, call me on 021 555 1234" used to leave no name, no company and no
    # number, even though all three were right there in the message.
    if not (name and email and phone and company):
        # Numbers are only taken from a short message or a chat/text. A long email thread may quote
        # someone else's number further down, and attaching that to this customer would be wrong.
        allow_phone = channel in ("chat", "sms") or len(message) < 600
        found = identity.extract_details(
            message, casetimeline.tenant_country_code(tenant), allow_phone=allow_phone)
        name = name or found["name"]
        email = email or found["email"]
        phone = phone or found["phone"]
        company = company or found["company"]

    # An email that closes with a signature still names the person even when nobody said "my name is".
    # This belongs in the shared funnel, not only in the inbound-email handler: any path that lands an
    # email body must capture the name and company written in it.
    if channel == "email" and not (name and phone):
        signature = email_signature.parse_signature(message)
        name = name or signature["name"]
        company = company or signature["company"]
        phone = phone or signature["phone"]
    if phone:
        from .contact import normalize_phone
        phone = normalize_phone(phone, casetimeline.tenant_country_code(tenant)) or phone
    key = hashlib.sha256(source.encode()).hexdigest()

    # Resolve the customer's unified case BEFORE the capture transaction, so a customer who has
    # already written on another channel is recognised as the same person. A case is a customer,
    # not a conversation: this is what stops email/SMS/call from becoming three unrelated records.
    # Reconcile, not merely ensure: if this customer already exists under their OTHER identifier
    # (an email case from last week, a phone case from a call), the two are merged rather than
    # leaving the owner with the same person recorded twice.
    case = await casetimeline.reconcile(
        tenant["id"], phone=phone, email=email, name=name, company=company,
        default_cc=casetimeline.tenant_country_code(tenant),
        # The channel that carried the identifier is the source: an email case is captured from
        # email, a call from caller ID. This is what lets the owner tell an auto-captured address
        # from one they typed in themselves.
        source=channel,
    )
    case_id = case["id"] if case else None

    async with db.pool().acquire() as conn:
        async with conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1,0))",
                               f"enquiry:{tenant['id']}:{channel}:{key}")
            row = await conn.fetchrow(
                "SELECT * FROM leads WHERE tenant_id=$1 AND channel=$2 AND source_key=$3",
                tenant["id"], channel, key)
            created = row is None
            enriched = False
            if created:
                row = await conn.fetchrow(
                    "INSERT INTO leads(tenant_id,conversation_id,email,phone,name,company,message,channel,source_key,consent_contact,case_id,page_url,utm) "
                    "VALUES($1,$2,$3,$4,$10,$11,$5,$6,$7,$8,$9,$12,$13::jsonb) RETURNING *",
                    tenant["id"], conversation_id, email[:200], phone[:40], message[:1000],
                    channel, key, consent_contact, case_id, name[:120], company[:120],
                    page_url, json.dumps(utm or {}))
            elif conversation_id or message or email or phone or name or company:
                had_contact = bool((row["email"] or "") or (row["phone"] or "") or (row["name"] or ""))
                row = await conn.fetchrow(
                    "UPDATE leads SET conversation_id=COALESCE(conversation_id,$2), "
                    "message=CASE WHEN $3<>'' THEN $3 ELSE message END, "
                    "case_id=COALESCE(case_id,$4), "
                    "name=CASE WHEN $5<>'' THEN $5 ELSE name END, "
                    "company=CASE WHEN $6<>'' THEN $6 ELSE company END, "
                    "email=CASE WHEN $7<>'' AND email='' THEN $7 ELSE email END, "
                    "phone=CASE WHEN $8<>'' AND phone='' THEN $8 ELSE phone END, "
                    "consent_contact=consent_contact OR $9, "
                    "page_url=COALESCE(NULLIF(page_url,''), $10), "
                    "updated_at=now() "
                    "WHERE id=$1 RETURNING *", row["id"], conversation_id, message[:1000], case_id,
                    name[:120], company[:120], email[:200], phone[:40], consent_contact, page_url)
                enriched = (not had_contact) and bool((row["email"] or "") or (row["phone"] or "") or (row["name"] or ""))
            original_key = hashlib.sha256((source + '\0' + message).encode()).hexdigest()
            await conn.execute(
                'INSERT INTO enquiry_sources(tenant_id,channel,source_key,lead_id,original_text) VALUES($1,$2,$3,$4,$5) ON CONFLICT DO NOTHING',
                tenant['id'], channel, original_key, row['id'], message[:30000])
            # ONE alert per enquiry, worded for the channel it came in on (robot/vendor mail: none).
            # A phone call's start alert has no words in it. Hold it so the end-of-call message
            # joins it: one alert per call (a call that never leaves a message still goes out).
            effective_hold = hold_seconds if hold_seconds is not None else (630 if channel == 'phone' else None)
            await enquiry_alerts.notify(
                tenant, channel, message[:30000], lead_id=row['id'], conversation_id=conversation_id,
                contact={'name': name, 'email': email, 'phone': phone}, automated=automated,
                connection=conn, hold_seconds=effective_hold, prefer=alert_prefer, push=alert_push)

    # Record the message on the unified timeline. Idempotent on (tenant, channel, source_key), so a
    # retried provider webhook collapses instead of duplicating the customer's history.
    if case_id:
        await casetimeline.record(
            tenant["id"], case_key=case["case_key"], channel=channel, direction="inbound",
            source_key=original_key, body=message,
        )

    lead = dict(row)
    # What they asked for (callback, text or email back, complaint) becomes data and owner work, on every channel.
    await intent.apply(tenant, lead, text=message)
    message_key = f"{channel}:{original_key}"
    if created:
        from . import portability  # lazy: portability imports casetimeline, which imports us indirectly
        await portability.emit(tenant["id"], "customer.enquiry", {
            "lead_id": str(lead["id"]), "channel": channel, "name": name, "company": company,
            "phone": phone, "email": email, "message": message[:1000],
            "case_key": case["case_key"] if case_id else ""})
        await automation.on_lead_created(
            tenant, {**lead, "_owner_notice_queued": True}, message_key=message_key)
    else:
        if enriched:
            try:
                lead = await scoring.apply(lead, weights=scoring.weights_for(tenant))
            except Exception:
                pass
        # A second message on the same conversation is fresh work, while a replay is not.
        await tasks.create_follow_up(tenant, lead, message_key=message_key)
    return lead
