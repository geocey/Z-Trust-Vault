#!/usr/bin/env python3
"""
generate_alice.py - Synthetic personal-data sharing events for the Z-Trust Vault (ZTV)
==========================================================================================

Produces the Person Object (PO) datasets used to evaluate ZTV, following the risk
model of the manuscript (Secs. 3-4) with the corrections made in the revision:

  C1  Attribute uniqueness is deterministic (Eq. 12). Alice's attribute values never
      change, so each attribute contributes a fixed number of bits; TU depends only
      on which attributes are shared (Eq. 14). No random noise is added.
  C2  Tuple Sensitivity is normalised against the bits needed to single out one person
      in the reference population (replaces Eqs. 15-16):
          TS_j = min(1, TU(S_j) / log2(N_pop))
  C3  The risk class is an OUTPUT of the model (Eq. 45), never an input.
  C4  Organisations are drawn first (Zipf), and the tuple template is drawn from the
      organisation type's request profile, so pairings are realistic
      (e.g. bank KYC goes to banks).
  C5  Two datasets:
        natural  - classes emerge from the model (use for risk-model results,
                   group imbalance R1.15, heterogeneity R2.1)
        balanced - class-stratified sample of the same natural process, in permuted
                   blocks of 4, so every prefix of length 4k has equal group sizes
                   (use as a controlled structural benchmark)
  C6  One documented, deterministic serialisation for the leaf hash (Eqs. 50-51).
  C7  Timestamps follow a Poisson process and end before the generation date.
  C8  Fixed seeds; every parameter is in CONFIG below; datasets are nested
      (D100 is the first 100 rows of D1000, and so on).

Run:   python generate_alice.py            (writes ./output/)
       python generate_alice.py --out DIR --seed 2026
Needs: Python 3.9+, numpy. (pandas is not required.)
"""

import argparse
import csv
import hashlib
import json
import math
import os
from datetime import datetime, timedelta, timezone

import numpy as np

# =====================================================================================
# CONFIG - every parameter that defines the datasets
# =====================================================================================
CONFIG = {
    "seed": 2026,
    "sizes": [100, 1_000, 10_000, 100_000],
    "user_id": "U_ALICE_001",
    "user_name": "Alice",
    # Reference population for identification (Fix 3): India, ~1.4 billion people.
    "N_pop": 1_400_000_000,
    # Trust model (Eqs. 22-25, 31-32): equal ABI weights, weakness penalty rho.
    "w_A": 1 / 3, "w_B": 1 / 3, "w_I": 1 / 3,
    "rho": 0.5,
    # Sharing risk (Eq. 37): vulnerability amplification lambda.
    "lam": 1.0,
    # Risk classes (Eq. 45): lower bounds of Medium, High, Critical.
    "thresholds": (0.50, 1.00, 1.50),
    # Organisation selection: Zipf exponent over a random ranking of the 120 orgs.
    "zipf_s": 1.0,
    # Optional (over-collected) attributes: P(no extra attribute); otherwise
    # 1..max_extra extras, uniformly, drawn uniformly from the attributes not in the core.
    "p_no_extra": 0.5,
    # Timestamps: Poisson arrivals, mean inter-arrival time, start date (UTC).
    "mean_gap_minutes": 55.0,
    "start_utc": "2015-01-01T00:00:00+00:00",
    "float_dp": 6,          # numeric precision used in CSV, key and hash
}

