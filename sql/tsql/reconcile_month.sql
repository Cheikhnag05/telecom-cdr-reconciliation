-- SQL Server version of 03_reconcile.sql, limited to one month.
-- The half-open date range lets SQL Server read only that month's partition.
-- Wrapping the column, as in MONTH(event_ts) = 3, would force a full scan.
DECLARE @from datetime2(0) = '2026-03-01';
DECLARE @to   datetime2(0) = DATEADD(MONTH, 1, @from);

WITH cdr AS (
    SELECT cdr_id, service, CAST(event_ts AS date) AS event_date,
           ROUND(CASE service
                     WHEN 'voice' THEN duration_s * 0.0015
                     WHEN 'sms'   THEN 0.01
                     ELSE volume_mb * 0.002 END, 4) AS expected_charge
    FROM dbo.fct_cdr
    WHERE event_ts >= @from AND event_ts < @to
),
bill AS (
    SELECT cdr_id, service, CAST(event_ts AS date) AS event_date, charge
    FROM dbo.fct_billing
    WHERE event_ts >= @from AND event_ts < @to
)
SELECT COALESCE(c.event_date, b.event_date) AS event_date,
       COUNT_BIG(*) AS records,
       SUM(CASE WHEN b.cdr_id IS NULL THEN 1 ELSE 0 END) AS unbilled,
       SUM(CASE WHEN c.cdr_id IS NULL THEN 1 ELSE 0 END) AS billed_without_accepted_cdr,
       SUM(CASE WHEN ABS(c.expected_charge - b.charge) > 0.0002 THEN 1 ELSE 0 END) AS charge_mismatch,
       SUM(COALESCE(b.charge, 0) - COALESCE(c.expected_charge, 0)) AS billed_minus_expected
FROM cdr AS c
FULL OUTER JOIN bill AS b ON b.cdr_id = c.cdr_id
GROUP BY COALESCE(c.event_date, b.event_date)
ORDER BY event_date;
