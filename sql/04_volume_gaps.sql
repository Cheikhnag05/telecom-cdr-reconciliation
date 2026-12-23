-- Find days whose volume breaks from both neighbours: usually a late or partial file.
CREATE OR REPLACE VIEW dq_volume_gaps AS
WITH daily AS (
    SELECT CAST(event_ts AS DATE) AS event_date, COUNT(*) AS cdrs
    FROM fct_cdr GROUP BY 1
),
neighbours AS (
    SELECT *,
           LAG(cdrs)  OVER (ORDER BY event_date) AS previous_day,
           LEAD(cdrs) OVER (ORDER BY event_date) AS next_day
    FROM daily
)
SELECT event_date, cdrs, previous_day, next_day,
       ROUND(100.0 * cdrs / ((previous_day + next_day) / 2.0) - 100, 1) AS pct_vs_neighbours
FROM neighbours
WHERE cdrs < 0.75 * previous_day AND cdrs < 0.75 * next_day;
