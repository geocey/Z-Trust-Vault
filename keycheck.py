"""
keycheck.py - cost of binding a record to its search key (revision, Sec. 5.3 / 6.3).

Search keys are not hashed, so an authenticated read must check that the record it
returns is the one that was asked for. Without this check, an attacker who edits only
a stored search key could make a lookup for one key return another, authentic, record
(substitution). Since K_j ends with SID_j (Eq. 48), SIDs are unique, and D_j begins
with SID_j (Eq. 50), structures.bound_to_key() checks this with a prefix comparison.

The read latencies of the submitted results were measured before this check was added.
This script measures its cost per record on the same machine, so it can be reported
next to the read latencies (it also confirms the check accepts every genuine record):

  python keycheck.py                     # natural dataset, n = 100,000, 10 runs
  python keycheck.py --dataset balanced

Output: results/<dataset>/keycheck.csv
"""
from __future__ import annotations

import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))

import argparse
import csv
import gc
import json
import statistics
import time
from pathlib import Path

from records import data_dir, dataset_file, load_pos
from structures import bound_to_key

T95 = 2.262  # t(0.975, 9)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="natural", choices=["natural", "balanced"])
    ap.add_argument("--size", type=int, default=100_000)
    ap.add_argument("--runs", type=int, default=10)
    a = ap.parse_args()
    root = Path(__file__).parent
    import os
    os.environ["ZTV_DATASET"] = a.dataset
    pos = load_pos(data_dir(root) / dataset_file(a.size, a.dataset))
    for p in pos:                               # correctness first
        assert bound_to_key(p.data, p.key), p.sid
    assert not bound_to_key(pos[1].data, pos[0].key)
    per = []
    for _ in range(a.runs):
        gc.disable()
        t0 = time.perf_counter_ns()
        for p in pos:
            bound_to_key(p.data, p.key)
        t1 = time.perf_counter_ns()
        gc.enable()
        per.append((t1 - t0) / len(pos) / 1000)
    m, s = statistics.mean(per), statistics.stdev(per)
    h = T95 * s / len(per) ** 0.5
    out = root / "results" / a.dataset
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "keycheck.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["dataset", "size", "runs", "keycheck_us_mean", "sd", "ci95_lo", "ci95_hi"])
        w.writerow([a.dataset, a.size, a.runs, f"{m:.3f}", f"{s:.3f}", f"{m - h:.3f}", f"{m + h:.3f}"])
    print(f"key-binding check: {m:.2f} +/- {s:.2f} us per record "
          f"(95% CI {m - h:.2f} to {m + h:.2f}); all {len(pos)} records accepted")


if __name__ == "__main__":
    main()