# =====================================================================================
# ATTRIBUTES (Table 1) - Alice's value, category, and empirical probability p = f/N_z
# U = -log2(p)  (Eq. 12). 'basis' states where p comes from and MUST be cited in the
# paper. Values marked "carried over" are those used in the original datasets; the
# author should confirm or replace each with a cited reference population.
# =====================================================================================
UNIQUE = "unique identifier: f = 1 in N_z = N_pop"
ATTRIBUTES = {
    #  name                 category value                          p            basis
    "full_name":          ("PII", "Alice Mathew",                   3.313e-07, "Name Dataset (Remy), India; EFNU lookup (Sec. 3.1.1)"),
    "username":           ("PII", "alice_benchmark_user",           None,      UNIQUE),
    "personal_email":     ("PII", "alice.synthetic@example.test",   None,      UNIQUE),
    "driving_licence":    ("PII", "SYNTH-DL-1234",                  None,      UNIQUE),
    "mobile":             ("PII", "+91-9000000001",                 None,      UNIQUE),
    "government_id":      ("PII", "SYNTH-GOV-1001",                 None,      UNIQUE),
    "bank_account":       ("PII", "SYNTH-BANK-4512",                None,      UNIQUE),
    "date_of_birth":      ("QI",  "1990-04-18",                     1 / 36525, "uniform over a 100-year range of birth dates"),
    "gender":             ("QI",  "Female",                         0.4919,    "population share (carried over; cite census)"),
    "city":               ("QI",  "Mumbai",                         0.01504,   "city population / national population (carried over)"),
    "postcode":           ("QI",  "400001",                         5.227e-05, "~1 / 19,100 Indian PIN codes (carried over)"),
    "job_title":          ("QI",  "Software Engineer",              0.01999,   "occupation share (carried over; cite source)"),
    "height_band":        ("QI",  "160.0-164.9 cm",                 0.09524,   "5 cm band share (Eq. 13; carried over)"),
    "ipv4_context":       ("QI",  "private-network-context",        0.01991,   "context share (carried over; cite source)"),
    "ethnic_origin":      ("PSI", "SyntheticCategory-A",            0.08012,   "category share (synthetic category; carried over)"),
    "diabetic":           ("PSI", "No",                             0.852,     "prevalence complement (carried over; cite source)"),
    "blood_pressure_band":("PSI", "130-139/80-89",                  0.11,      "BP band share (Eq. 13; carried over)"),
    "ip_location_grid":   ("PSI", "Mumbai-grid-0318",               3.994e-06, "100 m grid cell share (Eq. 13; carried over)"),
    "country":            ("GI",  "India",                          0.179,     "share of world population (carried over)"),
    "degree":             ("GI",  "M.Tech",                         0.05986,   "degree share (carried over; cite source)"),
    "language":           ("GI",  "English",                        0.1805,    "language share (carried over; cite source)"),
    "interests":          ("GI",  "Technology;Reading",             0.03496,   "interest-profile share (carried over)"),
    "car_brand":          ("GI",  "BMW",                            0.02998,   "brand share (carried over; cite source)"),
    "eye_colour":         ("GI",  "Brown",                          0.3788,    "eye-colour share (carried over; cite source)"),
}
ATTR_ORDER = list(ATTRIBUTES)


def attribute_bits(N_pop):
    """U_a in bits for Alice's value of every attribute (Eq. 12)."""
    out = {}
    for a, (_, _, p, _) in ATTRIBUTES.items():
        p = 1.0 / N_pop if p is None else p
        out[a] = -math.log2(p)
    return out


# =====================================================================================
# TUPLE TEMPLATES - core attributes always requested + up to max_extra optional ones
# (structure recovered from the original datasets)
# =====================================================================================
TEMPLATES = {
    "minimal_preferences":   (["gender", "country", "language"], 1),
    "anonymous_survey":      (["gender", "city", "degree", "language", "eye_colour"], 1),
    "delivery":              (["full_name", "mobile", "postcode", "city"], 2),
    "location_service":      (["mobile", "postcode", "city", "ip_location_grid", "ipv4_context"], 2),
    "health_research":       (["gender", "ethnic_origin", "diabetic", "blood_pressure_band", "height_band", "degree"], 2),
    "hospital_registration": (["full_name", "mobile", "date_of_birth", "gender", "postcode", "diabetic", "blood_pressure_band"], 3),
    "employment":            (["full_name", "personal_email", "mobile", "date_of_birth", "postcode", "job_title", "degree"], 3),
    "ecommerce_account":     (["full_name", "username", "personal_email", "mobile", "postcode", "city", "country"], 4),
    "telecom_kyc":           (["full_name", "mobile", "government_id", "date_of_birth", "postcode", "ip_location_grid", "ipv4_context"], 4),
    "driving_service":       (["full_name", "driving_licence", "mobile", "date_of_birth", "postcode", "car_brand"], 4),
    "bank_kyc":              (["full_name", "personal_email", "mobile", "government_id", "date_of_birth", "postcode", "job_title", "bank_account"], 4),
    "insurance":             (["full_name", "mobile", "personal_email", "date_of_birth", "job_title", "diabetic", "blood_pressure_band", "height_band"], 4),
    "social_platform":       (["full_name", "username", "personal_email", "date_of_birth", "gender", "city", "job_title", "interests", "language"], 3),
}

