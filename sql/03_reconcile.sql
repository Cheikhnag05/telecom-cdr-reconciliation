-- Match network records to billing one by one, then explain every difference.
-- The FULL OUTER JOIN keeps records that exist on one side only.
CREATE OR REPLACE TABLE rec_detail AS
WITH expected AS (
    SELECT *, ROUND(CASE service
                        WHEN 'voice' THEN duration_s * 0.0015
                        WHEN 'sms'   THEN 0.01
                        ELSE volume_mb * 0.002 END, 4) AS expected_charge
    FROM fct_cdr
)
SELECT COALESCE(c.cdr_id, b.cdr_id)                       AS cdr_id,
       CAST(COALESCE(c.event_ts, b.event_ts) AS DATE)     AS event_date,
       COALESCE(c.service, b.service)                     AS service,
       c.expected_charge, b.charge AS billed_charge,
       CASE
           WHEN b.cdr_id IS NULL                             THEN 'unbilled'
           WHEN c.cdr_id IS NULL AND r.cdr_id IS NOT NULL    THEN 'cdr_rejected'
           WHEN c.cdr_id IS NULL                             THEN 'billed_without_cdr'
           WHEN ABS(c.expected_charge - b.charge) > 0.0002   THEN 'charge_mismatch'
           ELSE 'matched'
       END AS status
FROM expected c
FULL OUTER JOIN fct_billing b ON b.cdr_id = c.cdr_id
LEFT JOIN (SELECT DISTINCT cdr_id FROM rej_cdr) r ON r.cdr_id = b.cdr_id;

CREATE OR REPLACE VIEW rec_summary AS
SELECT status, COUNT(*) AS records,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 3) AS pct,
       ROUND(SUM(COALESCE(billed_charge, 0) - COALESCE(expected_charge, 0)), 2) AS billed_minus_expected
FROM rec_detail
GROUP BY status
ORDER BY records DESC;
