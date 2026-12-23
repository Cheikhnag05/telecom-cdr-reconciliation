# Telecom CDR Reconciliation

A SQL pipeline that loads call detail records (CDRs), quarantines bad rows, and reconciles network usage against billing record by record.

This is a personal project. **All data is simulated** by `generate.py`. It uses no employer data, schemas or tariffs.

![Daily mismatch between network and billing](reports/reconciliation.png)

## What it finds

From 297,308 simulated CDRs and 297,500 billing records:

| Result | Records | Billed minus expected |
|---|---|---|
| Matched | 290,925 (96.98%) | 0.00 |
| Billed, but the CDR is missing | 4,692 | +349.34 |
| Used, but never billed | 2,500 | -184.64 |
| Billed, but the CDR was rejected | 883 | +68.52 |
| Billed at the wrong amount | 1,000 | +46.97 |

Most of the missing CDRs trace to one day. The 18 March file arrived half empty, and the volume check flags that day and no other.

Every defect is planted and counted by the generator, so the tests can compare what the pipeline finds with what is really there. The counts match exactly.

## The SQL

| Step | File | Techniques |
|---|---|---|
| Load as text | `01_staging.sql` | Late typing, so a bad value becomes a visible reject |
| Validate and deduplicate | `02_validate_and_dedup.sql` | CTEs, `TRY_CAST`, `ROW_NUMBER` |
| Reconcile | `03_reconcile.sql` | `FULL OUTER JOIN`, conditional logic, window share of total |
| Find partial files | `04_volume_gaps.sql` | `LAG`, `LEAD` |
| Subscriber activity | `05_subscriber_activity.sql` | Pre-aggregation to avoid join fan-out, inactivity rule |

Six controls run at the end, and the pipeline stops if any fails. For example, accepted plus rejected rows must equal rows received, and billed totals must survive every join.

`sql/tsql/` holds SQL Server versions of the validation and reconciliation steps, including a date filter that allows partition elimination. The tests check that they parse as T-SQL. They have not been run on a live SQL Server.

## Run it

```bash
pip install -r requirements.txt
python generate.py            # add --cdrs 5000000 for a larger run
python pipeline.py            # DuckDB, no server needed
pytest                        # 13 tests
```

## Limits

- Real switches send corrections, partial records for long calls, and files that arrive days late. This version assumes one record per event.
- One flat tariff per service stands in for a real rating engine.
- `inactive_14d` is measured from the last day in the data. The right window depends on the business.
