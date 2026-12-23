"""Simulate two independent feeds that should agree: network CDRs and billing.

Every defect is planted deliberately and counted, so the pipeline can be scored.
Usage: python generate.py --cdrs 300000
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

RAW = Path(__file__).parent / "data" / "raw"
START = pd.Timestamp("2026-03-01")
DAYS = 31


def generate(n: int = 300_000, seed: int = 3, out: Path = RAW) -> dict:
    rng = np.random.default_rng(seed)
    out.mkdir(parents=True, exist_ok=True)
    n_subs = max(500, n // 40)

    subs = pd.DataFrame({"subscriber_id": [f"S{i:07d}" for i in range(n_subs)],
                         "plan": rng.choice(["prepaid", "postpaid"], n_subs, p=[0.92, 0.08]),
                         "activated_on": (START - pd.to_timedelta(rng.integers(30, 1500, n_subs), unit="D")).strftime("%Y-%m-%d")})
    # a share of subscribers goes quiet part-way through the month
    quiet_after = np.where(rng.random(n_subs) < 0.12, rng.integers(0, 12, n_subs), DAYS)
    weight = rng.pareto(2.2, n_subs) + 0.2
    who = rng.choice(n_subs, n, p=weight / weight.sum())
    day = np.floor(rng.random(n) * np.minimum(quiet_after[who] + 1, DAYS)).astype(int)
    sec = (np.clip(rng.normal(15, 4.5, n), 0, 23.99) * 3600).astype(int)
    kind = rng.choice(["voice", "sms", "data"], n, p=[0.45, 0.35, 0.20])
    dur = np.where(kind == "voice", rng.exponential(95, n).astype(int) + 1, 0)
    mb = np.where(kind == "data", rng.lognormal(2.2, 1.1, n), 0).round(2)
    charge = np.select([kind == "voice", kind == "sms"], [dur * 0.0015, 0.01], mb * 0.002).round(4)
    cdr = pd.DataFrame({"cdr_id": [f"C{i:010d}" for i in range(n)],
                        "subscriber_id": subs["subscriber_id"].to_numpy()[who],
                        "event_ts": (START + pd.to_timedelta(day, unit="D") + pd.to_timedelta(sec, unit="s")).strftime("%Y-%m-%d %H:%M:%S"),
                        "service": kind, "duration_s": dur.astype(str), "volume_mb": mb.astype(str),
                        "charge": charge})
    billing = cdr[["cdr_id", "subscriber_id", "event_ts", "service", "charge"]].copy()
    cdr = cdr.drop(columns="charge")

    # split one permutation, so no row carries two defects
    order = rng.permutation(n)
    sizes = {"dup_cdr": n // 150, "bad_timestamp": n // 1000, "negative_duration": n // 1200,
             "unknown_subscriber": n // 900, "unbilled": n // 120, "billed_without_cdr": n // 700,
             "charge_mismatch": n // 300}
    cut, at = {}, 0
    for k, size in sizes.items():
        cut[k] = order[at:at + size]
        at += size
    cdr.loc[cut["bad_timestamp"], "event_ts"] = "0000-00-00 00:00:00"
    cdr.loc[cut["negative_duration"], "duration_s"] = "-1"
    cdr.loc[cut["unknown_subscriber"], "subscriber_id"] = "S9999999"
    billing.loc[cut["charge_mismatch"], "charge"] = (billing.loc[cut["charge_mismatch"], "charge"] * 1.5 + 0.01).round(4)
    dupes = cdr.loc[cut["dup_cdr"]]
    cdr = cdr.drop(index=cut["billed_without_cdr"])
    billing = billing.drop(index=cut["unbilled"])

    # one switch file arrives half empty: the kind of gap LAG() should expose
    gap_day = 17
    lost = cdr.index[(cdr["event_ts"].str[:10] == str((START + pd.Timedelta(days=gap_day)).date()))
                     & (rng.random(len(cdr)) < 0.5)]
    lost = lost.difference(np.concatenate([cut[k] for k in sizes]))
    cdr = cdr.drop(index=lost)
    cdr = pd.concat([cdr, dupes]).sample(frac=1, random_state=seed)
    cdr.insert(0, "load_id", np.arange(len(cdr)))

    rc = rng.choice(n_subs, n // 6, p=weight / weight.sum())
    refills = pd.DataFrame({"refill_id": [f"R{i:08d}" for i in range(len(rc))],
                            "subscriber_id": subs["subscriber_id"].to_numpy()[rc],
                            "refill_ts": (START + pd.to_timedelta(rng.random(len(rc)) * np.minimum(quiet_after[rc] + 1, DAYS) * 86400 // 1, unit="s")).strftime("%Y-%m-%d %H:%M:%S"),
                            "amount": rng.choice([0.5, 1, 2, 5, 10], len(rc), p=[0.3, 0.3, 0.2, 0.15, 0.05])})
    for name, df in {"cdr": cdr, "billing": billing, "subscribers": subs, "refills": refills}.items():
        df.to_csv(out / f"{name}.csv", index=False)
    truth = {k: int(v) for k, v in sizes.items()} | {
        "missing_from_partial_file": int(len(lost)), "cdr_rows": len(cdr), "billing_rows": len(billing),
        "partial_file_date": str((START + pd.Timedelta(days=gap_day)).date())}
    (out / "truth.json").write_text(json.dumps(truth, indent=2))
    return truth


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cdrs", type=int, default=300_000)
    print(json.dumps(generate(p.parse_args().cdrs), indent=2))
