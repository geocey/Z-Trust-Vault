"""
mixed.py - Task 7 (R1.16): mixed workload at 10^5 Person Objects (dataset = records.DATASET).

Operations: 90% authenticated reads, the record drawn from a Zipf distribution (s = 1)
over a random popularity ranking of the 10^5 records; 10% replacements of a uniformly
chosen record (delete + insert of a superseding PO, which keeps the old record's
popularity rank). The same operation sequence is replayed on a freshly built vault for
each configuration:
  ZTV, cache off
  ZTV, cache on, cache_scope='vault'  (design stated in the response letter: any update
                                       invalidates every entry)
  ZTV, cache on, cache_scope='group'  (only entries of the updated risk group)
The cache starts empty (as after a restart). 10 runs with different seeds.

  python mixed.py [--ops 20000] [--runs 10]
"""
from __future__ import annotations

import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))  # find records.py / structures.py from any working directory


import argparse
import csv
import gc
import math
import os
import statistics
import sys
import time
from pathlib import Path

import numpy as np

from records import DATASET, data_dir, dataset_file, load_pos, load_rows, replacement_of, results_dir
from structures import Keystore, ZTV

ROOT = Path(__file__).parent
DATA = data_dir(ROOT)
OUT = results_dir(ROOT)
SEED = 2026
T95 = 2.262
CONFIGS = [("cache off", False, "vault"), ("cache on (vault scope)", True, "vault"),
           ("cache on (group scope)", True, "group")]
pc = time.perf_counter_ns


def plan(pos, rows_by_sid, n_ops, p_replace, s, rng):
    n = len(pos)
    rank = rng.permutation(n) + 1
    w = 1.0 / rank ** s
    w /= w.sum()
    is_rep = rng.random(n_ops) < p_replace
    read_slot = rng.choice(n, size=n_ops, p=w)
    rep_slot = rng.integers(0, n, size=n_ops)
    slots = list(pos)
    seq = []
    for i in range(n_ops):
        if is_rep[i]:
            k = int(rep_slot[i])
            old = slots[k]
            orig = rows_by_sid[pos[k].sid]
            new = replacement_of(orig, f"-M{i}")
            seq.append(("R", old, new))
            slots[k] = new
        else:
            seq.append(("Q", slots[int(read_slot[i])], None))
    return seq


def execute(pos, seq, cache, scope):
    gc.collect()
    z = ZTV(Keystore(), 32, cache=cache, cache_scope=scope)
    for p in pos:
        z.insert(p)
    gc.collect(); gc.disable()
    rt = wt = nr = nw = 0
    t_all = pc()
    for kind, old, new in seq:
        if kind == "Q":
            t0 = pc(); x = z.auth_read(old.key); rt += pc() - t0; nr += 1
            assert x is old
        else:
            t0 = pc(); z.replace(old.key, new); wt += pc() - t0; nw += 1
    total = pc() - t_all
    gc.enable()
    reads = z.hits + z.misses
    return {"read_us": rt / 1e3 / nr, "replace_us": wt / 1e3 / nw if nw else float("nan"),
            "ops_per_s": len(seq) / (total / 1e9),
            "hit_rate_pct": 100 * z.hits / reads if cache else 0.0,
            "reads": nr, "replacements": nw}


def ci(v):
    if any(x != x for x in v):
        return (float("nan"),) * 4
    m = statistics.mean(v); sd = statistics.stdev(v)
    h = T95 * sd / math.sqrt(len(v))
    return m, sd, m - h, m + h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=100_000)
    ap.add_argument("--ops", type=int, default=20_000)
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--p-replace", type=float, default=0.10)
    ap.add_argument("--zipf", type=float, default=1.0)
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    sys.setrecursionlimit(10_000)
    path = DATA / dataset_file(a.size)
    pos = load_pos(path)
    rows_by_sid = {r["sharing_id"]: r for r in load_rows(path)}
    raw = []
    for run in range(1, a.runs + 1):
        rng = np.random.default_rng(SEED * 1000 + run)
        seq = plan(pos, rows_by_sid, a.ops, a.p_replace, a.zipf, rng)
        for name, cache, scope in CONFIGS:
            r = execute(pos, seq, cache, scope)
            r.update({"run": run, "config": name})
            raw.append(r)
        print(f"run {run}/{a.runs}: " + ", ".join(
            f"{x['config']}: read {x['read_us']:.2f} µs, hit {x['hit_rate_pct']:.1f}%"
            for x in raw[-3:]), flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / f"mixed{a.tag}_raw.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(raw[0])); w.writeheader(); w.writerows(raw)
    off = {r["run"]: r["read_us"] for r in raw if r["config"] == "cache off"}
    summ = []
    for name, _, _ in CONFIGS:
        rs = [r for r in raw if r["config"] == name]
        row = {"config": name, "size": a.size, "ops": a.ops, "p_replace": a.p_replace,
               "zipf_s": a.zipf, "runs": len(rs)}
        for m in ("read_us", "replace_us", "ops_per_s", "hit_rate_pct"):
            row[f"{m}_mean"], row[f"{m}_sd"], row[f"{m}_ci_lo"], row[f"{m}_ci_hi"] = ci([r[m] for r in rs])
        red = [100 * (off[r["run"]] - r["read_us"]) / off[r["run"]] for r in rs]
        row["read_latency_reduction_vs_off_pct_mean"], row["read_latency_reduction_vs_off_pct_sd"], \
            row["read_latency_reduction_vs_off_pct_ci_lo"], row["read_latency_reduction_vs_off_pct_ci_hi"] = ci(red)
        summ.append(row)
        print(f"{name:<24} read {row['read_us_mean']:.2f} ± {row['read_us_sd']:.2f} µs  "
              f"hit {row['hit_rate_pct_mean']:.1f}%  reduction {row['read_latency_reduction_vs_off_pct_mean']:.1f}%")
    with open(OUT / f"mixed{a.tag}_summary.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(summ[0])); w.writeheader(); w.writerows(summ)


if __name__ == "__main__":
    main()
