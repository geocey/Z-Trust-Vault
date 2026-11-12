#!/usr/bin/env python3
"""
validate_alice.py - independent check of the generated Alice datasets.

Recomputes every quantity from the CSV columns alone (it does not import the
generator's risk functions) and checks the manuscript equations:

  Eq. 12/14  TU  = sum of per-attribute bits from attributes.csv
  Fix 3      TS  = min(1, TU / log2 N_pop)
  Eq. 31     T   = mean(A*,B*,I*) * ((1-rho) + rho*min(A*,B*,I*)),  rho = 0.5
  Eq. 34     V   = 1 - T
  Eq. 37     SR  = TS (1 + lambda V),  lambda = 1
  Eq. 45     RC  from SR thresholds 0.5 / 1.0 / 1.5
  Eq. 48     composite key format
  Eq. 50-51  leaf hash = SHA-256 of the documented serialisation
plus: unique SIDs, strictly increasing timestamps, no future timestamps,
nesting (D100 is a prefix of D1000, ...), exact balance in the balanced set,
and that the class is NOT a fixed rotation of the row order.

Run:  python validate_alice.py output
"""
import csv, hashlib, json, math, os, sys
from datetime import datetime, timezone

D = sys.argv[1] if len(sys.argv) > 1 else "output"
RHO, LAM, NPOP, DP = 0.5, 1.0, 1_400_000_000, 6
TOL = 2e-6
U = {r["attribute"]: float(r["U_bits"]) for r in csv.DictReader(open(os.path.join(D, "attributes.csv")))}
IDB = math.log2(NPOP)
now = datetime.now(timezone.utc)
fails = 0


def check(cond, msg):
    global fails
    if not cond:
        fails += 1
        print("  FAIL:", msg)


def ser(r):
    f = lambda x: format(float(x), f".{DP}f")
    return json.dumps([r["sharing_id"], r["user_id"], r["organisation_id"], json.loads(r["shared_attribute_values_json"]),
                       f(r["tuple_uniqueness_bits"]), f(r["tuple_sensitivity_score"]), f(r["ability_score"]),
                       f(r["benevolence_score"]), f(r["integrity_score"]), f(r["trust_score"]),
                       f(r["vulnerability_score"]), f(r["sharing_risk_score"]), r["risk_class"], r["timestamp_utc"]],
                      sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def rc(sr):
    return "Low" if sr < .5 else "Medium" if sr < 1 else "High" if sr < 1.5 else "Critical"


for mode in ("natural", "balanced"):
    prev = None
    for n in (100, 1000, 10000, 100000):
        path = os.path.join(D, f"alice_{mode}_D{n}.csv")
        rows = list(csv.DictReader(open(path, encoding="utf-8")))
        print(f"{os.path.basename(path)}: {len(rows)} rows")
        check(len(rows) == n, "row count")
        check(len({r['sharing_id'] for r in rows}) == n, "unique SIDs")
        e = {k: 0.0 for k in ("TU", "TS", "T", "V", "SR")}
        bad = {"RC": 0, "key": 0, "hash": 0, "time": 0}
        last = None
        for r in rows:
            attrs = r["shared_attribute_names"].split(";")
            TU = sum(U[a] for a in attrs)
            TS = min(1.0, TU / IDB)
            A, B, I = [(float(r[c]) - 1) / 6 for c in ("ability_score", "benevolence_score", "integrity_score")]
            T = (A + B + I) / 3 * ((1 - RHO) + RHO * min(A, B, I))
            V = 1 - T
            SR = float(r["tuple_sensitivity_score"]) * (1 + LAM * float(r["vulnerability_score"]))
            for k, v, c in (("TU", TU, "tuple_uniqueness_bits"), ("TS", TS, "tuple_sensitivity_score"),
                            ("T", T, "trust_score"), ("V", V, "vulnerability_score"), ("SR", SR, "sharing_risk_score")):
                e[k] = max(e[k], abs(v - float(r[c])))
            bad["RC"] += rc(float(r["sharing_risk_score"])) != r["risk_class"]
            ordv = {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}[r["risk_class"]]
            bad["key"] += r["composite_key"] != f"{ordv}|{float(r['sharing_risk_score']):010.6f}|{r['timestamp_utc']}|{r['sharing_id']}"
            bad["hash"] += hashlib.sha256(ser(r)).hexdigest() != r["leaf_hash_sha256"]
            t = datetime.fromisoformat(r["timestamp_utc"])
            bad["time"] += (last is not None and t <= last) or t > now
            last = t
            check(len(attrs) == int(r["attribute_count"]) == len(json.loads(r["shared_attribute_values_json"])),
                  f"attribute count {r['sharing_id']}")
        print("  max |error|: " + ", ".join(f"{k}={v:.1e}" for k, v in e.items()))
        print("  mismatches: " + ", ".join(f"{k}={v}" for k, v in bad.items()))
        for k, v in e.items():
            check(v <= TOL, f"{k} error {v}")
        for k, v in bad.items():
            check(v == 0, f"{k} mismatches {v}")
        cls = [r["risk_class"] for r in rows]
        if mode == "balanced":
            check(all(cls.count(c) == n // 4 for c in ("Low", "Medium", "High", "Critical")), "exact balance")
        rot = sum(c == ("Low", "Medium", "High", "Critical")[i % 4] for i, c in enumerate(cls)) / n
        print(f"  share of rows matching a fixed L-M-H-C rotation: {rot:.2f} (0.25 expected by chance)")
        check(rot < 0.5, "class follows a fixed rotation")
        if prev is not None:
            check(prev == [r["sharing_id"] + r["leaf_hash_sha256"] for r in rows[:len(prev)]], "nesting")
        prev = [r["sharing_id"] + r["leaf_hash_sha256"] for r in rows]

print("\nALL CHECKS PASSED" if fails == 0 else f"\n{fails} CHECK(S) FAILED")
sys.exit(1 if fails else 0)
