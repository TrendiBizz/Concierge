-- Last 28 days of paid invoices. Each tenant uses only its earliest verified trial.
-- Count invoices separately from acquisition. Unknown is never treated as organic.
WITH entry AS (
 SELECT DISTINCT ON (tenant_id) tenant_id,created_at,
 substring(detail from ' source=([a-z]+)') AS channel,
 substring(detail from ' landing=([a-z0-9/-]+)$') AS landing
 FROM billing_events WHERE kind='licence_trial' AND detail LIKE 'Trial % activated via verified email%'
 ORDER BY tenant_id,created_at
)
SELECT coalesce(e.channel,'unknown') AS channel, coalesce(e.landing,'unknown') AS landing,
 i.currency,count(*) AS paid_invoices,sum(i.amount_cents) AS gross_cents
FROM platform_invoices i LEFT JOIN entry e ON e.tenant_id=i.tenant_id AND e.created_at<=i.paid_at
WHERE i.status='paid' AND i.paid_at>=now()-interval '28 days'
GROUP BY 1,2,3;
