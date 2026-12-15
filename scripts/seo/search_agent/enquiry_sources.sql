SELECT entry_source, entry_landing, kind, count(*) AS enquiries,
       count(*) FILTER (WHERE status='contacted') AS contacted,
       count(*) FILTER (WHERE status='done') AS resolved
FROM site_enquiries WHERE created_at >= now()-interval '28 days'
AND status <> 'spam' GROUP BY 1,2,3 ORDER BY 4 DESC;
