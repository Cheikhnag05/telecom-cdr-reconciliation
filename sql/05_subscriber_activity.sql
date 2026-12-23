-- One row per subscriber: usage, refills, longest silence, and inactivity status.
CREATE OR REPLACE TABLE mart_subscriber AS
WITH as_of AS (SELECT CAST(MAX(event_ts) AS DATE) AS d FROM fct_cdr),
activity AS (
    SELECT subscriber_id, event_ts AS ts FROM fct_cdr
    UNION ALL
    SELECT subscriber_id, refill_ts FROM fct_refill
),
gaps AS (
    SELECT subscriber_id, ts,
           DATE_DIFF('day', LAG(ts) OVER (PARTITION BY subscriber_id ORDER BY ts), ts) AS gap_days
    FROM activity
),
last_seen AS (
    SELECT subscriber_id, MAX(ts) AS last_activity, MAX(gap_days) AS longest_gap_days
    FROM gaps GROUP BY subscriber_id
),
-- Aggregate each fact before joining. Joining first would multiply rows and inflate sums.
usage AS (
    SELECT subscriber_id,
           SUM(CASE WHEN service = 'voice' THEN duration_s ELSE 0 END) / 60.0 AS voice_minutes,
           SUM(CASE WHEN service = 'sms'   THEN 1 ELSE 0 END)                 AS sms,
           SUM(CASE WHEN service = 'data'  THEN volume_mb ELSE 0 END)         AS data_mb
    FROM fct_cdr GROUP BY subscriber_id
),
refill AS (
    SELECT subscriber_id, COUNT(*) AS refills, SUM(amount) AS refill_amount
    FROM fct_refill GROUP BY subscriber_id
)
SELECT s.subscriber_id, s.plan,
       ROUND(COALESCE(u.voice_minutes, 0), 1) AS voice_minutes,
       COALESCE(u.sms, 0) AS sms, COALESCE(u.data_mb, 0) AS data_mb,
       COALESCE(r.refills, 0) AS refills, COALESCE(r.refill_amount, 0) AS refill_amount,
       l.last_activity, l.longest_gap_days,
       CASE
           WHEN l.last_activity IS NULL                                               THEN 'no_activity'
           WHEN DATE_DIFF('day', CAST(l.last_activity AS DATE), a.d) >= 14            THEN 'inactive_14d'
           ELSE 'active'
       END AS activity_status
FROM dim_subscriber s
CROSS JOIN as_of a
LEFT JOIN last_seen l USING (subscriber_id)
LEFT JOIN usage     u USING (subscriber_id)
LEFT JOIN refill    r USING (subscriber_id);
