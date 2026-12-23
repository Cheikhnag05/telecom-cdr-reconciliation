-- SQL Server version of 02_validate_and_dedup.sql
WITH typed AS (
    SELECT r.load_id, r.cdr_id, r.subscriber_id, r.service,
           TRY_CONVERT(datetime2(0), r.event_ts)       AS event_ts,
           TRY_CONVERT(int, r.duration_s)              AS duration_s,
           TRY_CONVERT(decimal(12, 2), r.volume_mb)    AS volume_mb,
           s.subscriber_id                             AS matched_subscriber
    FROM dbo.raw_cdr AS r
    LEFT JOIN dbo.dim_subscriber AS s ON s.subscriber_id = r.subscriber_id
),
checked AS (
    SELECT *,
           CASE
               WHEN event_ts IS NULL                         THEN 'bad_timestamp'
               WHEN duration_s IS NULL OR duration_s < 0     THEN 'negative_duration'
               WHEN volume_mb IS NULL OR volume_mb < 0       THEN 'bad_volume'
               WHEN service NOT IN ('voice', 'sms', 'data')  THEN 'unknown_service'
               WHEN matched_subscriber IS NULL               THEN 'unknown_subscriber'
           END AS rule_failed
    FROM typed
),
ranked AS (
    SELECT *,
           ROW_NUMBER() OVER (
               PARTITION BY cdr_id, CASE WHEN rule_failed IS NULL THEN 1 ELSE 0 END
               ORDER BY CAST(load_id AS bigint)
           ) AS copy_no
    FROM checked
)
SELECT load_id, cdr_id, subscriber_id, service, event_ts, duration_s, volume_mb,
       CASE WHEN rule_failed IS NOT NULL THEN rule_failed
            WHEN copy_no > 1             THEN 'dup_cdr' END AS reject_reason
INTO dbo.stg_cdr
FROM ranked;
