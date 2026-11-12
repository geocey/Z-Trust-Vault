"""
bench.py - Task 5: B+ tree, Merkle tree, MB-tree, ZTV without cache and ZTV,
natural (default) or balanced dataset (--dataset balanced) at 10^2..10^5,
10 independent runs, mean ± SD and 95% CI.

  python bench.py                 # all sizes
  python bench.py --sizes 100 1000 --runs 3

Per run and structure (fresh instance, same target sample for every structure):
  build      incremental insertion of all POs in arrival order       (µs per record)
  read       point read of K targets; authenticated for Merkle, MB-tree and ZTV;
             for ZTV the cache is empty, so every read is fully verified   (µs per op)
  cached     ZTV only: the same K targets again, no update in between      (µs per op)
  delete     K deletions (each timed; the PO is re-inserted untimed)        (µs per op)
  replace    K replacements = delete old PO + insert superseding PO        (µs per op)
  open       ZTV only: load from storage, recompute all digests, check root,
             tag and counter                                           (ms per open)
K = min(n, 1000). Timings exclude risk computation (risk.py timer). GC is disabled
inside timed sections. Peak memory (tracemalloc, build only) is measured in a
separate pass in run 1, because it is deterministic and tracing slows execution.
"""
from __future__ import annotations

import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))  # find records.py / structures.py from any working directory


import argparse
import csv
import gc
import hashlib
import json
import math
import os
import platform
import random
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

from records import DATASET, data_dir, dataset_file, load_pos, load_rows, replacement_of, results_dir
from structures import BPlusTree, Keystore, MerkleTree, ZTV

ROOT = Path(__file__).parent
DATA = data_dir(ROOT)
OUT = results_dir(ROOT)
ORDER = 32
SEED = 2026
T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262}
STRUCTS = ["B+ tree", "Merkle tree", "MB-tree", "ZTV (no cache)", "ZTV"]
pc = time.perf_counter_ns


def make(name):
    if name == "B+ tree":
        return BPlusTree(ORDER, auth=False)
    if name == "Merkle tree":
        return MerkleTree()
    if name == "MB-tree":
        return BPlusTree(ORDER, auth=True)
    if name == "ZTV (no cache)":
        return ZTV(Keystore(), ORDER, cache=False)
    return ZTV(Keystore(), ORDER, cache=True)


def ops(name, s):
    """(insert, read, delete, replace) callables with a common signature."""
    if name.startswith("ZTV"):
        return (lambda p: s.insert(p), s.auth_read, s.delete,
                lambda old, new: s.replace(old.key, new))
    read = s.search if name == "B+ tree" else s.auth_search

    def replace(old, new):
        s.delete(old.key)
        s.insert(new.key, new)
    return (lambda p: s.insert(p.key, p), read, s.delete, replace)


def run_one(name, pos, targets, repl):
    gc.collect()
    s = make(name)
    ins, read, dele, rep = ops(name, s)
    r = {}

    gc.disable()
    t0 = pc()
    for p in pos:
        ins(p)
    r["build_us_per_record"] = (pc() - t0) / 1e3 / len(pos)
    gc.enable()

    st = s.storage_bytes()
    payload = sum(len(p.data) for p in pos)
    r["storage_index_pct"] = 100 * st["index"] / payload
    r["storage_hashes_pct"] = 100 * st["hashes"] / payload
    r["storage_groups_pct"] = 100 * st["groups"] / payload
    r["storage_total_pct"] = r["storage_index_pct"] + r["storage_hashes_pct"] + r["storage_groups_pct"]
    if name.startswith("ZTV"):
        hs = s.group_heights()
        r["height"] = max(hs)
        r["group_heights_LMHC"] = "/".join(map(str, hs))
        r["group_sizes_LMHC"] = "/".join(str(len(g)) for g in s.groups)
    else:
        r["height"] = s.height()

    gc.collect(); gc.disable()
    if name == "ZTV":
        s.cache.clear()
    tot = 0
    for p in targets:
        t0 = pc(); x = read(p.key); tot += pc() - t0
        assert x is p
    r["read_us"] = tot / 1e3 / len(targets)

    if name == "ZTV":
        h0 = s.hits
        tot = 0
        for p in targets:
            t0 = pc(); x = read(p.key); tot += pc() - t0
            assert x is p
        r["cached_us"] = tot / 1e3 / len(targets)
        assert s.hits - h0 == len(targets)

    tot = 0
    for p in targets:
        t0 = pc(); x = dele(p.key); tot += pc() - t0
        assert x is p
        ins(p)
    r["delete_us"] = tot / 1e3 / len(targets)

    tot = 0
    for p, q in zip(targets, repl):
        t0 = pc(); rep(p, q); tot += pc() - t0
    r["replace_us"] = tot / 1e3 / len(targets)
    gc.enable()

    if name.startswith("ZTV"):
        s.check() if len(pos) <= 10_000 else None
        blob = s.persist()
        gc.collect(); gc.disable()
        t0 = pc()
        ZTV.open(blob, s.ks, cache=(name == "ZTV"))
        r["open_ms"] = (pc() - t0) / 1e6
        gc.enable()
        r["vault_storage_MiB"] = len(blob) / 2**20
    return r


