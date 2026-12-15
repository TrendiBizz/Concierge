CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS tenants (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    slug              text UNIQUE NOT NULL,
    name              text NOT NULL,
    public_key        text UNIQUE NOT NULL,
    site_url          text,
    allowed_origins   text[] NOT NULL DEFAULT '{}',
    persona           text NOT NULL DEFAULT '',
    greeting          text NOT NULL DEFAULT '',
    cta_text          text NOT NULL DEFAULT 'Need a quick answer? Click here',
    accent_color      text NOT NULL DEFAULT '#2563eb',
    voice             text NOT NULL DEFAULT 'eve',
    voice_enabled     boolean NOT NULL DEFAULT false,
    voice_daily_limit integer NOT NULL DEFAULT 200,
    booking_url       text,
    lead_webhook_url  text,
    incentive         text NOT NULL DEFAULT '',
    demo_questions    jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chunks (
    id         bigserial PRIMARY KEY,
    tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    url        text NOT NULL,
    title      text NOT NULL DEFAULT '',
    content    text NOT NULL,
    embedding  vector(__DIM__) NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_tenant_idx ON chunks (tenant_id);
CREATE INDEX IF NOT EXISTS chunks_embedding_idx ON chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS conversations (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    session_id  text NOT NULL,
    channel     text NOT NULL DEFAULT 'chat',
    page_url    text,
    utm         jsonb NOT NULL DEFAULT '{}'::jsonb,
    started_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, session_id, channel)
);

CREATE TABLE IF NOT EXISTS messages (
    id               bigserial PRIMARY KEY,
    conversation_id  uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role             text NOT NULL,
    content          text NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_conv_idx ON messages (conversation_id, id);

CREATE TABLE IF NOT EXISTS leads (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id        uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    conversation_id  uuid REFERENCES conversations(id) ON DELETE SET NULL,
    name             text NOT NULL DEFAULT '',
    company          text NOT NULL DEFAULT '',
    email            text NOT NULL DEFAULT '',
    phone            text NOT NULL DEFAULT '',
    message          text NOT NULL DEFAULT '',
    channel          text NOT NULL DEFAULT 'chat',
    page_url         text,
    utm              jsonb NOT NULL DEFAULT '{}'::jsonb,
    webhook_status   text NOT NULL DEFAULT 'none',
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS leads_tenant_idx ON leads (tenant_id, created_at DESC);
ALTER TABLE leads ADD COLUMN IF NOT EXISTS source_key text;
CREATE UNIQUE INDEX IF NOT EXISTS leads_channel_source_idx
ON leads(tenant_id, channel, source_key) WHERE source_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS voice_tokens (
    id         bigserial PRIMARY KEY,
    tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    minted_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS voice_tokens_idx ON voice_tokens (tenant_id, minted_at DESC);

-- ===================================================================
-- Phase 2 additions (idempotent): booking, automation, SMS/email, CRM
-- ===================================================================
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS timezone text NOT NULL DEFAULT 'Pacific/Auckland';

-- A deliberately fictitious business (used for demos and pipeline tests) must be able to exist
-- without paging the operator: on 2026-11-15 an hourly "ALERT: Concierge health check failing"
-- email reported "trendi-fictitious: consent" forever, because a fake business can never get a
-- real owner to authorise email read. Test tenants are still reported, never alerted on.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS is_test boolean NOT NULL DEFAULT false;
-- A new client is a New Zealand business until somebody tells us otherwise: a US default made every
-- booking, reminder and business-hours calculation wrong for a customer who never noticed the setting.
ALTER TABLE tenants ALTER COLUMN timezone SET DEFAULT 'Pacific/Auckland';
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS business_hours jsonb NOT NULL DEFAULT
    '{"mon":[["09:00","17:00"]],"tue":[["09:00","17:00"]],"wed":[["09:00","17:00"]],"thu":[["09:00","17:00"]],"fri":[["09:00","17:00"]],"sat":[],"sun":[]}'::jsonb;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS slot_minutes integer NOT NULL DEFAULT 30;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS min_notice_hours integer NOT NULL DEFAULT 2;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS max_days_ahead integer NOT NULL DEFAULT 30;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS native_booking boolean NOT NULL DEFAULT false;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS notify_email text;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS sms_enabled boolean NOT NULL DEFAULT false;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS sms_from text;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS lead_sms_template text NOT NULL DEFAULT '';
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS review_url text;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS lead_value_cents integer NOT NULL DEFAULT 0;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS report_token text;
CREATE UNIQUE INDEX IF NOT EXISTS tenants_report_token_idx ON tenants (report_token);

ALTER TABLE leads ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'new';
ALTER TABLE leads ADD COLUMN IF NOT EXISTS notes text NOT NULL DEFAULT '';
ALTER TABLE leads ADD COLUMN IF NOT EXISTS value_cents integer NOT NULL DEFAULT 0;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS consent_contact boolean NOT NULL DEFAULT false;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now();

ALTER TABLE conversations ADD COLUMN IF NOT EXISTS pending_booking jsonb;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS flag text;

CREATE TABLE IF NOT EXISTS appointments (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id        uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    lead_id          uuid REFERENCES leads(id) ON DELETE SET NULL,
    conversation_id  uuid REFERENCES conversations(id) ON DELETE SET NULL,
    starts_at        timestamptz NOT NULL,
    ends_at          timestamptz NOT NULL,
    name             text NOT NULL DEFAULT '',
    phone            text NOT NULL DEFAULT '',
    email            text NOT NULL DEFAULT '',
    notes            text NOT NULL DEFAULT '',
    status           text NOT NULL DEFAULT 'booked',
    consent_contact  boolean NOT NULL DEFAULT false,
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS appointments_tenant_idx ON appointments (tenant_id, starts_at);

CREATE TABLE IF NOT EXISTS outbox (
    id              bigserial PRIMARY KEY,
    tenant_id       uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    kind            text NOT NULL,
    channel         text NOT NULL,
    to_addr         text NOT NULL,
    subject         text NOT NULL DEFAULT '',
    body            text NOT NULL,
    send_at         timestamptz NOT NULL DEFAULT now(),
    status          text NOT NULL DEFAULT 'pending',
    attempts        integer NOT NULL DEFAULT 0,
    last_error      text NOT NULL DEFAULT '',
    dedupe_key      text,
    appointment_id  uuid REFERENCES appointments(id) ON DELETE CASCADE,
    lead_id         uuid REFERENCES leads(id) ON DELETE SET NULL,
    claimed_at      timestamptz,
    sent_at         timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS outbox_dedupe_idx ON outbox (dedupe_key) WHERE dedupe_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS outbox_due_idx ON outbox (status, send_at);

-- A customer's own phone can remain with its existing carrier. Devices poll out
-- over HTTPS; no inbound port, owner password or global administration key.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS sms_transport text NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS sms_devices (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    token_hash text NOT NULL UNIQUE,
    from_number text NOT NULL,
    enabled boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen timestamptz,
    verified_at timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS sms_one_device_idx ON sms_devices(tenant_id) WHERE enabled;
ALTER TABLE sms_devices ADD COLUMN IF NOT EXISTS inbound_verified_at timestamptz;
CREATE TABLE IF NOT EXISTS device_sms_jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    device_id uuid NOT NULL REFERENCES sms_devices(id),
    outbox_id bigint REFERENCES outbox(id),
    request_key text NOT NULL,
    recipient text NOT NULL,
    body text NOT NULL,
    status text NOT NULL DEFAULT 'queued',
    created_at timestamptz NOT NULL DEFAULT now(),
    claimed_at timestamptz,
    finished_at timestamptz,
    receipt text NOT NULL DEFAULT '',
    operational boolean NOT NULL DEFAULT false,
    UNIQUE(tenant_id,request_key)
);
CREATE TABLE IF NOT EXISTS device_sms_inbound (
    device_id uuid NOT NULL REFERENCES sms_devices(id),
    message_id text NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(device_id,message_id)
);
UPDATE sms_devices d
SET inbound_verified_at = (SELECT max(received_at) FROM device_sms_inbound i WHERE i.device_id = d.id)
WHERE d.inbound_verified_at IS NULL
  AND EXISTS (SELECT 1 FROM device_sms_inbound i WHERE i.device_id = d.id);

CREATE TABLE IF NOT EXISTS opt_outs (
    tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    contact     text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, contact)
);

-- Lead scoring (rule-based, see app/scoring.py)
ALTER TABLE leads ADD COLUMN IF NOT EXISTS score integer NOT NULL DEFAULT 0;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS score_label text NOT NULL DEFAULT 'cold';
ALTER TABLE leads ADD COLUMN IF NOT EXISTS score_reasons jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS scored_at timestamptz;
CREATE INDEX IF NOT EXISTS leads_score_idx ON leads (tenant_id, score DESC);

-- Reactivation campaigns (see app/campaigns.py). Marketing consent is separate from consent_contact.
ALTER TABLE leads ADD COLUMN IF NOT EXISTS consent_marketing boolean NOT NULL DEFAULT false;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS consent_marketing_basis text NOT NULL DEFAULT '';
ALTER TABLE leads ADD COLUMN IF NOT EXISTS consent_marketing_at timestamptz;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS campaigns_enabled boolean NOT NULL DEFAULT false;
-- Owner's own switch: stop Concierge answering or sending for this business. Distinct from the
-- operator kill switch (settings.outbound_paused), which is deployment-wide.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS paused_at timestamptz;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS paused_by text;

CREATE TABLE IF NOT EXISTS campaigns (
    id              bigserial PRIMARY KEY,
    tenant_id       uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name            text NOT NULL,
    channel         text NOT NULL CHECK (channel IN ('sms', 'email')),
    subject         text NOT NULL DEFAULT '',
    body            text NOT NULL,
    filters         jsonb NOT NULL DEFAULT '{}'::jsonb,
    status          text NOT NULL DEFAULT 'draft',
    recipient_count integer NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now(),
    queued_at       timestamptz
);
CREATE INDEX IF NOT EXISTS campaigns_tenant_idx ON campaigns (tenant_id, created_at DESC);
ALTER TABLE outbox ADD COLUMN IF NOT EXISTS campaign_id bigint REFERENCES campaigns(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS outbox_campaign_idx ON outbox (campaign_id) WHERE campaign_id IS NOT NULL;

-- Per-client scoring weights and response-time alerts (see app/scoring.py, app/sla.py)
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS scoring jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS sla_minutes integer NOT NULL DEFAULT 0;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS sla_min_score integer NOT NULL DEFAULT 70;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS sla_alerted_at timestamptz;
-- The customer is replying to the owner from the owner's own mailbox (owner_threads.py): not chased.
ALTER TABLE leads ADD COLUMN IF NOT EXISTS owner_thread boolean NOT NULL DEFAULT false;

-- To-dos, sales pipeline and calendar feed (see app/tasks.py, app/sales.py, app/ical.py)
CREATE TABLE IF NOT EXISTS tasks (
    id            bigserial PRIMARY KEY,
    tenant_id     uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    lead_id       uuid REFERENCES leads(id) ON DELETE SET NULL,
    title         text NOT NULL,
    notes         text NOT NULL DEFAULT '',
    due_at        timestamptz,
    status        text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done')),
    kind          text NOT NULL DEFAULT 'manual',
    source        text NOT NULL DEFAULT 'manual',
    created_at    timestamptz NOT NULL DEFAULT now(),
    completed_at  timestamptz
);
CREATE INDEX IF NOT EXISTS tasks_tenant_idx ON tasks (tenant_id, status, due_at);

ALTER TABLE leads ADD COLUMN IF NOT EXISTS won_at timestamptz;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS lost_at timestamptz;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS lost_reason text NOT NULL DEFAULT '';
ALTER TABLE leads ADD COLUMN IF NOT EXISTS next_action_at timestamptz;

CREATE TABLE IF NOT EXISTS lead_events (
    id           bigserial PRIMARY KEY,
    lead_id      uuid NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    tenant_id    uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    from_status  text NOT NULL,
    to_status    text NOT NULL,
    note         text NOT NULL DEFAULT '',
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS lead_events_tenant_idx ON lead_events (tenant_id, created_at DESC);

ALTER TABLE tenants ADD COLUMN IF NOT EXISTS calendar_token text;
CREATE UNIQUE INDEX IF NOT EXISTS tenants_calendar_token_idx ON tenants (calendar_token);
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS weekly_digest boolean NOT NULL DEFAULT false;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS daily_summary boolean NOT NULL DEFAULT false;


-- Human-reviewed email replies: no message is sent until explicit approval.
CREATE TABLE IF NOT EXISTS email_drafts (
    id            bigserial PRIMARY KEY,
    tenant_id     uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    source_id     text,
    sender        text NOT NULL,
    subject       text NOT NULL DEFAULT '',
    inbound_body  text NOT NULL,
    reply_body    text NOT NULL,
    status        text NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft', 'approved', 'discarded', 'quarantined')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    approved_at   timestamptz
);
ALTER TABLE email_drafts ADD COLUMN IF NOT EXISTS origin text;  -- historical: 'hermes' on old rows; nothing sets it now
ALTER TABLE email_drafts ADD COLUMN IF NOT EXISTS auth jsonb;
ALTER TABLE email_drafts ADD COLUMN IF NOT EXISTS risk text;
ALTER TABLE email_drafts ADD COLUMN IF NOT EXISTS flags jsonb;
ALTER TABLE email_drafts DROP CONSTRAINT IF EXISTS email_drafts_status_check;
ALTER TABLE email_drafts ADD CONSTRAINT email_drafts_status_check
    CHECK (status IN ('draft', 'approved', 'discarded', 'quarantined'));
CREATE UNIQUE INDEX IF NOT EXISTS email_drafts_source_idx
    ON email_drafts (tenant_id, source_id) WHERE source_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS email_drafts_inbox_idx
    ON email_drafts (tenant_id, status, created_at DESC);

-- Voice remains opt-in for new tenants; existing choices stay unchanged.
ALTER TABLE tenants ALTER COLUMN voice_enabled SET DEFAULT false;


-- Opt-in telephone receptionist, requiring number ownership and valid Twilio signatures.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS phone_enabled boolean NOT NULL DEFAULT false;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS phone_daily_limit integer NOT NULL DEFAULT 30;
CREATE TABLE IF NOT EXISTS phone_numbers (
    e164         text PRIMARY KEY,
    tenant_id    uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    enabled      boolean NOT NULL DEFAULT false,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS phone_numbers_tenant_idx ON phone_numbers (tenant_id);
CREATE TABLE IF NOT EXISTS phone_calls (
    call_sid     text PRIMARY KEY,
    tenant_id    uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    session_id   text,
    from_number  text NOT NULL DEFAULT '',
    to_number    text NOT NULL,
    status       text NOT NULL DEFAULT 'ringing',
    started_at   timestamptz NOT NULL DEFAULT now(),
    ended_at     timestamptz
);
CREATE INDEX IF NOT EXISTS phone_calls_tenant_idx ON phone_calls (tenant_id, started_at DESC);
-- Audio capture is never automatic: recording requires an explicit caller
-- phrase on an opted-in call, per-tenant permission and operator enablement.
ALTER TABLE phone_calls ADD COLUMN IF NOT EXISTS recording_consent text NOT NULL DEFAULT 'not_requested';
ALTER TABLE phone_calls ADD COLUMN IF NOT EXISTS recording_sid text;
ALTER TABLE phone_calls ADD COLUMN IF NOT EXISTS recording_status text NOT NULL DEFAULT 'not_started';
ALTER TABLE phone_calls ADD COLUMN IF NOT EXISTS consent_at timestamptz;



-- Tenant owner access, isolated from the global operator token.
CREATE TABLE IF NOT EXISTS tenant_users (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
 email text NOT NULL,
 role text NOT NULL CHECK (role IN ('viewer','editor','owner')),
 password_hash text NOT NULL,
 active boolean NOT NULL DEFAULT true,
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE (tenant_id,email)
);
CREATE TABLE IF NOT EXISTS tenant_invites (
 id bigserial PRIMARY KEY,
 tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
 email text NOT NULL,
 role text NOT NULL CHECK (role IN ('viewer','editor','owner')),
 purpose text NOT NULL CHECK (purpose IN ('invite','recovery','code')),
 token_hash text UNIQUE NOT NULL,
 expires_at timestamptz NOT NULL,
 used_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS tenant_sessions (
 id bigserial PRIMARY KEY,
 user_id uuid NOT NULL REFERENCES tenant_users(id) ON DELETE CASCADE,
 token_hash text UNIQUE NOT NULL,
 expires_at timestamptz NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS tenant_sessions_user_idx ON tenant_sessions(user_id);

-- Shared owner-login limiter; no raw client IP or email is persisted.
CREATE TABLE IF NOT EXISTS owner_login_limits (
 key_hash text PRIMARY KEY,
 attempts integer NOT NULL,
 window_until timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS owner_login_limits_expiry_idx ON owner_login_limits(window_until);

-- Private mailbox ownership verified by operator; never accept tenant from email.
CREATE TABLE IF NOT EXISTS inbound_mailboxes (
 recipient text PRIMARY KEY,
 tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
 provider text NOT NULL CHECK (provider IN ('cloudflare')),
 enabled boolean NOT NULL DEFAULT false,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS inbound_mailboxes_tenant_idx ON inbound_mailboxes(tenant_id);

-- The Twenty CRM and its delivery queue were retired on 2026-11-17 (never used). Drop the queue a
-- running box may still hold; this is a no-op on a database that never had it.
DROP TABLE IF EXISTS twenty_deliveries;

-- Customer authorizations do not activate channels. They are owner declarations
-- and must be paired with separately verified provider grants and operator enablement.
CREATE TABLE IF NOT EXISTS tenant_channel_authorizations (
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    channel text NOT NULL CHECK (channel IN
        ('telephone','call_recording','email_read','email_send',
         'sms_read','sms_send','social')),
    authorized boolean NOT NULL DEFAULT false,
    actor_id uuid NOT NULL,  -- immutable owner principal even after account deletion
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(tenant_id,channel)
);
CREATE TABLE IF NOT EXISTS tenant_channel_authorization_audit (
    id bigserial PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    channel text NOT NULL CHECK (channel IN
        ('telephone','call_recording','email_read','email_send',
         'sms_read','sms_send','social')),
    authorized boolean NOT NULL,
    actor_id uuid NOT NULL,  -- preserve audit identity after user deletion
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS tenant_channel_audit_tenant_idx
ON tenant_channel_authorization_audit(tenant_id, created_at DESC);

-- A setup request is not number ownership, provisioning or activation.
CREATE TABLE IF NOT EXISTS managed_phone_setups (
    tenant_id uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    designated_number text NOT NULL,
    connection text NOT NULL CHECK(connection IN ('existing_sip','existing_twilio','mobile_forwarding')),
    answer_mode text NOT NULL CHECK(answer_mode IN ('all_calls','unanswered')),
    owner_number text NOT NULL,
    status text NOT NULL DEFAULT 'requested' CHECK(status IN ('requested','provisioning','test_required','active')),
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Voice recordings remain private; external links are explicit, short-lived shares.
CREATE TABLE IF NOT EXISTS voice_sessions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
 conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
 token_hash text NOT NULL UNIQUE,
 recording_consent boolean NOT NULL DEFAULT false,
 expires_at timestamptz NOT NULL DEFAULT now()+interval '30 minutes',
 finalized_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS voice_recordings (
 session_id uuid PRIMARY KEY REFERENCES voice_sessions(id) ON DELETE CASCADE,
 tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
 conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
 mime_type text NOT NULL CHECK(mime_type IN ('audio/webm','audio/ogg','audio/mp4')),
 audio bytea NOT NULL CHECK(octet_length(audio)<=12582912),
 sha256 text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE voice_sessions ADD COLUMN IF NOT EXISTS delivery_request jsonb;
CREATE INDEX IF NOT EXISTS voice_recordings_tenant_idx ON voice_recordings(tenant_id,conversation_id);
CREATE TABLE IF NOT EXISTS voice_recording_shares (
 token_hash text PRIMARY KEY,
 session_id uuid NOT NULL REFERENCES voice_recordings(session_id) ON DELETE CASCADE,
 tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
 expires_at timestamptz NOT NULL DEFAULT now()+interval '24 hours'
);

-- Explicit business-owned destination; public mobile number remains unchanged.
CREATE TABLE IF NOT EXISTS mobile_forwarding_connections (
 tenant_id uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
 destination text UNIQUE NOT NULL REFERENCES phone_numbers(e164) ON DELETE CASCADE,
 carrier text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
-- Carrier ids are validated in the app against data/call_forwarding.json (unknown -> 'other').
ALTER TABLE mobile_forwarding_connections DROP CONSTRAINT IF EXISTS mobile_forwarding_connections_carrier_check;
ALTER TABLE mobile_forwarding_connections ADD COLUMN IF NOT EXISTS destination_country text;

-- Owner's own country/carrier/answer-mode choices for the Studio forwarding step. Kept apart from
-- managed_phone_setups so they can be saved before a setup row exists.
CREATE TABLE IF NOT EXISTS call_forwarding_preferences (
 tenant_id uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
 country text,
 carrier text,
 answer_mode text CHECK(answer_mode IN ('all_calls','unanswered')),
 updated_at timestamptz NOT NULL DEFAULT now()
);

-- Telephone AudioSocket capture uses bounded mono PCM WAV, shared owner playback.
ALTER TABLE voice_recordings DROP CONSTRAINT IF EXISTS voice_recordings_mime_type_check;
ALTER TABLE voice_recordings ADD CONSTRAINT voice_recordings_mime_type_check
 CHECK(mime_type IN ('audio/webm','audio/ogg','audio/mp4','audio/wav'));

ALTER TABLE tenants ADD COLUMN IF NOT EXISTS notify_phone text;
-- Per-tenant dialling country, so a local number becomes the RIGHT E.164 form. The global default
-- is '1' (US); a business outside +1 previously inherited it and produced wrong numbers, which also
-- split one customer across two case identities.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS default_country_code text NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS quotations (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
 lead_id uuid NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
 title text NOT NULL, currency text NOT NULL,
 status text NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','reviewed','accepted','declined','void')),
 lines jsonb NOT NULL, contact jsonb NOT NULL,
 tax_basis_points integer NOT NULL CHECK(tax_basis_points BETWEEN 0 AND 10000),
 subtotal_cents bigint NOT NULL CHECK(subtotal_cents>=0),
 tax_cents bigint NOT NULL CHECK(tax_cents>=0), total_cents bigint NOT NULL CHECK(total_cents>=0),
 notes text NOT NULL DEFAULT '', version integer NOT NULL DEFAULT 1,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS quotations_tenant_idx ON quotations(tenant_id,created_at DESC);
CREATE TABLE IF NOT EXISTS enquiry_sources (
 tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
 channel text NOT NULL, source_key text NOT NULL,
 lead_id uuid NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
 original_text text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(tenant_id,channel,source_key)
);
CREATE TABLE IF NOT EXISTS calendar_connections (
 tenant_id uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
 calendar_id text NOT NULL DEFAULT 'primary', enabled boolean NOT NULL DEFAULT true,
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS calendar_oauth_states (
 token_hash text PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
 user_id uuid NOT NULL, expires_at timestamptz NOT NULL DEFAULT now()+interval '10 minutes'
);
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS calendar_sync_requested boolean NOT NULL DEFAULT false;
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS calendar_notice_done boolean NOT NULL DEFAULT false;
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS calendar_state text NOT NULL DEFAULT 'unconnected';
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS calendar_event_id text;
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS calendar_error text NOT NULL DEFAULT '';
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS calendar_synced_at timestamptz;
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS invitation_state text NOT NULL DEFAULT 'pending';
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS calendar_attempts integer NOT NULL DEFAULT 0;
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS calendar_retry_at timestamptz NOT NULL DEFAULT now();
CREATE UNIQUE INDEX IF NOT EXISTS appointment_conversation_slot_idx ON appointments(tenant_id,conversation_id,starts_at) WHERE conversation_id IS NOT NULL;
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS pending_ack jsonb;
-- N5: a web-chat visitor has no phone or email, so the owner's takeover is kept on the conversation itself.
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS owner_takeover_at timestamptz;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS email_auto_reply boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS email_secretary_jobs (
 id bigserial PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
 source_key text NOT NULL, sender text NOT NULL, subject text NOT NULL, body text NOT NULL,
 status text NOT NULL DEFAULT 'pending', attempts integer NOT NULL DEFAULT 0,
 claimed_at timestamptz, error text NOT NULL DEFAULT '', UNIQUE(tenant_id,source_key)
);

-- Unified customer case timeline (see app/casetimeline.py).
-- A case is a CUSTOMER, not a conversation: one person who emails, texts and calls is one case,
-- whatever channel each message arrived on. `case_key` is derived from the strongest available
-- identity (E.164 phone, else lower-cased email) and is tenant-scoped.
CREATE TABLE IF NOT EXISTS customer_cases (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id         uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    case_key          text NOT NULL,
    display_name      text NOT NULL DEFAULT '',
    company           text NOT NULL DEFAULT '',
    primary_phone     text NOT NULL DEFAULT '',
    primary_email     text NOT NULL DEFAULT '',
    -- Set when the owner personally replies: automation must stop chasing this customer.
    automation_paused boolean NOT NULL DEFAULT false,
    takeover_at       timestamptz,
    takeover_by       text NOT NULL DEFAULT '',
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, case_key)
);
CREATE INDEX IF NOT EXISTS customer_cases_tenant_idx ON customer_cases (tenant_id, updated_at DESC);

-- Append-only cross-channel history. `source_key` makes provider webhook replays idempotent.
CREATE TABLE IF NOT EXISTS case_events (
    id          bigserial PRIMARY KEY,
    case_id     uuid NOT NULL REFERENCES customer_cases(id) ON DELETE CASCADE,
    tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    channel     text NOT NULL,
    direction   text NOT NULL CHECK (direction IN ('inbound', 'outbound')),
    -- Set for messages; NULL for non-message events (booking, quote, note).
    source_key  text,
    body        text NOT NULL DEFAULT '',
    occurred_at timestamptz NOT NULL DEFAULT now(),
    -- When this inbound message was answered, so unanswered work can be found without guessing.
    answered_at timestamptz,
    UNIQUE (tenant_id, channel, source_key)
);
CREATE INDEX IF NOT EXISTS case_events_case_idx ON case_events (case_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS case_events_unanswered_idx
    ON case_events (tenant_id, occurred_at) WHERE direction = 'inbound' AND answered_at IS NULL;

-- Link existing per-channel records to the unified case. Nullable: existing rows keep working.
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS case_id uuid REFERENCES customer_cases(id) ON DELETE SET NULL;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS case_id uuid REFERENCES customer_cases(id) ON DELETE SET NULL;

-- Per-message follow-up. The old tasks_follow_up_idx allowed ONE follow-up per lead forever, so a
-- second customer message produced no new work. This adds a message-scoped unique index.
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS case_id uuid REFERENCES customer_cases(id) ON DELETE CASCADE;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS message_key text;
-- Replace the original one-per-lead index: it otherwise rejects every second message task.
DROP INDEX IF EXISTS tasks_follow_up_idx;
CREATE UNIQUE INDEX IF NOT EXISTS tasks_legacy_follow_up_idx
    ON tasks (lead_id) WHERE kind = 'follow_up' AND message_key IS NULL;
-- Unknown contacts have no case_id yet, but their replay must still not create duplicate work.
CREATE UNIQUE INDEX IF NOT EXISTS tasks_lead_message_follow_up_idx
    ON tasks (lead_id, message_key) WHERE kind = 'follow_up' AND message_key IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS tasks_message_follow_up_idx
    ON tasks (case_id, message_key) WHERE kind = 'follow_up' AND message_key IS NOT NULL;

-- hermes_* tables were dropped by migration 0002 (2026-11-21); do not recreate them here.

-- Inbound email safety (Phase 1): per-tenant sender policy and an audit trail.
CREATE TABLE IF NOT EXISTS inbound_sender_rules (
    id         bigserial PRIMARY KEY,
    tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    pattern    text NOT NULL,
    action     text NOT NULL CHECK (action IN ('allow', 'block')),
    created_by text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, pattern, action)
);
CREATE TABLE IF NOT EXISTS inbound_audit (
    id         bigserial PRIMARY KEY,
    tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    draft_id   bigint,
    action     text NOT NULL,
    actor      text NOT NULL DEFAULT '',
    detail     jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS inbound_audit_tenant_idx
    ON inbound_audit (tenant_id, created_at DESC);

-- Query tuning for common owner/chat reads (2026-11-11).
CREATE INDEX IF NOT EXISTS leads_conversation_idx ON leads (tenant_id, conversation_id, created_at);
CREATE INDEX IF NOT EXISTS conversations_tenant_started_idx ON conversations (tenant_id, started_at DESC);

-- Transcript identity for the Rust voice shell (replaces per-call in-memory map).
ALTER TABLE messages ADD COLUMN IF NOT EXISTS item_id text;
CREATE UNIQUE INDEX IF NOT EXISTS messages_item_idx
    ON messages (conversation_id, item_id) WHERE item_id IS NOT NULL;

-- Company product catalogue and inventory for quotations. Cost is private to the
-- owner; assistants and staff-facing lists only ever see the sale price.
CREATE TABLE IF NOT EXISTS products (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    sku text NOT NULL,
    name text NOT NULL,
    description text NOT NULL DEFAULT '',
    unit text NOT NULL DEFAULT 'each',
    sale_price_cents bigint NOT NULL CHECK (sale_price_cents >= 0),
    cost_price_cents bigint CHECK (cost_price_cents IS NULL OR cost_price_cents >= 0),
    stock_quantity integer NOT NULL DEFAULT 0,
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, sku)
);
CREATE INDEX IF NOT EXISTS products_tenant_idx ON products (tenant_id, active, name);
CREATE TABLE IF NOT EXISTS product_stock_movements (
    id bigserial PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    delta integer NOT NULL,
    reason text NOT NULL DEFAULT '',
    actor text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS product_stock_movements_idx ON product_stock_movements (tenant_id, product_id, created_at DESC);

-- Per-tenant reply address: replies to owner alerts come back into that tenant's CRM.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS reply_address text;
CREATE UNIQUE INDEX IF NOT EXISTS tenants_reply_address_idx ON tenants (reply_address) WHERE reply_address IS NOT NULL;

-- Customer design/plan uploads for quotation takeoff.

-- Marketing media: branded images and short videos rendered server-side.
CREATE TABLE IF NOT EXISTS media_brand (
    tenant_id uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    name text NOT NULL DEFAULT '',
    accent text NOT NULL DEFAULT '#c8f560',
    contact text NOT NULL DEFAULT '',
    logo_data text,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media_assets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('image','video','ai')),
    template text NOT NULL DEFAULT '',
    prompt text NOT NULL DEFAULT '',
    format text NOT NULL DEFAULT 'square',
    content_type text NOT NULL,
    storage_path text NOT NULL,
    created_by text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS media_assets_tenant_idx ON media_assets (tenant_id, created_at DESC);

ALTER TABLE media_assets ADD COLUMN IF NOT EXISTS size_bytes bigint NOT NULL DEFAULT 0;
-- 2026-11-15: uploads threw the customer's own filename away and every tile rendered as "Image",
-- so three different photos were indistinguishable in Marketing media and in the post picker.
ALTER TABLE media_assets ADD COLUMN IF NOT EXISTS original_name text NOT NULL DEFAULT '';

ALTER TABLE quotations ADD COLUMN IF NOT EXISTS public_token text;
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS sent_at timestamptz;
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS accepted_at timestamptz;
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS declined_at timestamptz;
UPDATE quotations SET public_token = replace(gen_random_uuid()::text, '-', '') WHERE public_token IS NULL;
ALTER TABLE quotations ALTER COLUMN public_token SET DEFAULT replace(gen_random_uuid()::text, '-', '');
CREATE UNIQUE INDEX IF NOT EXISTS quotations_public_token_idx ON quotations (public_token);

CREATE TABLE IF NOT EXISTS ui_translation_cache (
    locale text NOT NULL,
    source text NOT NULL,
    translated text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (locale, source)
);

-- ---------------------------------------------------------------------------
-- Email operations (2026-11-12 assessment): bounce handling, suppression list,
-- authoritative consent audit, per-mailbox inbound limits.
-- ---------------------------------------------------------------------------

-- An address that hard-bounced, was blocked by the provider, or complained. Outbound
-- mail to a suppressed address is never attempted; a human may lift it.
CREATE TABLE IF NOT EXISTS email_suppressions (
    tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    address     text NOT NULL,
    reason      text NOT NULL DEFAULT '',
    source      text NOT NULL DEFAULT '',
    detail      jsonb,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, address)
);
CREATE INDEX IF NOT EXISTS email_suppressions_created_idx
    ON email_suppressions (tenant_id, created_at DESC);

-- Which address an audit row is about (refused message, blocked sender, bounce).
ALTER TABLE inbound_audit ADD COLUMN IF NOT EXISTS address text;

-- The Message-ID we sent, so a DSN or provider event can be matched to its outbox row.
ALTER TABLE outbox ADD COLUMN IF NOT EXISTS message_id text;
CREATE INDEX IF NOT EXISTS outbox_message_id_idx
    ON outbox (message_id) WHERE message_id IS NOT NULL;

-- Rate limiting is per mailbox, which needs the recipient recorded on the draft.
ALTER TABLE email_drafts ADD COLUMN IF NOT EXISTS recipient text NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS email_drafts_recipient_idx
    ON email_drafts (tenant_id, recipient, created_at DESC);

-- Consent provenance: an operator may grant on a customer's behalf, which is NOT an
-- owner principal, so actor_id is nullable and actor_kind/actor_label say who acted.
ALTER TABLE tenant_channel_authorizations ALTER COLUMN actor_id DROP NOT NULL;
ALTER TABLE tenant_channel_authorization_audit ALTER COLUMN actor_id DROP NOT NULL;
ALTER TABLE tenant_channel_authorization_audit
    ADD COLUMN IF NOT EXISTS actor_kind text NOT NULL DEFAULT 'owner';
ALTER TABLE tenant_channel_authorization_audit
    ADD COLUMN IF NOT EXISTS actor_label text NOT NULL DEFAULT '';

-- The audit table is now written by the database, not by the application, so an
-- out-of-band UPDATE (direct SQL) can no longer leave consent changes invisible.
CREATE OR REPLACE FUNCTION concierge_consent_audit() RETURNS trigger AS $fn$
BEGIN
    IF TG_OP = 'UPDATE'
       AND NEW.authorized IS NOT DISTINCT FROM OLD.authorized
       AND NEW.actor_id IS NOT DISTINCT FROM OLD.actor_id THEN
        RETURN NEW;
    END IF;
    INSERT INTO tenant_channel_authorization_audit
        (tenant_id, channel, authorized, actor_id, actor_kind, actor_label)
    VALUES (NEW.tenant_id, NEW.channel, NEW.authorized, NEW.actor_id,
            COALESCE(NULLIF(current_setting('concierge.actor_kind', true), ''), 'direct'),
            COALESCE(current_setting('concierge.actor_label', true), ''));
    RETURN NEW;
END;
$fn$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS tenant_channel_authorization_audit_trg
    ON tenant_channel_authorizations;
CREATE TRIGGER tenant_channel_authorization_audit_trg
    AFTER INSERT OR UPDATE ON tenant_channel_authorizations
    FOR EACH ROW EXECUTE FUNCTION concierge_consent_audit();

-- Missed-call text-back (competitor-gap item A, 2026-11-12).
-- One reply per caller number per day, and a row for every decision so the owner can see what
-- happened and the audit can explain why (see api/app/missed_calls.py).
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS missed_call_textback boolean NOT NULL DEFAULT true;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS missed_call_template text NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS missed_call_recoveries (
    id         bigserial PRIMARY KEY,
    call_sid   text NOT NULL,
    tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    contact    text NOT NULL DEFAULT '',
    lead_id    uuid REFERENCES leads(id) ON DELETE SET NULL,
    outbox_id  bigint,
    status     text NOT NULL DEFAULT 'queued',
    reason     text NOT NULL DEFAULT '',
    day        date NOT NULL DEFAULT current_date,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, call_sid)
);
CREATE INDEX IF NOT EXISTS missed_call_recoveries_tenant_idx
    ON missed_call_recoveries (tenant_id, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS missed_call_recoveries_one_per_day
    ON missed_call_recoveries (tenant_id, contact, day) WHERE status = 'queued' AND contact <> '';

-- After-call intelligence (competitor-gap item D, 2026-11-12): one validated record per call, so
-- an owner never has to read a transcript to know what happened and what to do next.
CREATE TABLE IF NOT EXISTS call_insights (
    id         bigserial PRIMARY KEY,
    call_sid   text NOT NULL,
    tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    lead_id    uuid REFERENCES leads(id) ON DELETE SET NULL,
    summary    text NOT NULL DEFAULT '',
    outcome    text NOT NULL DEFAULT 'unresolved',
    sentiment  text NOT NULL DEFAULT 'neutral' CHECK (sentiment IN ('positive','neutral','negative')),
    next_step  text NOT NULL DEFAULT '',
    model      text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, call_sid)
);
CREATE INDEX IF NOT EXISTS call_insights_tenant_idx ON call_insights (tenant_id, created_at DESC);

-- Getting paid on an accepted quotation (competitor-gap item E, 2026-11-12).
-- Processor-free by design: the customer declares, the owner confirms, and every transition is
-- appended to quote_payments so revenue can be reported (item F) rather than guessed.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS payment_instructions text NOT NULL DEFAULT '';
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS payment_url text NOT NULL DEFAULT '';
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS payment_status text NOT NULL DEFAULT 'unpaid';
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS payment_reference text NOT NULL DEFAULT '';
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS payment_declared_at timestamptz;
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS payment_confirmed_at timestamptz;
CREATE TABLE IF NOT EXISTS quote_payments (
    id            bigserial PRIMARY KEY,
    tenant_id     uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    quotation_id  uuid NOT NULL REFERENCES quotations(id) ON DELETE CASCADE,
    kind          text NOT NULL,
    amount_cents  bigint NOT NULL DEFAULT 0,
    reference     text NOT NULL DEFAULT '',
    by_kind       text NOT NULL DEFAULT '',
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS quote_payments_tenant_idx ON quote_payments (tenant_id, created_at DESC);

-- Supervision audit trail (2026-11-12). The phone greeting tells callers a team member may
-- listen, so every listen/whisper/join is recorded: who, which call, which mode, and — from
-- the two timestamps, never a guess — how long. `marker` is the value the originate writes to
-- CONCIERGE_SPY so the PBX channel carrying a leg can be found and ended again.
CREATE TABLE IF NOT EXISTS supervision_sessions (
    id                bigserial PRIMARY KEY,
    tenant_id         uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    call_sid          text NOT NULL,
    mode              text NOT NULL,
    supervisor        text NOT NULL DEFAULT '',
    supervisor_number text NOT NULL DEFAULT '',
    marker            text NOT NULL DEFAULT '',
    spy_channel       text NOT NULL DEFAULT '',
    started_at        timestamptz NOT NULL DEFAULT now(),
    ended_at          timestamptz,
    ended_reason      text NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS supervision_sessions_tenant_idx
    ON supervision_sessions (tenant_id, started_at DESC);
CREATE INDEX IF NOT EXISTS supervision_sessions_call_idx
    ON supervision_sessions (call_sid, started_at DESC);
CREATE INDEX IF NOT EXISTS supervision_sessions_open_idx
    ON supervision_sessions (tenant_id) WHERE ended_at IS NULL;

-- A business whose owner works in writing only (for example a Deaf owner): no human is ever rung,
-- the assistant never offers a transfer or a phone call-back, and take-over/listen-in are refused.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS owner_text_only boolean NOT NULL DEFAULT false;

-- H6: optional Slack / Microsoft Teams incoming-webhook URL; owner alerts are also posted there.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS team_chat_webhook_url text;

-- Operator switches (outbound_paused: the flood kill switch) and the index the flood guard counts with.
CREATE TABLE IF NOT EXISTS system_flags (
    key        text PRIMARY KEY,
    value      text NOT NULL DEFAULT '',
    updated_by text NOT NULL DEFAULT '',
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS outbox_claimed_idx ON outbox (channel, claimed_at)
    WHERE status IN ('sent', 'awaiting_receipt');

-- Session 19: a dedicated call number (alerts and transfers no longer have to share notify_phone)
-- and the reason a phone call failed (the 12 Nov failure evidence was lost to a restart).
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS owner_call_phone text;
ALTER TABLE phone_calls ADD COLUMN IF NOT EXISTS failure_reason text NOT NULL DEFAULT '';
-- Session 19: opt-in acknowledgement (with a reference) for verified inbound email.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS inbound_ack boolean NOT NULL DEFAULT false;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS inbound_ack_text text;
-- Session 19: Web Push subscriptions for owner alerts (installed portal).
CREATE TABLE IF NOT EXISTS push_subscriptions (
    id          bigserial PRIMARY KEY,
    tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    endpoint    text NOT NULL UNIQUE,
    p256dh      text NOT NULL,
    auth        text NOT NULL,
    user_agent  text NOT NULL DEFAULT '',
    created_at  timestamptz NOT NULL DEFAULT now(),
    last_ok_at  timestamptz,
    failures    integer NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS push_subscriptions_tenant_idx ON push_subscriptions (tenant_id);

-- A customer can be reached at more than one address: a mobile and a landline, a work and a
-- personal email. Until now a person had exactly one primary_phone and one primary_email, so
-- someone who called from their mobile and emailed from work looked like two strangers, and the
-- owner saw one customer as two. Identity is (tenant, kind, value): an address belongs to exactly
-- one customer within a business, which is what makes it safe to match on.
CREATE TABLE IF NOT EXISTS customer_addresses (
    id bigserial PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    case_id uuid NOT NULL REFERENCES customer_cases(id) ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('phone','email')),
    value text NOT NULL,
    label text NOT NULL DEFAULT '',
    source text NOT NULL DEFAULT 'inbound',
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, kind, value)
);
CREATE INDEX IF NOT EXISTS customer_addresses_case_idx ON customer_addresses (case_id);

-- Backfill: every customer already known becomes reachable at their stored identifiers, so the
-- new matching works on existing history rather than only on traffic that arrives from now on.
INSERT INTO customer_addresses (tenant_id, case_id, kind, value, source)
SELECT tenant_id, id, 'phone', primary_phone, 'backfill'
FROM customer_cases WHERE primary_phone <> ''
ON CONFLICT (tenant_id, kind, value) DO NOTHING;

INSERT INTO customer_addresses (tenant_id, case_id, kind, value, source)
SELECT tenant_id, id, 'email', lower(primary_email), 'backfill'
FROM customer_cases WHERE primary_email <> ''
ON CONFLICT (tenant_id, kind, value) DO NOTHING;

-- A business that already runs its own CRM must be able to get its customer data out, and to
-- have new activity pushed to it, instead of being locked in. Two pieces: one webhook per tenant
-- (the push side), and a small outbox so a failed delivery is retried rather than lost.
CREATE TABLE IF NOT EXISTS tenant_webhooks (
    tenant_id uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    url text NOT NULL,
    secret text NOT NULL,
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS webhook_events (
    id bigserial PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    event text NOT NULL,
    payload jsonb NOT NULL,
    attempts int NOT NULL DEFAULT 0,
    delivered_at timestamptz,
    last_error text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE webhook_events ADD COLUMN IF NOT EXISTS next_attempt_at timestamptz NOT NULL DEFAULT now();
CREATE INDEX IF NOT EXISTS webhook_events_pending_idx
    ON webhook_events (created_at) WHERE delivered_at IS NULL;

-- N6: tenant-scoped API keys (only a hash is stored; the key is shown once on creation).
CREATE TABLE IF NOT EXISTS tenant_api_keys (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name text NOT NULL DEFAULT '',
    prefix text NOT NULL,
    key_hash text NOT NULL UNIQUE,
    scope text NOT NULL DEFAULT 'read',
    created_at timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz,
    revoked_at timestamptz
);
CREATE INDEX IF NOT EXISTS tenant_api_keys_tenant_idx ON tenant_api_keys (tenant_id);

-- N6: connections to a tenant's own accounting / job-management / calendar systems.
CREATE TABLE IF NOT EXISTS tenant_integrations (
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    provider text NOT NULL,
    status text NOT NULL DEFAULT 'disconnected',
    credentials jsonb NOT NULL DEFAULT '{}'::jsonb,
    external_account text NOT NULL DEFAULT '',
    last_error text NOT NULL DEFAULT '',
    last_sync_at timestamptz,
    connected_at timestamptz,
    PRIMARY KEY (tenant_id, provider)
);
CREATE TABLE IF NOT EXISTS integration_links (
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    provider text NOT NULL,
    kind text NOT NULL,
    local_key text NOT NULL,
    external_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, provider, kind, local_key)
);

-- Per-tenant connector settings: field mapping and the pull cursor (CRM connectors, 2026-12-05).
ALTER TABLE tenant_integrations ADD COLUMN IF NOT EXISTS settings jsonb NOT NULL DEFAULT '{}'::jsonb;

-- A B2B enquiry carries a company as well as a person. Storing only the person lost half of what
-- the customer told us in their own signature.
ALTER TABLE leads ADD COLUMN IF NOT EXISTS company text NOT NULL DEFAULT '';
ALTER TABLE customer_cases ADD COLUMN IF NOT EXISTS company text NOT NULL DEFAULT '';

-- How a business turns a measurement into money. One row per quoting method the owner offers, so a
-- cladding contractor can price by net clad area per m2 while another business prices per hour or as
-- a fixed callout. Kept separate from products: a rate per square metre is not a stock item.
-- A quotation a business can hand a customer must be a document: who issued it, their GST number,
-- a reference, and how long the price stands. Without these a "quote" is a price on a screen.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS gst_number text NOT NULL DEFAULT '';
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS nzbn text NOT NULL DEFAULT '';
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS business_address text NOT NULL DEFAULT '';
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS business_phone text NOT NULL DEFAULT '';
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS quote_terms text NOT NULL DEFAULT '';
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS quote_valid_days integer NOT NULL DEFAULT 30
    CHECK (quote_valid_days BETWEEN 1 AND 365);
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS quote_sequence integer NOT NULL DEFAULT 0;
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS reference text;
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS valid_until date;
CREATE UNIQUE INDEX IF NOT EXISTS quotations_reference_unique ON quotations(tenant_id, reference);

-- An accepted quote is not a bill. A business needs an invoice it can send — whole job, or a
-- deposit with the balance on completion, chosen by the customer when they accept.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS deposit_percent integer NOT NULL DEFAULT 50
    CHECK (deposit_percent BETWEEN 0 AND 100);
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS allow_deposit boolean NOT NULL DEFAULT true;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS invoice_payment_terms_days integer NOT NULL DEFAULT 7
    CHECK (invoice_payment_terms_days BETWEEN 0 AND 120);
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS invoice_sequence integer NOT NULL DEFAULT 0;
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS payment_option text NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS invoices (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    quotation_id uuid NOT NULL REFERENCES quotations(id) ON DELETE CASCADE,
    number text NOT NULL,
    kind text NOT NULL DEFAULT 'full',
    status text NOT NULL DEFAULT 'issued',
    subtotal_cents integer NOT NULL DEFAULT 0,
    tax_cents integer NOT NULL DEFAULT 0,
    total_cents integer NOT NULL DEFAULT 0,
    due_cents integer NOT NULL DEFAULT 0,
    deposit_cents integer NOT NULL DEFAULT 0,
    balance_cents integer NOT NULL DEFAULT 0,
    currency text NOT NULL DEFAULT 'NZD',
    lines jsonb NOT NULL DEFAULT '[]'::jsonb,
    notes text NOT NULL DEFAULT '',
    issued_on date NOT NULL DEFAULT current_date,
    due_on date,
    public_token text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS invoices_number_unique ON invoices(tenant_id, number);
CREATE INDEX IF NOT EXISTS invoices_quotation_idx ON invoices(quotation_id);

-- Privacy Act 2020 surface: a way for someone to ask what we hold and have it deleted, and a
-- record of whether a contact agreed to be contacted on a given channel.
CREATE TABLE IF NOT EXISTS privacy_requests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid REFERENCES tenants(id) ON DELETE CASCADE,
    email text NOT NULL,
    kind text NOT NULL DEFAULT 'delete',
    note text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'new',
    created_at timestamptz NOT NULL DEFAULT now(),
    handled_at timestamptz,
    handled_by text NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS privacy_requests_status_idx ON privacy_requests(status, created_at);

CREATE TABLE IF NOT EXISTS contact_consents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    contact_key text NOT NULL,
    channel text NOT NULL,
    granted boolean NOT NULL,
    source text NOT NULL DEFAULT '',
    note text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS contact_consents_lookup_idx ON contact_consents(tenant_id, contact_key, channel, recorded_at DESC);

-- Erasure must leave a trace: the row stays, the person's details do not.
ALTER TABLE leads ADD COLUMN IF NOT EXISTS erased_at timestamptz;
ALTER TABLE customer_cases ADD COLUMN IF NOT EXISTS erased_at timestamptz;
-- Who changed a lead's stage. Without this the history could not say who did it.
ALTER TABLE lead_events ADD COLUMN IF NOT EXISTS actor text NOT NULL DEFAULT '';

-- Paying an invoice online. Trendi's own billing uses Stripe Payment Links; a business can put its
-- own link (Stripe or otherwise) on an invoice so the customer pays by card.
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS payment_url text NOT NULL DEFAULT '';

-- Selling Concierge itself. A customer pays a Stripe Payment Link or a bank transfer; once the payment
-- is verified we owe them a tax invoice, immediately, and access to what they bought.
CREATE TABLE IF NOT EXISTS platform_invoices (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    number text NOT NULL UNIQUE,
    customer_email text NOT NULL,
    customer_name text NOT NULL DEFAULT '',
    business_name text NOT NULL DEFAULT '',
    plan text NOT NULL DEFAULT '',
    amount_cents integer NOT NULL DEFAULT 0,
    gst_cents integer NOT NULL DEFAULT 0,
    currency text NOT NULL DEFAULT 'NZD',
    status text NOT NULL DEFAULT 'paid',
    source text NOT NULL DEFAULT 'stripe',
    stripe_session_id text UNIQUE,
    stripe_event_id text NOT NULL DEFAULT '',
    tenant_id uuid REFERENCES tenants(id) ON DELETE SET NULL,
    public_token text NOT NULL UNIQUE,
    issued_on date NOT NULL DEFAULT current_date,
    paid_at timestamptz,
    description text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE SEQUENCE IF NOT EXISTS platform_invoice_seq;
CREATE INDEX IF NOT EXISTS platform_invoices_email_idx ON platform_invoices(customer_email, created_at DESC);

-- The invoice email must go out once, however many times Stripe retries the webhook.
ALTER TABLE platform_invoices ADD COLUMN IF NOT EXISTS emailed_at timestamptz;

-- What the buyer told us before paying (business, website). Stripe Payment Links carry only a
-- client_reference_id back to the webhook, so the website is stored here under that reference.
CREATE TABLE IF NOT EXISTS checkout_intents (
    ref         text PRIMARY KEY,
    business    text NOT NULL DEFAULT '',
    website     text NOT NULL DEFAULT '',
    email       text NOT NULL DEFAULT '',
    plan        text NOT NULL DEFAULT '',
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- "Put the chat on my site for me": a request a non-technical customer can file in one click.
CREATE TABLE IF NOT EXISTS install_requests (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    website       text NOT NULL DEFAULT '',
    platform      text NOT NULL DEFAULT 'unsure',
    contact_name  text NOT NULL DEFAULT '',
    contact_phone text NOT NULL DEFAULT '',
    note          text NOT NULL DEFAULT '',
    status        text NOT NULL DEFAULT 'new',
    created_at    timestamptz NOT NULL DEFAULT now(),
    handled_at    timestamptz
);
CREATE INDEX IF NOT EXISTS install_requests_tenant_idx ON install_requests(tenant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS install_requests_status_idx ON install_requests(status, created_at DESC);

-- Who owns a record. A team of two cannot share a queue when every record belongs to nobody.
ALTER TABLE leads ADD COLUMN IF NOT EXISTS assigned_to uuid REFERENCES tenant_users(id) ON DELETE SET NULL;
ALTER TABLE customer_cases ADD COLUMN IF NOT EXISTS assigned_to uuid REFERENCES tenant_users(id) ON DELETE SET NULL;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS assigned_to uuid REFERENCES tenant_users(id) ON DELETE SET NULL;

-- Companies as a record in their own right, instead of a stranded text field on each contact.
CREATE TABLE IF NOT EXISTS companies (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name        text NOT NULL,
    domain      text NOT NULL DEFAULT '',
    notes       text NOT NULL DEFAULT '',
    parent_id   uuid REFERENCES companies(id) ON DELETE SET NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, name)
);
CREATE INDEX IF NOT EXISTS companies_tenant_idx ON companies (tenant_id, name);
ALTER TABLE customer_cases ADD COLUMN IF NOT EXISTS company_id uuid REFERENCES companies(id) ON DELETE SET NULL;

-- Saved replies. Templates existed only as a single column per tenant (lead SMS, missed call),
-- so a business retyped the same quote-follow-up every time.
CREATE TABLE IF NOT EXISTS email_templates (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name        text NOT NULL,
    subject     text NOT NULL DEFAULT '',
    body        text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, name)
);

-- Link and event tracking for email (2026-11-15). A 1x1 pixel is not used: it is fetched by
-- privacy proxies and by security scanners, so it measures delivery infrastructure, not reading.
-- Clicking a link is an action; a provider event is a soft signal recorded as such.
CREATE TABLE IF NOT EXISTS email_link (
    token       text PRIMARY KEY,
    outbox_id   bigint NOT NULL REFERENCES outbox(id) ON DELETE CASCADE,
    tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    url         text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS email_link_outbox_idx ON email_link (outbox_id);

CREATE TABLE IF NOT EXISTS email_engagement (
    id          bigserial PRIMARY KEY,
    tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    outbox_id   bigint REFERENCES outbox(id) ON DELETE SET NULL,
    token       text,
    kind        text NOT NULL,
    message_id  text,
    to_addr     text,
    url         text,
    ip          text,
    user_agent  text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (token, kind)
);
-- Provider events arrive without a link token, so they dedupe on the message instead.
CREATE UNIQUE INDEX IF NOT EXISTS email_engagement_provider_uniq
    ON email_engagement (message_id, kind) WHERE token IS NULL AND message_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS email_engagement_tenant_idx ON email_engagement (tenant_id, created_at DESC);

-- Professional quotations (2026-11-16). A quote used to be a title, some lines and a tax rate:
-- no discount, no per-line unit, no frozen terms, and the customer's details had to belong to an
-- enquiry. These are the columns a real document needs. Every one is additive and defaulted, so
-- existing rows and the design-takeoff insert keep working.
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS discount_basis_points integer NOT NULL DEFAULT 0;
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS discount_cents bigint NOT NULL DEFAULT 0;
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS terms text NOT NULL DEFAULT '';
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS quote_date date;
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS viewed_at timestamptz;
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS accepted_by_name text NOT NULL DEFAULT '';
ALTER TABLE quotations ADD COLUMN IF NOT EXISTS accepted_note text NOT NULL DEFAULT '';
UPDATE quotations SET quote_date = created_at::date WHERE quote_date IS NULL;
ALTER TABLE quotations ALTER COLUMN quote_date SET DEFAULT current_date;
-- The terms printed on a quote are frozen when it is written. Editing the business-wide terms
-- later must not silently rewrite a quotation the customer already holds.
-- A quote may be written for someone who never raised an enquiry (a walk-in, a phone call).
ALTER TABLE quotations ALTER COLUMN lead_id DROP NOT NULL;

-- `sent` is a real stage: approved is not the same as delivered, and "when did they get it"
-- decides whether a follow-up is due.
ALTER TABLE quotations DROP CONSTRAINT IF EXISTS quotations_status_check;
ALTER TABLE quotations ADD CONSTRAINT quotations_status_check
    CHECK(status IN ('draft','reviewed','sent','accepted','declined','void'));
CREATE INDEX IF NOT EXISTS quotations_status_idx ON quotations(tenant_id, status, created_at DESC);

-- Invoices inherit the discount, or the customer's bill would not add up to the quote they accepted.
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS discount_cents bigint NOT NULL DEFAULT 0;

-- Enquiries from the public website's forms (/contact, /concierge-start). Stored first, emailed
-- second: a visitor whose mail app is missing must never be the reason a lead is lost.
CREATE TABLE IF NOT EXISTS site_enquiries (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at  timestamptz NOT NULL DEFAULT now(),
    kind        text NOT NULL CHECK (kind IN ('seo','concierge')),
    name        text NOT NULL DEFAULT '',
    email       text NOT NULL,
    website     text NOT NULL DEFAULT '',
    message     text NOT NULL DEFAULT '',
    plan        text NOT NULL DEFAULT '',
    channels    text NOT NULL DEFAULT '',
    referral    text NOT NULL DEFAULT '',
    ip          text NOT NULL DEFAULT '',
    user_agent  text NOT NULL DEFAULT '',
    status      text NOT NULL DEFAULT 'new' CHECK (status IN ('new','contacted','done','spam'))
);
ALTER TABLE site_enquiries ADD COLUMN IF NOT EXISTS entry_source text NOT NULL DEFAULT 'unknown';
ALTER TABLE site_enquiries ADD COLUMN IF NOT EXISTS entry_landing text NOT NULL DEFAULT 'unknown';
CREATE INDEX IF NOT EXISTS site_enquiries_created ON site_enquiries(created_at DESC);
-- Security-review scoping enquiries (/penetration-testing) are a third kind; older databases only allowed two.
ALTER TABLE site_enquiries DROP CONSTRAINT IF EXISTS site_enquiries_kind_check;
ALTER TABLE site_enquiries ADD CONSTRAINT site_enquiries_kind_check CHECK (kind IN ('seo','concierge','security'));

-- Highest release notice this person has dismissed (releases.py). 0 = has not seen any.
ALTER TABLE tenant_users ADD COLUMN IF NOT EXISTS last_seen_version integer NOT NULL DEFAULT 0;

-- Six-digit sign-in codes are tenant_invites rows with purpose 'code'; older databases only allowed two values.
ALTER TABLE tenant_invites DROP CONSTRAINT IF EXISTS tenant_invites_purpose_check;
ALTER TABLE tenant_invites ADD CONSTRAINT tenant_invites_purpose_check
    CHECK (purpose IN ('invite','recovery','code'));

-- SMS submissions are separate from confirmed delivery.
ALTER TABLE outbox ADD COLUMN IF NOT EXISTS sms_provider text;
ALTER TABLE outbox ADD COLUMN IF NOT EXISTS sms_provider_id text;
ALTER TABLE outbox ADD COLUMN IF NOT EXISTS sms_delivery_status text;
CREATE UNIQUE INDEX IF NOT EXISTS outbox_sms_provider_id_idx
    ON outbox (sms_provider, sms_provider_id) WHERE sms_provider_id IS NOT NULL;

-- N10 email professionalism: RFC threading, attachment metadata, per-tenant sending address.
ALTER TABLE email_drafts ADD COLUMN IF NOT EXISTS message_id_hdr text;
ALTER TABLE email_drafts ADD COLUMN IF NOT EXISTS references_hdr jsonb;
ALTER TABLE email_drafts ADD COLUMN IF NOT EXISTS attachments jsonb;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS send_from_address text;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS send_from_verified boolean NOT NULL DEFAULT false;

-- N1: Concierge's own subscription lifecycle. Stripe is the source of truth; these columns mirror it
-- so a cancelled or declined subscriber is suspended after a grace period instead of staying live.
-- billing_status 'none' = never subscribed through Stripe (bank transfer / one-off): never auto-suspended.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS stripe_customer_id text;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS stripe_subscription_id text;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS billing_status text NOT NULL DEFAULT 'none';
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS billing_grace_until timestamptz;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS billing_period_end timestamptz;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS billing_cancel_at_period_end boolean NOT NULL DEFAULT false;
CREATE INDEX IF NOT EXISTS tenants_stripe_customer_idx ON tenants(stripe_customer_id) WHERE stripe_customer_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS tenants_stripe_subscription_idx ON tenants(stripe_subscription_id) WHERE stripe_subscription_id IS NOT NULL;
ALTER TABLE platform_invoices ADD COLUMN IF NOT EXISTS stripe_invoice_id text;
CREATE UNIQUE INDEX IF NOT EXISTS platform_invoices_stripe_invoice_uidx ON platform_invoices(stripe_invoice_id) WHERE stripe_invoice_id IS NOT NULL;

-- Each Stripe event is processed once; a retry of an event that already succeeded is a no-op.
CREATE TABLE IF NOT EXISTS stripe_events (
    event_id text PRIMARY KEY,
    kind text NOT NULL DEFAULT '',
    received_at timestamptz NOT NULL DEFAULT now()
);

-- Billing audit trail and provisioning failures (these used to be written into privacy_requests).
CREATE TABLE IF NOT EXISTS billing_events (
    id bigserial PRIMARY KEY,
    tenant_id uuid REFERENCES tenants(id) ON DELETE SET NULL,
    kind text NOT NULL,
    detail text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS billing_events_tenant_idx ON billing_events(tenant_id, created_at DESC);

-- N9: Owner MFA (TOTP + recovery codes), WebAuthn passkeys, and per-operator admin auth/audit.
CREATE TABLE IF NOT EXISTS tenant_user_mfa (
    user_id         uuid PRIMARY KEY REFERENCES tenant_users(id) ON DELETE CASCADE,
    totp_secret_enc text NOT NULL DEFAULT '',
    totp_enabled    boolean NOT NULL DEFAULT false,
    totp_last_step  bigint,
    recovery_hashes jsonb NOT NULL DEFAULT '[]'::jsonb,
    enabled_at      timestamptz,
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS tenant_mfa_challenges (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    token_hash  text NOT NULL UNIQUE,
    user_id     uuid NOT NULL REFERENCES tenant_users(id) ON DELETE CASCADE,
    expires_at  timestamptz NOT NULL,
    used_at     timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS tenant_user_passkeys (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         uuid NOT NULL REFERENCES tenant_users(id) ON DELETE CASCADE,
    credential_id   text NOT NULL UNIQUE,
    public_key_spki text NOT NULL,
    sign_count      bigint NOT NULL DEFAULT 0,
    name            text NOT NULL DEFAULT 'Passkey',
    created_at      timestamptz NOT NULL DEFAULT now(),
    last_used_at    timestamptz
);
CREATE INDEX IF NOT EXISTS tenant_user_passkeys_user_idx ON tenant_user_passkeys(user_id);

CREATE TABLE IF NOT EXISTS webauthn_challenges (
    challenge   text PRIMARY KEY,
    user_id     uuid REFERENCES tenant_users(id) ON DELETE CASCADE,
    purpose     text NOT NULL CHECK (purpose IN ('register','authenticate')),
    expires_at  timestamptz NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS admin_operators (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name         text NOT NULL,
    email        text NOT NULL,
    role         text NOT NULL DEFAULT 'operator' CHECK (role IN ('operator','superadmin')),
    token_hash   text NOT NULL UNIQUE,
    active       boolean NOT NULL DEFAULT true,
    created_at   timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz
);

CREATE TABLE IF NOT EXISTS admin_audit_log (
    id            bigserial PRIMARY KEY,
    operator_id   uuid REFERENCES admin_operators(id) ON DELETE SET NULL,
    operator_name text NOT NULL DEFAULT '',
    action        text NOT NULL DEFAULT '',
    path          text NOT NULL DEFAULT '',
    method        text NOT NULL DEFAULT '',
    ip            text NOT NULL DEFAULT '',
    detail        text NOT NULL DEFAULT '',
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS admin_audit_log_created_idx ON admin_audit_log(created_at DESC);

-- N2: NZ Privacy Act 2020 & AU Privacy / Call-Recording Compliance Completion.
ALTER TABLE privacy_requests ADD COLUMN IF NOT EXISTS phone text NOT NULL DEFAULT '';
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS retention_days_messages integer NOT NULL DEFAULT 365;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS retention_days_leads integer NOT NULL DEFAULT 730;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS retention_days_outbox integer NOT NULL DEFAULT 180;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS retention_days_email_drafts integer NOT NULL DEFAULT 365;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS call_recording_consent_mode text NOT NULL DEFAULT 'opt_out';
ALTER TABLE tenants DROP CONSTRAINT IF EXISTS tenants_call_recording_consent_mode_check;
ALTER TABLE tenants ADD CONSTRAINT tenants_call_recording_consent_mode_check
    CHECK (call_recording_consent_mode IN ('opt_out', 'strict_opt_in'));

CREATE TABLE IF NOT EXISTS privacy_breaches (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    title           text NOT NULL,
    severity        text NOT NULL DEFAULT 'medium' CHECK (severity IN ('low','medium','high','critical')),
    description     text NOT NULL DEFAULT '',
    affected_count  integer NOT NULL DEFAULT 0,
    status          text NOT NULL DEFAULT 'open' CHECK (status IN ('open','investigating','notified_opc','closed')),
    detected_at     timestamptz NOT NULL DEFAULT now(),
    due_72h_at      timestamptz NOT NULL DEFAULT (now() + interval '72 hours'),
    notified_at     timestamptz,
    created_by      text NOT NULL DEFAULT '',
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS privacy_breaches_tenant_idx ON privacy_breaches(tenant_id, created_at DESC);

CREATE TABLE IF NOT EXISTS privacy_audit_log (
    id          bigserial PRIMARY KEY,
    tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    actor       text NOT NULL DEFAULT '',
    action      text NOT NULL,
    subject     text NOT NULL DEFAULT '',
    detail      jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS privacy_audit_log_tenant_idx ON privacy_audit_log(tenant_id, created_at DESC);

-- N14: Voice operational essentials (business-hours routing, caller blocklist, warm transfers).
CREATE TABLE IF NOT EXISTS tenant_voice_routing (
    tenant_id           uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    business_hours      jsonb NOT NULL DEFAULT '{}'::jsonb,
    timezone            text NOT NULL DEFAULT 'Pacific/Auckland',
    during_hours_action text NOT NULL DEFAULT 'ai_only'
                        CHECK (during_hours_action IN ('ring_owner_then_ai','ai_only','ring_owner_only')),
    after_hours_action  text NOT NULL DEFAULT 'ai_only'
                        CHECK (after_hours_action IN ('ai_only','voicemail')),
    ring_owner_number   text NOT NULL DEFAULT '',
    ring_seconds        integer NOT NULL DEFAULT 15,
    spam_max_calls_10m  integer NOT NULL DEFAULT 0,
    updated_at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS voice_caller_blocklist (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    phone_pattern text NOT NULL,
    reason        text NOT NULL DEFAULT '',
    source        text NOT NULL DEFAULT 'owner' CHECK (source IN ('owner','auto_spam')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, phone_pattern)
);
CREATE INDEX IF NOT EXISTS voice_caller_blocklist_tenant_idx ON voice_caller_blocklist(tenant_id);

CREATE TABLE IF NOT EXISTS voice_warm_transfers (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    call_sid      text NOT NULL,
    target_number text NOT NULL,
    brief         text NOT NULL DEFAULT '',
    initiated_by  text NOT NULL DEFAULT '',
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS voice_warm_transfers_tenant_idx ON voice_warm_transfers(tenant_id, created_at DESC);

-- N13: Hybrid search full-text column + GIN index, RAG relevance threshold, scheduled re-crawl.
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS content_tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('english', coalesce(title, '') || ' ' || coalesce(content, ''))) STORED;
CREATE INDEX IF NOT EXISTS chunks_content_tsv_idx ON chunks USING GIN (content_tsv);
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS crawl_interval_hours integer NOT NULL DEFAULT 0;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS last_crawled_at timestamptz;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS rag_min_score double precision NOT NULL DEFAULT 0.25;

-- N6 remainder: two-way Google Calendar pull timestamp.
ALTER TABLE calendar_connections ADD COLUMN IF NOT EXISTS last_pulled_at timestamptz;

-- N10 remainder: per-tenant DKIM keys, email attachment byte storage, Gmail/M365 send-as OAuth.
CREATE TABLE IF NOT EXISTS tenant_email_dkim (
    tenant_id       uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    domain          text NOT NULL,
    selector        text NOT NULL DEFAULT 'concierge',
    public_txt      text NOT NULL,
    private_key_enc text NOT NULL,
    verified        boolean NOT NULL DEFAULT false,
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS email_attachments (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id    uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    draft_id     bigint REFERENCES email_drafts(id) ON DELETE CASCADE,
    filename     text NOT NULL,
    content_type text NOT NULL DEFAULT 'application/octet-stream',
    size_bytes   integer NOT NULL,
    sha256       text NOT NULL,
    data         bytea NOT NULL CHECK (octet_length(data) <= 10485760),
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS email_attachments_draft_idx ON email_attachments(tenant_id, draft_id);

CREATE TABLE IF NOT EXISTS tenant_email_oauth (
    tenant_id       uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    provider        text NOT NULL CHECK (provider IN ('gmail','m365')),
    status          text NOT NULL DEFAULT 'disconnected',
    email_address   text NOT NULL DEFAULT '',
    credentials_enc text NOT NULL DEFAULT '',
    updated_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, provider)
);

-- N12: Customer satisfaction (CSAT) responses for analytics reporting.
CREATE TABLE IF NOT EXISTS csat_responses (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    conversation_id uuid REFERENCES conversations(id) ON DELETE SET NULL,
    channel         text NOT NULL DEFAULT 'chat',
    rating          smallint NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment         text NOT NULL DEFAULT '',
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS csat_responses_tenant_idx ON csat_responses(tenant_id, created_at DESC);

-- N8: Tenant Stripe Connect online payments & deposit/balance payment tracking.
CREATE TABLE IF NOT EXISTS tenant_stripe_connect (
    tenant_id         uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    stripe_account_id text NOT NULL DEFAULT '',
    charges_enabled   boolean NOT NULL DEFAULT false,
    payouts_enabled   boolean NOT NULL DEFAULT false,
    status            text NOT NULL DEFAULT 'disconnected',
    connected_at      timestamptz,
    updated_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS invoice_payments (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id         uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    invoice_id        uuid NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    kind              text NOT NULL DEFAULT 'full' CHECK (kind IN ('deposit','balance','full','partial')),
    method            text NOT NULL DEFAULT 'stripe' CHECK (method IN ('stripe','bank_transfer')),
    amount_cents      bigint NOT NULL,
    currency          text NOT NULL DEFAULT 'NZD',
    stripe_session_id text NOT NULL DEFAULT '',
    status            text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','paid','failed','refunded')),
    paid_at           timestamptz,
    created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS invoice_payments_invoice_idx ON invoice_payments(tenant_id, invoice_id);

-- N7: WhatsApp Business, Facebook Messenger, and Instagram DM inbound & outbound.
CREATE TABLE IF NOT EXISTS tenant_meta_channels (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id          uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    channel            text NOT NULL CHECK (channel IN ('whatsapp','messenger','instagram')),
    external_id        text NOT NULL,
    page_id            text NOT NULL DEFAULT '',
    waba_id            text NOT NULL DEFAULT '',
    display_name       text NOT NULL DEFAULT '',
    social_account_id  text NOT NULL DEFAULT '',
    webhook_subscribed boolean NOT NULL DEFAULT false,
    access_token_enc   text NOT NULL,
    enabled            boolean NOT NULL DEFAULT true,
    created_at         timestamptz NOT NULL DEFAULT now(),
    UNIQUE (channel, external_id)
);

CREATE TABLE IF NOT EXISTS meta_inbound_messages (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id           uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    channel             text NOT NULL CHECK (channel IN ('whatsapp','messenger','instagram')),
    channel_external_id text NOT NULL DEFAULT '',
    external_message_id text NOT NULL,
    sender_id           text NOT NULL,
    sender_name         text NOT NULL DEFAULT '',
    text                text NOT NULL DEFAULT '',
    template_name       text NOT NULL DEFAULT '',
    direction           text NOT NULL DEFAULT 'in' CHECK (direction IN ('in','out')),
    created_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (channel, external_message_id)
);
CREATE INDEX IF NOT EXISTS meta_inbound_messages_tenant_idx ON meta_inbound_messages(tenant_id, created_at DESC);

-- Tier 2 (H1, H2, H3, H5, H10, H11): uploads, GBP reviews, staff scheduling, custom CRM stages/tags, outbound AI calls, partner RBAC.
CREATE TABLE IF NOT EXISTS chat_uploads (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id    uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    session_id   text NOT NULL DEFAULT '',
    filename     text NOT NULL,
    content_type text NOT NULL,
    size_bytes   integer NOT NULL,
    sha256       text NOT NULL,
    data         bytea NOT NULL CHECK (octet_length(data) <= 5242880),
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS chat_uploads_tenant_idx ON chat_uploads(tenant_id, created_at DESC);

CREATE TABLE IF NOT EXISTS gbp_reviews (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id          uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    external_review_id text NOT NULL,
    reviewer_name      text NOT NULL DEFAULT '',
    rating             smallint NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment            text NOT NULL DEFAULT '',
    ai_draft_reply     text NOT NULL DEFAULT '',
    reply_status       text NOT NULL DEFAULT 'pending' CHECK (reply_status IN ('pending','approved','posted','ignored')),
    replied_at         timestamptz,
    created_at         timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, external_review_id)
);

CREATE TABLE IF NOT EXISTS staff_resources (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name           text NOT NULL,
    email          text NOT NULL DEFAULT '',
    service_types  jsonb NOT NULL DEFAULT '[]'::jsonb,
    slot_minutes   integer NOT NULL DEFAULT 30,
    buffer_minutes integer NOT NULL DEFAULT 10,
    active         boolean NOT NULL DEFAULT true,
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS tenant_crm_stages (
    id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    slug      text NOT NULL,
    label     text NOT NULL,
    position  integer NOT NULL DEFAULT 0,
    colour    text NOT NULL DEFAULT '#6366f1',
    UNIQUE (tenant_id, slug)
);

CREATE TABLE IF NOT EXISTS contact_tags (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    case_id    uuid NOT NULL REFERENCES customer_cases(id) ON DELETE CASCADE,
    tag        text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, case_id, tag)
);

CREATE TABLE IF NOT EXISTS outbound_ai_calls (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id    uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    to_number    text NOT NULL,
    purpose      text NOT NULL DEFAULT 'booking_confirmation',
    script_notes text NOT NULL DEFAULT '',
    status       text NOT NULL DEFAULT 'queued',
    initiated_by text NOT NULL DEFAULT '',
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS partner_accounts (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name       text NOT NULL,
    email      text NOT NULL,
    token_hash text NOT NULL UNIQUE,
    active     boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS partner_tenant_links (
    partner_id uuid NOT NULL REFERENCES partner_accounts(id) ON DELETE CASCADE,
    tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    role       text NOT NULL DEFAULT 'viewer' CHECK (role IN ('viewer','editor','owner')),
    PRIMARY KEY (partner_id, tenant_id)
);

-- Unified Concierge social publishing module (migrated from legacy standalone social service)
CREATE TABLE IF NOT EXISTS social_customers (
    slug             text PRIMARY KEY,
    name             text NOT NULL,
    rules            jsonb NOT NULL DEFAULT '{}'::jsonb,
    approval_contact text NOT NULL DEFAULT '',
    created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS social_accounts (
    id              text PRIMARY KEY,
    customer_slug   text NOT NULL REFERENCES social_customers(slug) ON DELETE CASCADE,
    network         text NOT NULL,
    external_id     text NOT NULL,
    display_name    text NOT NULL DEFAULT '',
    token_enc       text NOT NULL,
    refresh_enc     text,
    granted_scopes  text NOT NULL DEFAULT '',
    metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
    authorized_at   timestamptz NOT NULL DEFAULT now(),
    disconnected_at timestamptz,
    expires_at      timestamptz,
    needs_reauth    boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (customer_slug, network, external_id)
);
ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS metadata jsonb NOT NULL DEFAULT '{}'::jsonb;
CREATE INDEX IF NOT EXISTS idx_social_accounts_customer ON social_accounts(customer_slug);

CREATE TABLE IF NOT EXISTS social_meta_sessions (
    customer_slug          text PRIMARY KEY REFERENCES social_customers(slug) ON DELETE CASCADE,
    meta_user_id           text NOT NULL DEFAULT '',
    meta_user_name         text NOT NULL DEFAULT '',
    user_token_enc         text NOT NULL,
    granted_scopes         text NOT NULL DEFAULT '',
    expires_at             timestamptz,
    selected_business_id   text NOT NULL DEFAULT '',
    selected_business_name text NOT NULL DEFAULT '',
    updated_at             timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS social_oauth_pending (
    state_hash    text PRIMARY KEY,
    customer_slug text NOT NULL REFERENCES social_customers(slug) ON DELETE CASCADE,
    network       text NOT NULL,
    verifier_enc  text NOT NULL,
    expires_at    timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_social_oauth_pending_exp ON social_oauth_pending(expires_at);

CREATE TABLE IF NOT EXISTS social_posts (
    id                text PRIMARY KEY,
    customer_slug     text NOT NULL REFERENCES social_customers(slug) ON DELETE CASCADE,
    content           text NOT NULL,
    link              text NOT NULL DEFAULT '',
    hashtags          text NOT NULL DEFAULT '',
    account_ids       jsonb NOT NULL DEFAULT '[]'::jsonb,
    media             jsonb NOT NULL DEFAULT '[]'::jsonb,
    options           jsonb NOT NULL DEFAULT '{}'::jsonb,
    status            text NOT NULL DEFAULT 'draft',
    scheduled_at      timestamptz,
    revision          integer NOT NULL DEFAULT 1,
    approved_revision integer,
    attempts          integer NOT NULL DEFAULT 0,
    last_error        text,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_social_posts_due ON social_posts(status, scheduled_at);
CREATE INDEX IF NOT EXISTS idx_social_posts_customer ON social_posts(customer_slug, created_at DESC);

CREATE TABLE IF NOT EXISTS social_approvals (
    token_hash    text PRIMARY KEY,
    customer_slug text NOT NULL,
    post_id       text NOT NULL REFERENCES social_posts(id) ON DELETE CASCADE,
    revision      integer NOT NULL,
    scheduled_at  timestamptz,
    expires_at    timestamptz NOT NULL,
    used          boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS idx_social_approvals_post ON social_approvals(post_id);

CREATE TABLE IF NOT EXISTS social_post_results (
    post_id          text NOT NULL REFERENCES social_posts(id) ON DELETE CASCADE,
    account_id       text NOT NULL,
    external_post_id text,
    external_url     text,
    error            text,
    ok               boolean NOT NULL,
    at               timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (post_id, account_id, ok)
);

CREATE TABLE IF NOT EXISTS social_events (
    id            bigserial PRIMARY KEY,
    at            timestamptz NOT NULL DEFAULT now(),
    customer_slug text NOT NULL,
    post_id       text,
    kind          text NOT NULL,
    detail        text NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_social_events_customer ON social_events(customer_slug, at DESC);

CREATE TABLE IF NOT EXISTS social_media_assets (
    id               text PRIMARY KEY,
    customer_slug    text NOT NULL,
    kind             text NOT NULL,
    mime             text NOT NULL,
    bytes            bigint NOT NULL,
    width            integer NOT NULL DEFAULT 0,
    height           integer NOT NULL DEFAULT 0,
    duration_seconds double precision NOT NULL DEFAULT 0,
    storage_path     text NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_social_media_customer ON social_media_assets(customer_slug);

CREATE TABLE IF NOT EXISTS onboarding_progress (
    tenant_id        uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    completed_steps  jsonb NOT NULL DEFAULT '[]'::jsonb,
    current_stage    integer NOT NULL DEFAULT 1,
    launched_at      timestamptz,
    updated_at       timestamptz NOT NULL DEFAULT now()
);
-- Set the first time the Studio runs as an app installed on a phone (Jo, 2026-12-04): until then the
-- owner's first screen is "put Concierge on your phone". Asked of the business, not the browser.
ALTER TABLE onboarding_progress ADD COLUMN IF NOT EXISTS app_installed_at timestamptz;
ALTER TABLE onboarding_progress ADD COLUMN IF NOT EXISTS widget_last_seen_at timestamptz;
ALTER TABLE onboarding_progress ADD COLUMN IF NOT EXISTS widget_seen_origin text;

-- Contacts: tags and saved views (smart lists), 2026-12-04.
ALTER TABLE customer_cases ADD COLUMN IF NOT EXISTS tags text[] NOT NULL DEFAULT '{}';
CREATE INDEX IF NOT EXISTS customer_cases_tags_idx ON customer_cases USING gin (tags);
CREATE TABLE IF NOT EXISTS saved_views (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    scope      text NOT NULL DEFAULT 'contacts',
    name       text NOT NULL,
    filters    jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, scope, name)
);

-- Inbox: starred conversations (shared by the whole team), 2026-12-04.
CREATE TABLE IF NOT EXISTS starred_items (
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    item_key  text NOT NULL,
    starred_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, item_key)
);

-- Recurring invoices (repeat an issued invoice on a schedule), 2026-12-04.
CREATE TABLE IF NOT EXISTS invoice_schedules (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    source_invoice_id uuid NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    every       text NOT NULL CHECK (every IN ('weekly','fortnightly','monthly','quarterly','yearly')),
    next_on     date NOT NULL,
    runs        integer NOT NULL DEFAULT 0,
    max_runs    integer,
    active      boolean NOT NULL DEFAULT true,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS invoice_schedules_due_idx ON invoice_schedules(next_on) WHERE active;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS schedule_id uuid;

-- Reviews: owner can log reviews by hand and choose which show on the website widget, 2026-12-04.
ALTER TABLE gbp_reviews ADD COLUMN IF NOT EXISTS show_on_site boolean NOT NULL DEFAULT false;
ALTER TABLE gbp_reviews ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT 'google';

-- Recurring social posts: each due date makes ONE draft for the owner to approve; never publishes by itself. 2026-12-04.
CREATE TABLE IF NOT EXISTS social_series (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_slug text NOT NULL REFERENCES social_customers(slug) ON DELETE CASCADE,
    content       text NOT NULL,
    link          text NOT NULL DEFAULT '',
    hashtags      text NOT NULL DEFAULT '',
    account_ids   jsonb NOT NULL DEFAULT '[]'::jsonb,
    every         text NOT NULL CHECK (every IN ('weekly','fortnightly','monthly','quarterly','yearly')),
    next_on       date NOT NULL,
    runs          integer NOT NULL DEFAULT 0,
    max_runs      integer,
    active        boolean NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS social_series_due_idx ON social_series(next_on) WHERE active;

-- Workflows: "when X happens (optionally if Y), after N minutes do Z". Sends go through the outbox only. 2026-12-04.
CREATE TABLE IF NOT EXISTS workflows (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name       text NOT NULL,
    trigger    text NOT NULL,
    conditions jsonb NOT NULL DEFAULT '{}'::jsonb,
    actions    jsonb NOT NULL DEFAULT '[]'::jsonb,
    active     boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);
-- v2 (2026-12-05): more triggers; validated in app/workflows.py, so drop the old two-value check.
ALTER TABLE workflows DROP CONSTRAINT IF EXISTS workflows_trigger_check;
CREATE INDEX IF NOT EXISTS workflows_tenant_idx ON workflows(tenant_id, trigger) WHERE active;

-- Form builder: owner-defined public forms; each submission becomes a lead (channel 'form'). 2026-12-04.
CREATE TABLE IF NOT EXISTS forms (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name            text NOT NULL,
    fields          jsonb NOT NULL DEFAULT '[]'::jsonb,
    success_message text NOT NULL DEFAULT 'Thanks, we got your message and will be in touch.',
    active          boolean NOT NULL DEFAULT true,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS forms_tenant_idx ON forms(tenant_id, created_at DESC);

-- Call tracking: the owner labels each number they already own with the marketing source it is published under
-- (Google Ads, flyer, van...). Calls and the enquiries they create are attributed to the number dialled. 2026-12-04.
ALTER TABLE phone_numbers ADD COLUMN IF NOT EXISTS source_label text NOT NULL DEFAULT '';

-- Custom fields on contacts (customer_cases): owner-defined typed fields; values live in customer_cases.custom. 2026-12-04.
CREATE TABLE IF NOT EXISTS custom_field_defs (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    key        text NOT NULL,
    label      text NOT NULL,
    type       text NOT NULL CHECK (type IN ('text','number','date','select','checkbox')),
    options    jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, key)
);
ALTER TABLE customer_cases ADD COLUMN IF NOT EXISTS custom jsonb NOT NULL DEFAULT '{}'::jsonb;

-- Round-robin lead assignment: new leads rotate across active editors/owners who are in the rotation. 2026-12-04.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS lead_round_robin boolean NOT NULL DEFAULT false;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS round_robin_last uuid;
ALTER TABLE tenant_users ADD COLUMN IF NOT EXISTS in_rotation boolean NOT NULL DEFAULT true;

-- Voicemail delivery: how the owner wants a voicemail (as words) sent to them. auto = the usual alert route (email first). 2026-12-04.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS voicemail_delivery text NOT NULL DEFAULT 'auto' CHECK (voicemail_delivery IN ('auto','email','sms'));

-- What the customer actually asked for, kept as data (not only buried in the message text). 2026-12-04.
ALTER TABLE leads ADD COLUMN IF NOT EXISTS category text NOT NULL DEFAULT '';            -- question|quote|booking|complaint|callback|other
ALTER TABLE leads ADD COLUMN IF NOT EXISTS contact_preference text NOT NULL DEFAULT '';  -- call|sms|email
ALTER TABLE leads ADD COLUMN IF NOT EXISTS callback_requested boolean NOT NULL DEFAULT false;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS callback_when text NOT NULL DEFAULT '';

-- E-sign contracts (standalone agreements signed by link), 2026-12-05.
CREATE TABLE IF NOT EXISTS contracts (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id    uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    lead_id      uuid REFERENCES leads(id) ON DELETE SET NULL,
    title        text NOT NULL,
    body         text NOT NULL,
    body_hash    text NOT NULL,
    signer_name  text NOT NULL,
    signer_email text NOT NULL DEFAULT '',
    status       text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','sent','signed','void')),
    public_token text NOT NULL UNIQUE,
    sent_at      timestamptz,
    signed_at    timestamptz,
    signed_name  text NOT NULL DEFAULT '',
    signed_ip    text NOT NULL DEFAULT '',
    signed_ua    text NOT NULL DEFAULT '',
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS contracts_tenant_idx ON contracts(tenant_id, created_at DESC);

-- Voicemail drops (consent-gated, off unless VOICEMAIL_DROPS_ENABLED), 2026-12-05.
CREATE TABLE IF NOT EXISTS voicemail_recordings (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name       text NOT NULL,
    script     text NOT NULL DEFAULT '',
    audio_url  text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS voicemail_drops (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    lead_id       uuid REFERENCES leads(id) ON DELETE SET NULL,
    recording_id  uuid NOT NULL REFERENCES voicemail_recordings(id) ON DELETE CASCADE,
    to_number     text NOT NULL,
    status        text NOT NULL DEFAULT 'queued',
    reason        text NOT NULL DEFAULT '',
    source        text NOT NULL DEFAULT 'owner',
    call_sid      text NOT NULL DEFAULT '',
    answered_by   text NOT NULL DEFAULT '',
    scheduled_for timestamptz NOT NULL,
    placed_at     timestamptz,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS voicemail_drops_due_idx ON voicemail_drops(scheduled_for) WHERE status='queued';
CREATE INDEX IF NOT EXISTS voicemail_drops_tenant_idx ON voicemail_drops(tenant_id, to_number, created_at DESC);

-- A2P 10DLC registration answers and status (we hold and check them; the owner submits to the provider), 2026-12-05.
CREATE TABLE IF NOT EXISTS a2p_registrations (
    tenant_id            uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    legal_name           text NOT NULL DEFAULT '',
    business_type        text NOT NULL DEFAULT '',
    tax_id               text NOT NULL DEFAULT '',
    website              text NOT NULL DEFAULT '',
    address              text NOT NULL DEFAULT '',
    contact_name         text NOT NULL DEFAULT '',
    contact_email        text NOT NULL DEFAULT '',
    contact_phone        text NOT NULL DEFAULT '',
    use_case             text NOT NULL DEFAULT '',
    campaign_description text NOT NULL DEFAULT '',
    sample_messages      jsonb NOT NULL DEFAULT '[]'::jsonb,
    opt_in_description   text NOT NULL DEFAULT '',
    opt_in_url           text NOT NULL DEFAULT '',
    privacy_url          text NOT NULL DEFAULT '',
    terms_url            text NOT NULL DEFAULT '',
    status               text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','submitted','approved')),
    provider_ref         text NOT NULL DEFAULT '',
    rejection_reason     text NOT NULL DEFAULT '',
    updated_at           timestamptz NOT NULL DEFAULT now()
);

-- AI review replies: manual (default) | draft (every new review gets a draft) | auto_positive (safe 4-5 star replies auto-approved for the widget), 2026-12-05.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS review_reply_mode text NOT NULL DEFAULT 'manual';

-- Recurring invoices can email each new copy to the customer (off unless the owner ticks it), 2026-12-05.
ALTER TABLE invoice_schedules ADD COLUMN IF NOT EXISTS auto_send boolean NOT NULL DEFAULT false;

-- Gift cards: a code with a balance the owner issues, emails, and draws down. Not a payment processor; the ledger records every change. 2026-12-05.
CREATE TABLE IF NOT EXISTS gift_cards (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    code            text NOT NULL,
    initial_cents   integer NOT NULL CHECK (initial_cents > 0),
    balance_cents   integer NOT NULL CHECK (balance_cents >= 0),
    currency        text NOT NULL DEFAULT 'NZD',
    recipient_name  text NOT NULL DEFAULT '',
    recipient_email text NOT NULL DEFAULT '',
    note            text NOT NULL DEFAULT '',
    status          text NOT NULL DEFAULT 'active' CHECK (status IN ('active','void')),
    expires_on      date,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, code)
);
CREATE TABLE IF NOT EXISTS gift_card_ledger (
    id           bigserial PRIMARY KEY,
    tenant_id    uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    card_id      uuid NOT NULL REFERENCES gift_cards(id) ON DELETE CASCADE,
    change_cents integer NOT NULL,
    reason       text NOT NULL DEFAULT '',
    created_by   text NOT NULL DEFAULT '',
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- Newsletter builder: block content for an email campaign (NULL = ordinary text campaign), 2026-12-05.
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS blocks jsonb;
-- Self-serve newsletter switch: the owner attests they hold marketing consent; an operator switching campaigns off locks it, 2026-12-05.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS campaigns_attested_at timestamptz;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS campaigns_attested_by text NOT NULL DEFAULT '';
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS campaigns_locked boolean NOT NULL DEFAULT false;

-- WhatsApp business-initiated template messages to leads who opted in to WhatsApp, 2026-12-05.
ALTER TABLE leads ADD COLUMN IF NOT EXISTS consent_whatsapp boolean NOT NULL DEFAULT false;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS consent_whatsapp_basis text NOT NULL DEFAULT '';
ALTER TABLE leads ADD COLUMN IF NOT EXISTS consent_whatsapp_at timestamptz;
CREATE TABLE IF NOT EXISTS whatsapp_outbound (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id           uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    lead_id             uuid REFERENCES leads(id) ON DELETE SET NULL,
    to_number           text NOT NULL,
    template_name       text NOT NULL,
    language            text NOT NULL DEFAULT 'en',
    variables           jsonb NOT NULL DEFAULT '[]'::jsonb,
    status              text NOT NULL DEFAULT 'queued',
    reason              text NOT NULL DEFAULT '',
    source              text NOT NULL DEFAULT 'owner',
    dedupe_key          text,
    external_message_id text NOT NULL DEFAULT '',
    send_at             timestamptz NOT NULL,
    sent_at             timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS whatsapp_outbound_dedupe_idx ON whatsapp_outbound(dedupe_key) WHERE dedupe_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS whatsapp_outbound_due_idx ON whatsapp_outbound(send_at) WHERE status='queued';

-- Add-ons catalogue entitlements (a switch, not a purchase; see app/addons.py), 2026-12-05.
CREATE TABLE IF NOT EXISTS tenant_addons (
    tenant_id    uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    addon_key    text NOT NULL,
    status       text NOT NULL DEFAULT 'requested' CHECK (status IN ('requested','enabled','disabled')),
    requested_at timestamptz NOT NULL DEFAULT now(),
    enabled_at   timestamptz,
    approved_by  text NOT NULL DEFAULT '',
    enabled_by   text NOT NULL DEFAULT '',
    PRIMARY KEY (tenant_id, addon_key)
);

-- Jobs / work orders between quote and invoice, 2026-12-06.
CREATE TABLE IF NOT EXISTS jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    number integer NOT NULL,
    title text NOT NULL,
    address text NOT NULL DEFAULT '',
    assignee text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled','in_progress','done','cancelled')),
    scheduled_at timestamptz,
    notes text NOT NULL DEFAULT '',
    contact jsonb NOT NULL DEFAULT '{}'::jsonb,
    case_id uuid REFERENCES customer_cases(id) ON DELETE SET NULL,
    quotation_id uuid REFERENCES quotations(id) ON DELETE SET NULL,
    appointment_id uuid REFERENCES appointments(id) ON DELETE SET NULL,
    invoice_id uuid REFERENCES invoices(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    done_at timestamptz,
    UNIQUE (tenant_id, number)
);
CREATE UNIQUE INDEX IF NOT EXISTS jobs_one_per_quote ON jobs(quotation_id) WHERE quotation_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS jobs_tenant_idx ON jobs(tenant_id, created_at DESC);
CREATE TABLE IF NOT EXISTS job_photos (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    job_id uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    content_type text NOT NULL,
    caption text NOT NULL DEFAULT '',
    data bytea NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS job_photos_job_idx ON job_photos(job_id);

-- Customer portal (passwordless), 2026-12-06. Only hashes of tokens are stored.
CREATE TABLE IF NOT EXISTS portal_links (
    token_hash text PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    case_id uuid NOT NULL REFERENCES customer_cases(id) ON DELETE CASCADE,
    email text NOT NULL,
    expires_at timestamptz NOT NULL,
    used_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS portal_links_rate_idx ON portal_links(tenant_id, email, created_at);
CREATE TABLE IF NOT EXISTS portal_sessions (
    token_hash text PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    case_id uuid NOT NULL REFERENCES customer_cases(id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Owner-configured dashboard widgets (order + hidden), per business, 2026-12-06.
CREATE TABLE IF NOT EXISTS dashboard_layouts (
    tenant_id uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    widgets jsonb NOT NULL DEFAULT '[]'::jsonb,
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Starter packs (industry snapshots, structure only), 2026-12-06: owner-chosen labels for the five pipeline stages.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS stage_labels jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS starter_pack text NOT NULL DEFAULT '';

-- Surveys, quizzes and conditional logic on the form builder, 2026-12-06.
ALTER TABLE forms ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'form';
ALTER TABLE forms ADD COLUMN IF NOT EXISTS pass_mark integer;
ALTER TABLE forms ADD COLUMN IF NOT EXISTS show_results boolean NOT NULL DEFAULT true;
CREATE TABLE IF NOT EXISTS form_responses (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    form_id uuid NOT NULL REFERENCES forms(id) ON DELETE CASCADE,
    answers jsonb NOT NULL DEFAULT '{}'::jsonb,
    score integer,
    max_score integer,
    contact_email text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS form_responses_form_idx ON form_responses(form_id, created_at DESC);

-- Agency / sub-account mode, 2026-12-06. An agency is a business (its home tenant) that manages client tenants.
-- Access is by delegate users inside each client tenant, created on switch and removed on unlink.
CREATE TABLE IF NOT EXISTS agencies (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    home_tenant_id uuid NOT NULL UNIQUE REFERENCES tenants(id) ON DELETE CASCADE,
    name text NOT NULL,
    brand_name text NOT NULL DEFAULT '',
    logo_url text NOT NULL DEFAULT '',
    accent text NOT NULL DEFAULT '',
    custom_domain text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS agency_clients (
    agency_id uuid NOT NULL REFERENCES agencies(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL UNIQUE REFERENCES tenants(id) ON DELETE CASCADE,
    added_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (agency_id, tenant_id)
);
ALTER TABLE tenant_users ADD COLUMN IF NOT EXISTS delegated_agency uuid REFERENCES agencies(id) ON DELETE CASCADE;
ALTER TABLE tenant_sessions ADD COLUMN IF NOT EXISTS delegated_by uuid REFERENCES tenant_users(id) ON DELETE CASCADE;

-- Durable agent runs (2026-12-07): resumable, budgeted AI work with role profiles.
CREATE TABLE IF NOT EXISTS agent_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    profile text NOT NULL,
    title text NOT NULL,
    task text NOT NULL,
    status text NOT NULL DEFAULT 'queued',
    budget_minutes integer NOT NULL DEFAULT 10,
    budget_rounds integer NOT NULL DEFAULT 20,
    used_seconds double precision NOT NULL DEFAULT 0,
    rounds integer NOT NULL DEFAULT 0,
    checkpoint jsonb NOT NULL DEFAULT '{}'::jsonb,
    result text NOT NULL DEFAULT '',
    error text NOT NULL DEFAULT '',
    steer text NOT NULL DEFAULT '',
    created_by uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);
CREATE INDEX IF NOT EXISTS agent_runs_tenant_idx ON agent_runs(tenant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS agent_runs_live_idx ON agent_runs(status) WHERE status IN ('queued','running');

CREATE TABLE IF NOT EXISTS agent_steps (
    id bigserial PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    run_id uuid NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
    seq integer NOT NULL,
    kind text NOT NULL,
    summary text NOT NULL DEFAULT '',
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS agent_steps_run_idx ON agent_steps(run_id, seq);

-- Time-based owner routines (2026-12-07): weekly/monthly/interval/one-off triggers in the
-- business timezone, quiet hours, and an action that creates a to-do or starts an agent run.
CREATE TABLE IF NOT EXISTS routines (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name text NOT NULL,
    trigger jsonb NOT NULL,
    action jsonb NOT NULL,
    enabled boolean NOT NULL DEFAULT true,
    quiet jsonb NOT NULL DEFAULT '{}'::jsonb,
    next_run_at timestamptz,
    last_run_at timestamptz,
    last_result text NOT NULL DEFAULT '',
    last_error text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS routines_due_idx ON routines(next_run_at) WHERE enabled;
CREATE INDEX IF NOT EXISTS routines_tenant_idx ON routines(tenant_id, created_at DESC);

-- Undo log for changes made by AI runs and routines (2026-12-07). Only reversible, explicitly
-- supported kinds are recorded; the target row is re-checked before the undo runs.
CREATE TABLE IF NOT EXISTS undo_log (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    actor text NOT NULL DEFAULT 'agent',
    label text NOT NULL,
    kind text NOT NULL,
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    undone_at timestamptz,
    undone_by text NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS undo_log_tenant_idx ON undo_log(tenant_id, created_at DESC);

-- Cross-process leases for agent runs (2026-12-07). A run is owned by one API process at a time;
-- an expired lease lets another process resume it from the checkpoint after a crash.
ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS lease_owner text NOT NULL DEFAULT '';
ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS lease_until timestamptz;
ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS attempts integer NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS agent_runs_lease_idx ON agent_runs(lease_until) WHERE status IN ('queued','running');
-- Licence periods are independent of the customer's own pause and of unverified subscription updates.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_mode text;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_until timestamptz;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_lock text NOT NULL DEFAULT '';
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_version bigint NOT NULL DEFAULT 0;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_features text[] NOT NULL DEFAULT ARRAY['concierge','voice','crm','seo','visibility','social','security','email','sms','reports','booking'];
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_limit integer;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_used integer NOT NULL DEFAULT 0;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS licence_fallback text NOT NULL DEFAULT '';
UPDATE tenants SET licence_mode=CASE WHEN billing_status='none' AND stripe_subscription_id IS NULL
    THEN CASE WHEN is_test OR slug IN ('trendi','trendi-support','trendibizz') THEN 'internal'
         ELSE 'review' END ELSE 'stripe' END,
    licence_until=CASE WHEN billing_status IN ('active','trialing') THEN billing_period_end END
    WHERE licence_mode IS NULL;
ALTER TABLE tenants ALTER COLUMN licence_mode SET NOT NULL;
ALTER TABLE tenants ALTER COLUMN licence_mode SET DEFAULT 'trial';
ALTER TABLE tenants ALTER COLUMN licence_until SET DEFAULT (now()+interval '168 hours');
ALTER TABLE tenants ALTER COLUMN licence_limit SET DEFAULT 100;

CREATE TABLE IF NOT EXISTS licence_trials (
    business text PRIMARY KEY, issued_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS licence_receipts (
    receipt text PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    paid_until timestamptz NOT NULL
);
ALTER TABLE checkout_intents ADD COLUMN IF NOT EXISTS claimed_session text;
ALTER TABLE checkout_intents ADD COLUMN IF NOT EXISTS upgrade_tenant uuid REFERENCES tenants(id) ON DELETE SET NULL;
UPDATE tenants SET licence_until=now()+interval '168 hours'
 WHERE licence_mode='review' AND licence_until IS NULL;
CREATE OR REPLACE FUNCTION licence_allowed(t tenants, feature text DEFAULT '') RETURNS boolean
LANGUAGE sql STABLE AS $$
 SELECT coalesce(t.licence_lock='' AND (
    t.licence_mode IN ('complimentary','internal') OR
    (t.licence_mode IN ('trial','manual','stripe','review') AND t.licence_until>statement_timestamp())
 ) AND (feature='' OR feature=ANY(t.licence_features)),false)
$$;
CREATE OR REPLACE FUNCTION licence_access(tid uuid, feature text DEFAULT '') RETURNS boolean
LANGUAGE sql STABLE AS $$
 SELECT coalesce((SELECT licence_allowed(t,feature) FROM tenants t WHERE t.id=tid),false)
$$;

CREATE TABLE IF NOT EXISTS trial_counter (
    singleton boolean PRIMARY KEY CHECK(singleton), last_number bigint NOT NULL
);
INSERT INTO trial_counter VALUES (true,1226) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS trial_offers (
    email text PRIMARY KEY, code_hash text UNIQUE NOT NULL,
    number bigint UNIQUE, issued timestamptz NOT NULL DEFAULT now(),
    activated timestamptz, tenant_id uuid UNIQUE REFERENCES tenants(id) ON DELETE SET NULL,
    product text NOT NULL CHECK(product IN ('seo','concierge'))
);