# =====================================================================================
# ORGANISATION TYPES - number of organisations, ABI distribution on the 1-7 scale
# (mean, sd per dimension; truncated to [1, 7]) and the request profile
# (template -> probability). ABI parameters are fitted to the original 120
# organisations; request profiles are the authors' design assumptions and should be
# stated as such (or grounded in a data-practice corpus such as OPP-115).
# =====================================================================================
ORG_TYPES = {
    "Regulated Bank": {
        "n": 16, "A": (6.33, 0.51), "B": (5.09, 0.98), "I": (5.98, 0.61),
        "profile": {"bank_kyc": .45, "insurance": .25, "minimal_preferences": .10,
                    "anonymous_survey": .10, "employment": .05, "location_service": .05}},
    "Hospital": {
        "n": 19, "A": (5.84, 0.56), "B": (5.91, 0.46), "I": (5.94, 0.69),
        "profile": {"hospital_registration": .45, "health_research": .25, "insurance": .15,
                    "anonymous_survey": .10, "minimal_preferences": .05}},
    "Government Service": {
        "n": 15, "A": (5.60, 0.59), "B": (5.78, 0.53), "I": (5.93, 0.86),
        "profile": {"driving_service": .25, "employment": .20, "anonymous_survey": .20,
                    "telecom_kyc": .15, "health_research": .10, "minimal_preferences": .10}},
    "Highly Trusted Institution": {
        "n": 18, "A": (6.75, 0.16), "B": (6.78, 0.21), "I": (6.73, 0.22),
        "profile": {"health_research": .40, "anonymous_survey": .30, "employment": .15,
                    "minimal_preferences": .15}},
    "E-commerce Platform": {
        "n": 14, "A": (5.29, 0.89), "B": (4.22, 0.86), "I": (4.11, 0.91),
        "profile": {"ecommerce_account": .40, "delivery": .30, "minimal_preferences": .20,
                    "bank_kyc": .10}},
    "Social Platform": {
        "n": 13, "A": (5.80, 0.63), "B": (2.85, 0.97), "I": (3.95, 0.75),
        "profile": {"social_platform": .45, "minimal_preferences": .20, "location_service": .15,
                    "employment": .10, "anonymous_survey": .10}},
    "Local Service Provider": {
        "n": 14, "A": (3.59, 1.22), "B": (4.50, 0.87), "I": (4.57, 0.78),
        "profile": {"delivery": .30, "telecom_kyc": .30, "driving_service": .20,
                    "location_service": .20}},
    "Unverified Application": {
        "n": 11, "A": (2.84, 0.97), "B": (2.23, 0.70), "I": (2.12, 0.61),
        "profile": {"minimal_preferences": .25, "location_service": .25, "ecommerce_account": .20,
                    "bank_kyc": .15, "social_platform": .15}},
}

CLASSES = ("Low", "Medium", "High", "Critical")
CLASS_ORD = {c: i for i, c in enumerate(CLASSES)}  # Eq. 49


# =====================================================================================
# Risk model (Eqs. 12-45, with Fix 3)
# =====================================================================================
def trust_score(A, B, I, cfg):
    """Weakness-adjusted ABI trust T_WA (Eqs. 21, 30-31)."""
    a, b, i = (A - 1) / 6, (B - 1) / 6, (I - 1) / 6
    base = cfg["w_A"] * a + cfg["w_B"] * b + cfg["w_I"] * i
    m = min(a, b, i)
    return base * ((1 - cfg["rho"]) + cfg["rho"] * m)


