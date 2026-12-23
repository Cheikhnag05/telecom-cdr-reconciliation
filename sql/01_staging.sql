-- Land every file as text. Typing happens in the next step, so a bad value
-- becomes a visible reject instead of a failed load.
CREATE OR REPLACE TABLE raw_cdr         AS SELECT * FROM read_csv('{raw}/cdr.csv',         header = true, all_varchar = true);
CREATE OR REPLACE TABLE raw_billing     AS SELECT * FROM read_csv('{raw}/billing.csv',     header = true, all_varchar = true);
CREATE OR REPLACE TABLE raw_subscribers AS SELECT * FROM read_csv('{raw}/subscribers.csv', header = true, all_varchar = true);
CREATE OR REPLACE TABLE raw_refills     AS SELECT * FROM read_csv('{raw}/refills.csv',     header = true, all_varchar = true);

CREATE OR REPLACE TABLE dim_subscriber AS
SELECT subscriber_id, plan, CAST(activated_on AS DATE) AS activated_on FROM raw_subscribers;

CREATE OR REPLACE TABLE fct_billing AS
SELECT cdr_id, subscriber_id, CAST(event_ts AS TIMESTAMP) AS event_ts, service,
       CAST(charge AS DECIMAL(12, 4)) AS charge
FROM raw_billing;

CREATE OR REPLACE TABLE fct_refill AS
SELECT refill_id, subscriber_id, CAST(refill_ts AS TIMESTAMP) AS refill_ts,
       CAST(amount AS DECIMAL(12, 2)) AS amount
FROM raw_refills;
