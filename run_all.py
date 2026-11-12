"""
run_all.py - run the complete study in the correct order.

    python run_all.py                 # everything, both datasets (~30 min)
    python run_all.py --quick         # small smoke test (~2 min) to check the setup

Steps
  1. generate_alice.py      create output/ (natural + balanced datasets, seed 2026),
                            skipped if output/ is already complete
  2. validate_alice.py      recompute every equation from the CSVs
  3. test_structures.py     correctness and security tests
  4. for each dataset (natural = main results, balanced = supplementary control):
       risk.py sensitivity  thresholds ±0.1, rho = 0 / 1
       risk.py timer        risk computation per Person Object
       bench.py             B+ tree, Merkle tree, MB-tree, ZTV (no cache), ZTV
       mixed.py             Zipf reads + 10% replacements, cache on / off
                            (natural also with 1% and 0% replacements)
       placeholders.py      results/<dataset>/placeholders.md
       figures.py           figures/<dataset>/fig1..fig7 (.pdf and .png)
Stops at the first step that fails (figures are skipped with a warning if
matplotlib is missing).
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIZES = (100, 1_000, 10_000, 100_000)


def run(*args):
    cmd = [sys.executable, *map(str, args)]
    print(f"\n>>> {' '.join(cmd[1:])}", flush=True)
    t0 = time.time()
    r = subprocess.run(cmd, cwd=HERE)
    if r.returncode != 0:
        sys.exit(f"\nFAILED: {' '.join(cmd[1:])} (exit code {r.returncode})")
    print(f"    done in {time.time() - t0:.0f} s", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="small sizes and 2 runs, to test the setup")
    ap.add_argument("--dataset", choices=["natural", "balanced", "both"], default="both")
    ap.add_argument("--regenerate", action="store_true", help="recreate output/ even if it exists")
    a = ap.parse_args()

    out = HERE / "output"
    files = [out / f"alice_{d}_D{n}.csv" for d in ("natural", "balanced") for n in SIZES]
    if a.regenerate or not all(f.exists() for f in files):
        run("generate_alice.py", "--out", "output", "--seed", "2026")
    else:
        print("output/ already complete; skipping generation (use --regenerate to recreate it)")
    run("validate_alice.py", "output")
    run("test_structures.py")

    bench = ["--sizes", "100", "1000", "--runs", "2"] if a.quick else []
    mixed = ["--size", "1000", "--ops", "500", "--runs", "2"] if a.quick else []
    datasets = ["natural", "balanced"] if a.dataset == "both" else [a.dataset]
    for ds in datasets:
        print(f"\n================ {ds} dataset ================", flush=True)
        d = ["--dataset", ds]
        run("risk.py", "sensitivity", *d)
        run("risk.py", "timer", *d)
        run("bench.py", *bench, *d)
        run("keycheck.py", *(["--size", "1000", "--runs", "2"] if a.quick else []), *d)
        run("mixed.py", *mixed, *d)
        if ds == "natural":
            run("mixed.py", *mixed, "--p-replace", "0.01", "--tag", "_p0.01", *d)
            run("mixed.py", *mixed, "--p-replace", "0.0", "--tag", "_p0.0", *d)
        run("placeholders.py", *d)
        try:
            import matplotlib  # noqa: F401
            run("figures.py", *d)
        except ImportError:
            print("    matplotlib not installed: skipping figures (pip install matplotlib)")
    print("\nAll steps finished. Results: " + ", ".join(f"results/{ds}/placeholders.md" for ds in datasets)
          + "; figures in " + ", ".join(f"figures/{ds}/" for ds in datasets))


if __name__ == "__main__":
    main()