def risk_class(sr, thresholds):
    t1, t2, t3 = thresholds
    if sr < t1:
        return "Low"
    if sr < t2:
        return "Medium"
    if sr < t3:
        return "High"
    return "Critical"


def r6(x, dp):
    return round(float(x), dp)


def serialise_po(po, dp):
    """Deterministic serialisation D_j (Eq. 50).

    A JSON array of the Eq. 47 fields in this fixed order, UTF-8, no whitespace,
    floats rendered with exactly `dp` decimals, the shared values as a JSON object
    with sorted keys:
      [SID, UID, O_k, S_j, TU, TS, A, B, I, T, V, SR, RC, t]
    """
    f = lambda x: format(x, f".{dp}f")
    fields = [
        po["sharing_id"], po["user_id"], po["organisation_id"],
        json.loads(po["shared_attribute_values_json"]),
        f(po["tuple_uniqueness_bits"]), f(po["tuple_sensitivity_score"]),
        f(po["ability_score"]), f(po["benevolence_score"]), f(po["integrity_score"]),
        f(po["trust_score"]), f(po["vulnerability_score"]), f(po["sharing_risk_score"]),
        po["risk_class"], po["timestamp_utc"],
    ]
    return json.dumps(fields, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def composite_key(po, dp):
    """K_j = (r(RC_j), SR_j, t_j, SID_j) (Eq. 48), as a sortable string."""
    return f"{CLASS_ORD[po['risk_class']]}|{po['sharing_risk_score']:0{dp + 4}.{dp}f}|{po['timestamp_utc']}|{po['sharing_id']}"


# =====================================================================================
# Generator
# =====================================================================================
class Generator:
    def __init__(self, cfg):
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg["seed"])
        self.U = attribute_bits(cfg["N_pop"])
        self.id_bits = math.log2(cfg["N_pop"])
        self.orgs = self._make_orgs()
        # Zipf weights over a random ranking of organisations
        rank = self.rng.permutation(len(self.orgs)) + 1
        w = 1.0 / rank ** cfg["zipf_s"]
        self.org_p = w / w.sum()

    # ---- organisations -------------------------------------------------------------
    def _make_orgs(self):
        orgs, k = [], 1
        for typ, spec in ORG_TYPES.items():
            for j in range(spec["n"]):
                abi = {}
                for dim in "ABI":
                    mu, sd = spec[dim]
                    while True:                       # truncated normal on [1, 7]
                        v = self.rng.normal(mu, sd)
                        if 1.0 <= v <= 7.0:
                            break
                    abi[dim] = round(v, 2)
                T = trust_score(abi["A"], abi["B"], abi["I"], self.cfg)
                orgs.append({
                    "organisation_id": f"O{k:03d}",
                    "organisation_name": f"{typ} {k:03d}",
                    "organisation_category": typ,
                    "ability_score": abi["A"], "benevolence_score": abi["B"], "integrity_score": abi["I"],
                    "trust_score": T, "vulnerability_score": 1 - T,
                })
                k += 1
        return orgs

    # ---- one sharing event (everything except SID and timestamp) -------------------
    def _event(self):
        cfg, rng = self.cfg, self.rng
        org = self.orgs[rng.choice(len(self.orgs), p=self.org_p)]
        prof = ORG_TYPES[org["organisation_category"]]["profile"]
        tnames = list(prof)
        tmpl = tnames[rng.choice(len(tnames), p=np.array(list(prof.values())) / sum(prof.values()))]
        core, max_extra = TEMPLATES[tmpl]
        n_extra = 0 if rng.random() < cfg["p_no_extra"] else int(rng.integers(1, max_extra + 1))
        pool = [a for a in ATTR_ORDER if a not in core]
        extra = list(rng.choice(pool, size=n_extra, replace=False)) if n_extra else []
        attrs = core + [str(a) for a in extra]

        dp = cfg["float_dp"]
        TU = sum(self.U[a] for a in attrs)                          # Eq. 14
        TS = min(1.0, TU / self.id_bits)                            # Fix 3
        T, V = org["trust_score"], org["vulnerability_score"]       # Eqs. 31, 34
        SR = TS * (1 + cfg["lam"] * V)                              # Eq. 37
        # Class from the ROUNDED SR, so the stored row reproduces Eq. 45 exactly.
        SRr = r6(SR, dp)
        return {
            **{k: org[k] for k in ("organisation_id", "organisation_name", "organisation_category",
                                   "ability_score", "benevolence_score", "integrity_score")},
            "tuple_template": tmpl,
            "attribute_count": len(attrs),
            "shared_attribute_names": ";".join(attrs),
            "shared_attribute_values_json": json.dumps({a: ATTRIBUTES[a][1] for a in attrs},
                                                       sort_keys=True, ensure_ascii=False,
                                                       separators=(",", ":")),
            "tuple_uniqueness_bits": r6(TU, dp),
            "identification_bits": r6(self.id_bits, dp),
            "tuple_sensitivity_score": r6(TS, dp),
            "trust_score": r6(T, dp),
            "vulnerability_score": r6(V, dp),
            "sharing_risk_score": SRr,
            "risk_class": risk_class(SRr, cfg["thresholds"]),
        }

    # ---- streams -------------------------------------------------------------------
    def natural(self, n):
        return [self._event() for _ in range(n)]

    def balanced(self, n):
        """Class-stratified sample of the natural process in permuted blocks of 4."""
        assert n % 4 == 0
        need = n // 4
        buckets = {c: [] for c in CLASSES}
        while min(len(b) for b in buckets.values()) < need:
            e = self._event()
            if len(buckets[e["risk_class"]]) < need:
                buckets[e["risk_class"]].append(e)
        out, idx = [], {c: 0 for c in CLASSES}
        for _ in range(need):
            for c in self.rng.permutation(CLASSES):
                out.append(buckets[c][idx[c]]); idx[c] += 1
        return out

    def finalise(self, events, sid_prefix):
        """Assign SIDs, Poisson timestamps, composite keys and leaf hashes."""
        cfg, dp = self.cfg, self.cfg["float_dp"]
        t = datetime.fromisoformat(cfg["start_utc"])
        gaps = self.rng.exponential(cfg["mean_gap_minutes"] * 60, size=len(events))
        rows = []
        for j, (e, g) in enumerate(zip(events, gaps), start=1):
            t = t + timedelta(seconds=max(1, int(round(g))))      # strictly increasing
            po = {"sharing_id": f"{sid_prefix}{j:06d}", "user_id": cfg["user_id"],
                  "user_name": cfg["user_name"], **e,
                  "timestamp_utc": t.astimezone(timezone.utc).isoformat()}
            po["composite_key"] = composite_key(po, dp)
            po["leaf_hash_sha256"] = hashlib.sha256(serialise_po(po, dp)).hexdigest()
            rows.append(po)
        return rows


