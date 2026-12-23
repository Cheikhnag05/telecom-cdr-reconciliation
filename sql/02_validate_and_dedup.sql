-- Type each row, give every failing row exactly one reason, and keep the
-- first load of each cdr_id. Nothing is dropped silently:
-- raw rows = accepted rows + rejected rows.
CREATE OR REPLACE TABLE stg_cdr AS
WITH typed AS (
    SELECT r.load_id, r.cdr_id, r.subscriber_id, r.service,
           TRY_CAST(r.event_ts   AS TIMESTAMP)      AS event_ts,
           TRY_CAST(r.duration_s AS INTEGER)        AS duration_s,
           TRY_CAST(r.volume_mb  AS DECIMAL(12, 2)) AS volume_mb,
           s.subscriber_id IS NOT NULL              AS known_subscriber
    FROM raw_cdr r
    LEFT JOIN dim_subscriber s USING (subscriber_id)
),
checked AS (
    SELECT *,
           CASE
               WHEN event_ts IS NULL                              THEN 'bad_timestamp'
               WHEN duration_s IS NULL OR duration_s < 0          THEN 'negative_duration'
               WHEN volume_mb IS NULL OR volume_mb < 0            THEN 'bad_volume'
               WHEN service NOT IN ('voice', 'sms', 'data')       THEN 'unknown_service'
               WHEN NOT known_subscriber                          THEN 'unknown_subscriber'
           END AS rule_failed
    FROM typed
),
ranked AS (
    SELECT *,
           ROW_NUMBER() OVER (
               PARTITION BY cdr_id, rule_failed IS NULL
               ORDER BY CAST(load_id AS BIGINT)
           ) AS copy_no
    FROM checked
)
SELECT * EXCLUDE (rule_failed, copy_no, known_subscriber),
       CASE WHEN rule_failed IS NOT NULL THEN rule_failed
            WHEN copy_no > 1             THEN 'dup_cdr' END AS reject_reason
FROM ranked;

CREATE OR REPLACE TABLE rej_cdr AS SELECT * FROM stg_cdr WHERE reject_reason IS NOT NULL;
CREATE OR REPLACE TABLE fct_cdr AS SELECT * EXCLUDE (reject_reason) FROM stg_cdr WHERE reject_reason IS NULL;