def peak_mib(name, pos):
    gc.collect()
    tracemalloc.start()
    s = make(name)
    ins = ops(name, s)[0]
    for p in pos:
        ins(p)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    del s
    return peak / 2**20


def summarise(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    m = statistics.mean(vals)
    sd = statistics.stdev(vals) if len(vals) > 1 else 0.0
    h = T95.get(len(vals) - 1, 1.96) * sd / math.sqrt(len(vals))
    return m, sd, m - h, m + h


def environment():
    def cpu():
        try:                                                    # Linux
            for line in open("/proc/cpuinfo"):
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
        except OSError:
            pass
        try:                                                    # Windows
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                               r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        except Exception:
            pass
        try:                                                    # macOS
            import subprocess
            return subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                                  capture_output=True, text=True).stdout.strip() or platform.processor()
        except Exception:
            return platform.processor()

    def ram():
        try:                                                    # Linux
            for line in open("/proc/meminfo"):
                if line.startswith("MemTotal"):
                    return f"{int(line.split()[1]) / 2**20:.1f} GiB"
        except OSError:
            pass
        try:                                                    # Windows
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS(); m.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return f"{m.ullTotalPhys / 2**30:.1f} GiB"
        except Exception:
            pass
        try:                                                    # macOS
            import subprocess
            return f"{int(subprocess.run(['sysctl', '-n', 'hw.memsize'], capture_output=True, text=True).stdout) / 2**30:.1f} GiB"
        except Exception:
            return "unknown"
    import os
    return {"CPU": cpu(), "logical_cpus": os.cpu_count(), "RAM": ram(),
            "OS": platform.platform(), "Python": platform.python_version(),
            "hash_backend": getattr(hashlib, "__openssl_version__", None) or
            __import__("ssl").OPENSSL_VERSION,
            "bplus_order": ORDER, "runs": None, "timer": "time.perf_counter_ns, GC disabled in timed sections"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", type=int, nargs="+", default=[100, 1_000, 10_000, 100_000])
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--k", type=int, default=1000)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    sys.setrecursionlimit(10_000)
    env = environment(); env["runs"] = a.runs
    (OUT / "environment.json").write_text(json.dumps(env, indent=2), encoding="utf-8")
    print(json.dumps(env, indent=2))

    raw = []
    for n in a.sizes:
        path = DATA / dataset_file(n)
        if not path.exists():
            print(f"skipping n={n:,}: {path.name} not found in {DATA}")
            a.sizes = [x for x in a.sizes if x != n]
            continue
        rows = load_rows(path)
        pos = load_pos(path)
        by_sid = {r["sharing_id"]: r for r in rows}
        mem = {name: peak_mib(name, pos) for name in STRUCTS}
        for run in range(1, a.runs + 1):
            rng = random.Random(SEED * 1000 + run)
            targets = rng.sample(pos, min(n, a.k))
            repl = [replacement_of(by_sid[p.sid], f"-R{run}") for p in targets]
            order = STRUCTS[:]
            rng.shuffle(order)                    # vary the order structures run in
            for name in order:
                r = run_one(name, pos, targets, repl)
                r.update({"size": n, "run": run, "structure": name,
                          "peak_memory_MiB": mem[name] if run == 1 else None})
                raw.append(r)
            print(f"n={n:>7,} run {run:2d}/{a.runs} done", flush=True)

    keys = ["size", "run", "structure", "build_us_per_record", "read_us", "cached_us",
            "delete_us", "replace_us", "open_ms", "peak_memory_MiB", "vault_storage_MiB",
            "storage_index_pct", "storage_hashes_pct", "storage_groups_pct",
            "storage_total_pct", "height", "group_heights_LMHC", "group_sizes_LMHC"]
    with open(OUT / "bench_raw.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        for r in raw:
            w.writerow({k: r.get(k) for k in keys})

    metrics = ["build_us_per_record", "read_us", "cached_us", "delete_us", "replace_us",
               "open_ms", "peak_memory_MiB", "storage_index_pct", "storage_hashes_pct",
               "storage_groups_pct", "storage_total_pct", "height"]
    summ = []
    for n in a.sizes:
        for name in STRUCTS:
            rs = [r for r in raw if r["size"] == n and r["structure"] == name]
            row = {"size": n, "structure": name, "runs": len(rs)}
            for m in metrics:
                s = summarise([r.get(m) for r in rs])
                if s:
                    row[f"{m}_mean"], row[f"{m}_sd"], row[f"{m}_ci_lo"], row[f"{m}_ci_hi"] = s
            if name.startswith("ZTV"):
                row["group_heights_LMHC"] = rs[0]["group_heights_LMHC"]
                row["group_sizes_LMHC"] = rs[0]["group_sizes_LMHC"]
            summ.append(row)
    fields = sorted({k for r in summ for k in r}, key=lambda k: (k not in ("size", "structure", "runs"), k))
    with open(OUT / "bench_summary.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader(); w.writerows(summ)
    print("wrote results/bench_raw.csv and results/bench_summary.csv")


if __name__ == "__main__":
    main()