COLUMNS = ["sharing_id", "user_id", "user_name", "organisation_id", "organisation_name",
           "organisation_category", "tuple_template", "attribute_count",
           "shared_attribute_names", "shared_attribute_values_json",
           "tuple_uniqueness_bits", "identification_bits", "tuple_sensitivity_score",
           "ability_score", "benevolence_score", "integrity_score", "trust_score",
           "vulnerability_score", "sharing_risk_score", "risk_class", "timestamp_utc",
           "composite_key", "leaf_hash_sha256"]


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in COLUMNS})


def stats(rows, mode, n, dp):
    cls = {c: sum(r["risk_class"] == c for r in rows) for c in CLASSES}
    ac = np.array([r["attribute_count"] for r in rows])
    size = np.array([len(serialise_po(r, dp)) for r in rows])
    orgs = {r["organisation_id"] for r in rows}
    per_org = np.bincount(np.unique([r["organisation_id"] for r in rows], return_inverse=True)[1])
    return {
        "dataset": f"alice_{mode}_D{n}", "mode": mode, "POs": n,
        "distinct_organisations": len(orgs),
        "POs_per_org_min": int(per_org.min()), "POs_per_org_median": float(np.median(per_org)),
        "POs_per_org_max": int(per_org.max()),
        **{f"pct_{c}": round(100 * cls[c] / n, 2) for c in CLASSES},
        "attrs_mean": round(float(ac.mean()), 2), "attrs_sd": round(float(ac.std(ddof=1)), 2),
        "attrs_min": int(ac.min()), "attrs_max": int(ac.max()),
        "pct_TS_capped_at_1": round(100 * np.mean([r["tuple_sensitivity_score"] >= 1 for r in rows]), 2),
        "serialised_PO_bytes_mean": round(float(size.mean()), 1),
        "first_timestamp": rows[0]["timestamp_utc"], "last_timestamp": rows[-1]["timestamp_utc"],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--out", default="output")
    ap.add_argument("--seed", type=int, default=CONFIG["seed"])
    args = ap.parse_args()
    cfg = dict(CONFIG, seed=args.seed)
    os.makedirs(args.out, exist_ok=True)
    dp, nmax = cfg["float_dp"], max(cfg["sizes"])

    gen = Generator(cfg)

    # Reference tables for the paper
    with open(os.path.join(args.out, "attributes.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["attribute", "category", "alice_value", "p", "U_bits", "basis"])
        for a, (cat, val, p, basis) in ATTRIBUTES.items():
            w.writerow([a, cat, val, f"{(1 / cfg['N_pop'] if p is None else p):.4g}",
                        f"{gen.U[a]:.10f}", basis])
    with open(os.path.join(args.out, "organisations.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["organisation_id", "organisation_name", "organisation_category", "ability_score",
                    "benevolence_score", "integrity_score", "trust_score_WA", "vulnerability_score",
                    "zipf_selection_probability"])
        for o, p in zip(gen.orgs, gen.org_p):
            w.writerow([o["organisation_id"], o["organisation_name"], o["organisation_category"],
                        o["ability_score"], o["benevolence_score"], o["integrity_score"],
                        f"{o['trust_score']:.{dp}f}", f"{o['vulnerability_score']:.{dp}f}", f"{p:.6f}"])
    with open(os.path.join(args.out, "templates.json"), "w", encoding="utf-8") as fh:
        json.dump({"templates": {k: {"core": v[0], "max_extra": v[1]} for k, v in TEMPLATES.items()},
                   "org_type_profiles": {k: v["profile"] for k, v in ORG_TYPES.items()},
                   "org_type_abi_mean_sd": {k: {d: v[d] for d in "ABI"} for k, v in ORG_TYPES.items()},
                   "config": cfg}, fh, indent=2)

    # Datasets: generate the largest once; smaller sizes are its prefixes (nested).
    all_stats = []
    for mode, prefix, make in (("natural", "N", gen.natural), ("balanced", "B", gen.balanced)):
        rows = gen.finalise(make(nmax), prefix)
        for n in cfg["sizes"]:
            write_csv(os.path.join(args.out, f"alice_{mode}_D{n}.csv"), rows[:n])
            all_stats.append(stats(rows[:n], mode, n, dp))
            print(f"wrote alice_{mode}_D{n}.csv")
    with open(os.path.join(args.out, "dataset_statistics.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(all_stats[0]))
        w.writeheader(); w.writerows(all_stats)
    for s in all_stats:
        print(f"{s['dataset']:<24} orgs={s['distinct_organisations']:<4} "
              f"L/M/H/C % = {s['pct_Low']}/{s['pct_Medium']}/{s['pct_High']}/{s['pct_Critical']}  "
              f"attrs {s['attrs_mean']}±{s['attrs_sd']}  TS=1: {s['pct_TS_capped_at_1']}%  "
              f"{s['first_timestamp'][:10]}..{s['last_timestamp'][:10]}")


if __name__ == "__main__":
    main()
