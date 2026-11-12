"""
risk.py - the risk model, taken from generate_alice.py (no second copy of the equations),
plus Task 4 (risk-computation timer, R1.12) and Task 6 (sensitivity, R1.7 and R1.9).

  python risk.py timer        -> results/<dataset>/risk_timer.csv
  python risk.py sensitivity  -> results/<dataset>/sensitivity.csv, sensitivity_transitions.csv
  add  --dataset balanced  for the balanced dataset (default: natural)
"""
from __future__ import annotations

import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))  # find records.py / structures.py from any working directory


import csv
import gc
import importlib.util
import math
import os
import statistics
import sys
import time
from pathlib import Path

from records import CLASSES, DATASET, data_dir, dataset_file, generator_path, load_rows, results_dir

ROOT = Path(__file__).parent
DATA = data_dir(ROOT)
OUT = results_dir(ROOT)
SIZES = (100, 1_000, 10_000, 100_000)
RUNS = 10
T95 = {9: 2.262}   # t(0.975, df = RUNS - 1)

_spec = importlib.util.spec_from_file_location("generate_alice", generator_path(ROOT))
gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen)
CONFIG = gen.CONFIG
U_BITS = gen.attribute_bits(CONFIG["N_pop"])
ID_BITS = math.log2(CONFIG["N_pop"])


def assess(attrs, A, B, I, cfg=CONFIG, u=U_BITS, id_bits=ID_BITS):
    """Full per-event risk computation (Eqs. 12-45 with Fix 3): TU, TS, T_WA, V, SR, RC."""
    TU = sum(u[a] for a in attrs)                              # Eq. 14
    TS = min(1.0, TU / id_bits)                                # TS = min(1, TU / log2 N_pop)
    T = gen.trust_score(A, B, I, cfg)                          # Eqs. 21, 30-31 (rho)
    V = 1.0 - T                                                # Eq. 34
    SR = round(TS * (1.0 + cfg["lam"] * V), cfg["float_dp"])   # Eq. 37, stored precision
    return TU, TS, T, V, SR, gen.risk_class(SR, cfg["thresholds"])   # Eq. 45


def inputs(rows):
    return [(r["shared_attribute_names"].split(";"), float(r["ability_score"]),
             float(r["benevolence_score"]), float(r["integrity_score"])) for r in rows]


def check_reproduces(rows, ins):
    for r, (attrs, A, B, I) in zip(rows, ins):
        TU, TS, T, V, SR, rc = assess(attrs, A, B, I)
        assert rc == r["risk_class"], r["sharing_id"]
        assert abs(SR - float(r["sharing_risk_score"])) < 5e-7, r["sharing_id"]
        assert abs(TU - float(r["tuple_uniqueness_bits"])) < 5e-6, r["sharing_id"]
        assert abs(T - float(r["trust_score"])) < 5e-7, r["sharing_id"]


def ci(vals):
    m = statistics.mean(vals)
    sd = statistics.stdev(vals) if len(vals) > 1 else 0.0
    h = T95.get(len(vals) - 1, 1.96) * sd / math.sqrt(len(vals))
    return m, sd, m - h, m + h


def timer():
    OUT.mkdir(parents=True, exist_ok=True)
    out = []
    for n in SIZES:
        if not (DATA / dataset_file(n)).exists():
            print(f"skipping n={n:,}: {dataset_file(n)} not found in {DATA}")
            continue
        rows = load_rows(DATA / dataset_file(n))
        ins = inputs(rows)
        check_reproduces(rows, ins)
        per_run = []
        for _ in range(RUNS):
            gc.collect(); gc.disable()
            t0 = time.perf_counter_ns()
            for attrs, A, B, I in ins:
                assess(attrs, A, B, I)
            per_run.append((time.perf_counter_ns() - t0) / 1e3 / n)
            gc.enable()
        m, sd, lo, hi = ci(per_run)
        out.append({"size": n, "risk_us_per_PO_mean": f"{m:.3f}", "sd": f"{sd:.3f}",
                    "ci95_lo": f"{lo:.3f}", "ci95_hi": f"{hi:.3f}", "runs": RUNS,
                    "reproduces_csv_classes": "yes"})
        print(f"risk computation  n={n:>7,}  {m:.3f} ± {sd:.3f} µs/PO")
    with open(OUT / "risk_timer.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)


def sensitivity():
    OUT.mkdir(parents=True, exist_ok=True)
    t1, t2, t3 = CONFIG["thresholds"]
    scenarios = {
        "thresholds_+0.1": dict(CONFIG, thresholds=(t1 + .1, t2 + .1, t3 + .1)),
        "thresholds_-0.1": dict(CONFIG, thresholds=(t1 - .1, t2 - .1, t3 - .1)),
        "rho_0": dict(CONFIG, rho=0.0),
        "rho_1": dict(CONFIG, rho=1.0),
    }
    summary, trans = [], []
    for n in SIZES:
        if not (DATA / dataset_file(n)).exists():
            print(f"skipping n={n:,}: {dataset_file(n)} not found in {DATA}")
            continue
        rows = load_rows(DATA / dataset_file(n))
        ins = inputs(rows)
        check_reproduces(rows, ins)
        base = [r["risk_class"] for r in rows]
        for name, cfg in scenarios.items():
            new = [assess(a, A, B, I, cfg)[5] for a, A, B, I in ins]
            M = {(b, c): 0 for b in CLASSES for c in CLASSES}
            for b, c in zip(base, new):
                M[(b, c)] += 1
            changed = sum(b != c for b, c in zip(base, new))
            neigh = sum(v for (b, c), v in M.items()
                        if b != c and abs(CLASSES.index(b) - CLASSES.index(c)) == 1)
            up = sum(v for (b, c), v in M.items() if CLASSES.index(c) > CLASSES.index(b))
            dist = {c: 100 * new.count(c) / n for c in CLASSES}
            summary.append({"size": n, "scenario": name, "events": n, "changed": changed,
                            "pct_changed": f"{100 * changed / n:.2f}",
                            "pct_of_changes_to_neighbour": f"{100 * neigh / changed:.1f}" if changed else "",
                            "pct_moved_up": f"{100 * up / n:.2f}",
                            "pct_moved_down": f"{100 * (changed - up) / n:.2f}",
                            **{f"new_pct_{c}": f"{dist[c]:.2f}" for c in CLASSES}})
            for (b, c), v in M.items():
                if v:
                    trans.append({"size": n, "scenario": name, "from": b, "to": c, "count": v})
            print(f"n={n:>7,}  {name:<16} changed {100 * changed / n:6.2f}%  "
                  f"(to neighbour {summary[-1]['pct_of_changes_to_neighbour']}%)")
    for fn, data in (("sensitivity.csv", summary), ("sensitivity_transitions.csv", trans)):
        with open(OUT / fn, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(data[0])); w.writeheader(); w.writerows(data)


if __name__ == "__main__":
    {"timer": timer, "sensitivity": sensitivity}[sys.argv[1]]()
