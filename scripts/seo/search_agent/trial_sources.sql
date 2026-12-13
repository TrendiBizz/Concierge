-- First landing per browser tab, supplied by the browser. No personal fields.
-- Only verified activations count. Unknown includes storage-disabled browsers.
SELECT coalesce(substring(detail from ' source=([a-z]+)'), 'unknown') AS channel,
       coalesce(substring(detail from ' landing=([a-z0-9/-]+)$'), 'unknown') AS landing,
       count(*) AS activations
FROM billing_events
WHERE kind = 'licence_trial' AND detail LIKE 'Trial % activated via verified email%'
  AND created_at >= now() - interval '28 days'
GROUP BY 1, 2 ORDER BY 3 DESC, 1, 2;
