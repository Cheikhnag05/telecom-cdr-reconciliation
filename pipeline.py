"""Run the SQL steps in order on DuckDB, check the controls, write the report."""
import json
import sys
import time
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).parent
RAW, REPORTS = ROOT / "data" / "raw", ROOT / "reports"

EXPECTED = {
    "raw_cdr": ["load_id", "cdr_id", "subscriber_id", "event_ts", "service", "duration_s", "volume_mb"],
    "raw_billing": ["cdr_id", "subscriber_id", "event_ts", "service", "charge"],
    "raw_subscribers": ["subscriber_id", "plan", "activated_on"],
    "raw_refills": ["refill_id", "subscriber_id", "refill_ts", "amount"],
}

# Each control returns the number of violations. Zero means it passed.
CONTROLS = {
    "no CDR lost between raw, accepted and rejected":
        "SELECT ABS((SELECT COUNT(*) FROM raw_cdr) - (SELECT COUNT(*) FROM fct_cdr) - (SELECT COUNT(*) FROM rej_cdr))",
    "cdr_id is unique in the fact table":
        "SELECT COUNT(*) - COUNT(DISTINCT cdr_id) FROM fct_cdr",
    "billing cdr_id is unique":
        "SELECT COUNT(*) - COUNT(DISTINCT cdr_id) FROM fct_billing",
    "every accepted CDR has a known subscriber":
        "SELECT COUNT(*) FROM fct_cdr c LEFT JOIN dim_subscriber s USING (subscriber_id) WHERE s.subscriber_id IS NULL",
    "every billed amount appears once in the reconciliation":
        "SELECT CASE WHEN (SELECT SUM(charge) FROM fct_billing) = (SELECT SUM(billed_charge) FROM rec_detail) THEN 0 ELSE 1 END",
    "refill totals survive the subscriber mart":
        "SELECT CASE WHEN (SELECT SUM(amount) FROM fct_refill) = (SELECT SUM(refill_amount) FROM mart_subscriber) THEN 0 ELSE 1 END",
}


class ControlFailure(RuntimeError):
    pass


def columns(con, table):
    return [r[0] for r in con.execute(f"DESCRIBE {table}").fetchall()]


def run(raw: Path = RAW, db: str = ":memory:") -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(db)
    for path in sorted((ROOT / "sql").glob("*.sql")):
        sql = path.read_text().replace("{raw}", Path(raw).as_posix())
        if path.name.startswith("01"):
            for t in EXPECTED:      # stop on schema drift before anything is typed
                got = [r[0] for r in con.execute(
                    f"DESCRIBE SELECT * FROM read_csv('{Path(raw).as_posix()}/{t[4:]}.csv', header=true, all_varchar=true)").fetchall()]
                if got != EXPECTED[t]:
                    raise ControlFailure(f"{t}: expected columns {EXPECTED[t]}, got {got}")
        con.execute(sql)
    failed = {k: v for k, q in CONTROLS.items() if (v := con.execute(q).fetchone()[0])}
    if failed:
        raise ControlFailure(f"controls failed: {failed}")
    return con


def report(con) -> dict:
    REPORTS.mkdir(exist_ok=True)
    q = lambda s: con.execute(s).fetchall()
    out = {
        "raw_cdr_rows": q("SELECT COUNT(*) FROM raw_cdr")[0][0],
        "accepted": q("SELECT COUNT(*) FROM fct_cdr")[0][0],
        "rejects": dict(q("SELECT reject_reason, COUNT(*) FROM rej_cdr GROUP BY 1 ORDER BY 2 DESC")),
        "reconciliation": {s: {"records": n, "pct": float(p), "billed_minus_expected": float(d)}
                           for s, n, p, d in q("SELECT * FROM rec_summary")},
        "volume_gaps": [{"date": str(r[0]), "pct_vs_neighbours": float(r[4])} for r in q("SELECT * FROM dq_volume_gaps")],
        "subscribers": dict(q("SELECT activity_status, COUNT(*) FROM mart_subscriber GROUP BY 1 ORDER BY 2 DESC")),
    }
    (REPORTS / "summary.json").write_text(json.dumps(out, indent=2))
    days = q("SELECT event_date, SUM(CASE WHEN status='matched' THEN 0 ELSE 1 END)*100.0/COUNT(*) FROM rec_detail GROUP BY 1 ORDER BY 1")
    fig, ax = plt.subplots(figsize=(9, 3.6))
    gap = {g["date"] for g in out["volume_gaps"]}
    ax.bar([d for d, _ in days], [v for _, v in days], color=["#c92a2a" if str(d) in gap else "#0b7285" for d, _ in days])
    ax.set(ylabel="Records not matched, %", title="Daily mismatch between network and billing (red: partial file detected)")
    ax.spines[["top", "right"]].set_visible(False)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(REPORTS / "reconciliation.png", dpi=130)
    return out


if __name__ == "__main__":
    if not (RAW / "cdr.csv").exists():
        sys.exit("No input files. Run: python generate.py")
    t0 = time.perf_counter()
    con = run()
    dt = time.perf_counter() - t0
    print(json.dumps(report(con), indent=2))
    print(f"{len(CONTROLS)} controls passed in {dt:.1f}s")
