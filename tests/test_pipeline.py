import json
from pathlib import Path

import pytest
import sqlglot

from generate import generate
from pipeline import ControlFailure, run

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    raw = tmp_path_factory.mktemp("raw")
    truth = generate(60_000, out=raw)
    return raw, truth, run(raw)


def one(con, q):
    return con.execute(q).fetchone()[0]


@pytest.mark.parametrize("reason", ["dup_cdr", "bad_timestamp", "negative_duration", "unknown_subscriber"])
def test_rejects_match_planted_defects(built, reason):
    _, truth, con = built
    assert one(con, f"SELECT COUNT(*) FROM rej_cdr WHERE reject_reason = '{reason}'") == truth[reason]


@pytest.mark.parametrize("status", ["unbilled", "charge_mismatch"])
def test_reconciliation_finds_planted_breaks(built, status):
    _, truth, con = built
    assert one(con, f"SELECT COUNT(*) FROM rec_detail WHERE status = '{status}'") == truth[status]


def test_missing_cdrs_include_the_partial_file(built):
    _, truth, con = built
    got = one(con, "SELECT COUNT(*) FROM rec_detail WHERE status = 'billed_without_cdr'")
    assert got == truth["billed_without_cdr"] + truth["missing_from_partial_file"]


def test_only_the_partial_file_day_is_flagged(built):
    _, truth, con = built
    days = [str(r[0]) for r in con.execute("SELECT event_date FROM dq_volume_gaps").fetchall()]
    assert days == [truth["partial_file_date"]]


def test_mart_has_one_row_per_subscriber(built):
    con = built[2]
    assert one(con, "SELECT COUNT(*) FROM mart_subscriber") == one(con, "SELECT COUNT(*) FROM dim_subscriber")


def test_inactive_status_agrees_with_raw_activity(built):
    bad = one(built[2], """
        WITH a AS (SELECT subscriber_id, event_ts ts FROM fct_cdr UNION ALL SELECT subscriber_id, refill_ts FROM fct_refill),
             l AS (SELECT subscriber_id, MAX(ts)::DATE d FROM a GROUP BY 1)
        SELECT COUNT(*) FROM mart_subscriber m LEFT JOIN l USING (subscriber_id)
        WHERE (m.activity_status = 'active') <> COALESCE((SELECT MAX(event_ts)::DATE FROM fct_cdr) - l.d < 14, FALSE)""")
    assert bad == 0


def test_schema_drift_stops_the_run(built, tmp_path):
    raw = built[0]
    for f in raw.glob("*.csv"):
        (tmp_path / f.name).write_bytes(f.read_bytes())
    head, _, body = (tmp_path / "billing.csv").read_text().partition("\n")
    (tmp_path / "billing.csv").write_text(head.replace("charge", "amount") + "\n" + body)
    with pytest.raises(ControlFailure, match="raw_billing"):
        run(tmp_path)


@pytest.mark.parametrize("path", sorted((ROOT / "sql" / "tsql").glob("*.sql")), ids=lambda p: p.name)
def test_tsql_versions_parse(path):
    assert sqlglot.parse(path.read_text(), read="tsql")
