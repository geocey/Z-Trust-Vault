"""
placeholders.py - map the result files onto the response letter's placeholders.
  python placeholders.py  -> results/<dataset>/placeholders.md   (add --dataset balanced)
  Version 4: writes UTF-8 and prints only ASCII (works in Windows consoles).
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))  # find records.py / structures.py from any working directory

from records import DATASET, results_dir
import csv
import json
import os
from pathlib import Path

R = results_dir(Path(__file__).resolve().parent)
B = list(csv.DictReader(open(R / "bench_summary.csv", encoding="utf-8")))
RAW = list(csv.DictReader(open(R / "bench_raw.csv", encoding="utf-8")))
def _rows(name):
    return list(csv.DictReader(open(R / name, encoding="utf-8"))) if (R / name).exists() else []


SENS = _rows("sensitivity.csv")
TRANS = _rows("sensitivity_transitions.csv")
RISK = _rows("risk_timer.csv")
ENV = json.load(open(R / "environment.json", encoding="utf-8"))
MIX = {tag: list(csv.DictReader(open(R / f"mixed{tag}_summary.csv", encoding="utf-8")))
       for tag in ("", "_p0.01", "_p0.0") if (R / f"mixed{tag}_summary.csv").exists()}
N = max(int(x["size"]) for x in B)          # largest size benchmarked (10^5 in a full run)


def b(struct, metric, n=N, part="mean"):
    r = next(x for x in B if x["structure"] == struct and int(x["size"]) == n)
    v = r.get(f"{metric}_{part}")
    return float(v) if v not in (None, "") else None


def ci(struct, metric, n=N):
    return b(struct, metric, n, "ci_lo"), b(struct, metric, n, "ci_hi")


def overlap(s1, s2, metric, n=N):
    a, c = ci(s1, metric, n), ci(s2, metric, n)
    return not (a[1] < c[0] or c[1] < a[0])


def ms(struct, metric, n=N, dp=2):
    return f"{b(struct, metric, n):.{dp}f} ± {b(struct, metric, n, 'sd'):.{dp}f}"


def paired_pct(s1, s2, metric, n=N):
    """Mean over runs of 100*(s1 - s2)/s2, with SD (runs are paired: same targets)."""
    import statistics
    v = []
    for run in {r["run"] for r in RAW}:
        a = next(float(r[metric]) for r in RAW if r["structure"] == s1 and int(r["size"]) == n and r["run"] == run)
        c = next(float(r[metric]) for r in RAW if r["structure"] == s2 and int(r["size"]) == n and r["run"] == run)
        v.append(100 * (a - c) / c)
    return statistics.mean(v), statistics.stdev(v)


def sens(scen, n=N):
    return float(next(x for x in SENS if x["scenario"] == scen and int(x["size"]) == n)["pct_changed"])


def top_moves(scen, n=N, k=2):
    """The k largest class changes in a scenario, as text with % of all events."""
    rs = [r for r in TRANS if r["scenario"] == scen and int(r["size"]) == n and r["from"] != r["to"]]
    rs.sort(key=lambda r: -int(r["count"]))
    return ", ".join(f"{r['from']}→{r['to']} {100 * int(r['count']) / n:.1f}%" for r in rs[:k])


def neighbour(scen, n=N):
    return next(x for x in SENS if x["scenario"] == scen and int(x["size"]) == n)["pct_of_changes_to_neighbour"]


def mix(tag, cfg, m):
    return float(next(x for x in MIX[tag] if x["config"] == cfg)[m])


L = []
w = L.append
w(f"# Values for the response-letter placeholders ({DATASET} dataset)\n")
w(f"All at n = {N:,} Person Objects ({DATASET} dataset) unless stated; mean ± SD over {ENV['runs']} runs; "
  f"95% CIs are in results/{DATASET}/bench_summary.csv. 'Overlap' = the 95% CIs of the two configurations overlap, "
  "so no difference should be claimed (R1.13).\n")
w("| Placeholder | Comment | Value | Source / note |")
w("|---|---|---|---|")

x, xs = paired_pct("ZTV", "MB-tree", "build_us_per_record")
x0, x0s = paired_pct("ZTV (no cache)", "MB-tree", "build_us_per_record")
w(f"| [X] | Summary, R1.18 | **{x:.0f}%** (ZTV) / {x0:.0f}% (ZTV no cache) more build cost than MB-tree | "
  f"build {ms('ZTV','build_us_per_record')} vs {ms('MB-tree','build_us_per_record')} µs/record; per-run paired SD {xs:.0f} pts; "
  f"CI overlap: {overlap('ZTV','MB-tree','build_us_per_record')} |")
y, ys = paired_pct("ZTV", "MB-tree", "read_us")
y0, y0s = paired_pct("ZTV (no cache)", "MB-tree", "read_us")
w(f"| [Y] | Summary, R1.18 | ZTV no cache: **{y0:+.0f}%** (CI overlap: {overlap('ZTV (no cache)','MB-tree','read_us')}); "
  f"ZTV with cache, cold: {y:+.0f}% (overlap: {overlap('ZTV','MB-tree','read_us')}) | "
  f"first authenticated read {ms('ZTV (no cache)','read_us')} / {ms('ZTV','read_us')} vs MB-tree {ms('MB-tree','read_us')} µs |")
wv = 100 * (b("MB-tree", "read_us") - b("ZTV", "cached_us")) / b("MB-tree", "read_us")
w(f"| [W] | R1.18 | **{wv:.0f}%** faster | cached read {ms('ZTV','cached_us')} µs vs MB-tree authenticated read {ms('MB-tree','read_us')} µs (best case: no update since verification) |")
w(f"| [r] | R1.6 | **{b('ZTV','replace_us'):.1f} µs** | replace {ms('ZTV','replace_us')} µs |")
w(f"| [d] | R1.6 | **{b('ZTV','delete_us'):.1f} µs** | delete {ms('ZTV','delete_us')} µs |")
if SENS:
    w(f"| [P] | R1.7 | **{sens('thresholds_-0.1'):.1f}%** (−0.1) to **{sens('thresholds_+0.1'):.1f}%** (+0.1) | "
      f"{neighbour('thresholds_+0.1')}% / {neighbour('thresholds_-0.1')}% of changes are to the neighbouring class; "
      f"largest moves: +0.1: {top_moves('thresholds_+0.1')}; −0.1: {top_moves('thresholds_-0.1')} |")
    w(f"| [Z0] | R1.9 | **{sens('rho_0'):.1f}%** | ρ = 0; largest moves: {top_moves('rho_0')} |")
    w(f"| [Z1] | R1.9 | **{sens('rho_1'):.1f}%** | ρ = 1; largest moves: {top_moves('rho_1')} |")
c = next((r for r in RISK if int(r["size"]) == N), None)
if c:
    w(f"| [C] | R1.12 | **{float(c['risk_us_per_PO_mean']):.2f} µs** per PO | ± {float(c['sd']):.2f}; reproduces every class in the CSV |")
for tag, lab in (("a", "storage_index_pct"), ("h", "storage_hashes_pct"), ("g", "storage_groups_pct")):
    dp = 4 if tag == "g" else 2
    w(f"| [{tag}] | R1.14 | **{b('ZTV', lab):.{dp}f}%** | of the raw payload (ZTV) |")
sv = b("ZTV", "storage_total_pct") - b("MB-tree", "storage_total_pct")
w(f"| [s] | R1.14 | **{sv:.4f} percentage points** | ZTV {b('ZTV','storage_total_pct'):.2f}% vs MB-tree {b('MB-tree','storage_total_pct'):.2f}%: "
  "ZTV adds 108 bytes (4 group entries, vault root, counter, tag) but its four smaller trees use slightly "
  "fewer index bytes than one MB-tree, so the net difference is effectively zero |")
gh = next(x for x in B if x["structure"] == "ZTV" and int(x["size"]) == N)
hs = list(map(int, gh["group_heights_LMHC"].split("/")))
w(f"| [hmax] / [hmin] | R1.15 | **{max(hs)} / {min(hs)}** | group heights L/M/H/C = {gh['group_heights_LMHC']}, sizes {gh['group_sizes_LMHC']}; MB-tree height {int(b('MB-tree','height'))} |")
if "" in MIX:
    H = mix("", "cache on (vault scope)", "hit_rate_pct_mean")
    Lv = mix("", "cache on (vault scope)", "read_latency_reduction_vs_off_pct_mean")
    Lsd = mix("", "cache on (vault scope)", "read_latency_reduction_vs_off_pct_sd")
    lo = mix("", "cache on (vault scope)", "read_latency_reduction_vs_off_pct_ci_lo")
    hi = mix("", "cache on (vault scope)", "read_latency_reduction_vs_off_pct_ci_hi")
    w(f"| [H] | R1.16 | **{H:.1f}%** | 10% replacements, vault-wide invalidation (letter's design); group scope: "
      f"{mix('', 'cache on (group scope)', 'hit_rate_pct_mean'):.1f}% |")
    w(f"| [L] | R1.16, R2.6 | **{Lv:.1f}% ± {Lsd:.1f}** (95% CI {lo:.1f} to {hi:.1f}): **no measurable reduction** | "
      "see the replacement-rate table below; the letter's sentence must change |")
w(f"| [S] | R2.6 | **{b('ZTV','storage_total_pct'):.1f}%** | storage overhead (byte model in README) |")
w(f"| [M] | R2.6 | **{b('ZTV','peak_memory_MiB'):.1f} MiB** | peak traced allocation while building, excluding the Person Objects themselves (deterministic, 1 measurement) |")
w(f"| [I] | R2.6 | **{b('ZTV','build_us_per_record'):.1f} µs** | insertion per record incl. path rehash and HMAC tag |")
w(f"| [R] | R2.6 | **{b('ZTV (no cache)','read_us'):.1f} µs** | first authenticated read (cold cache: {b('ZTV','read_us'):.1f} µs) |")
w(f"| [CPU] [RAM] [OS] [Python] | R2.7 | {ENV['CPU']} ({ENV['logical_cpus']} vCPU); {ENV['RAM']}; {ENV['OS']}; Python {ENV['Python']} ({ENV['hash_backend']}) | "
  "machine that produced these results (from environment.json) |")
w(f"| [b] | R2.7 | **{ENV['bplus_order']}** | B+-tree order (max entries per node) |")
w("")
w("## Best case of the cache (replaces the 87.19% claim)\n")
w("| n | ZTV first read (µs) | ZTV cached read (µs) | reduction |")
w("|---|---|---|---|")
for n in sorted({int(x["size"]) for x in B}):
    f, cr = b("ZTV", "read_us", n), b("ZTV", "cached_us", n)
    w(f"| {n:,} | {ms('ZTV','read_us',n)} | {ms('ZTV','cached_us',n)} | {100*(f-cr)/f:.1f}% |")
if MIX:
    w(f"\n## Mixed workload at n = {int(float(next(iter(MIX.values()))[0]['size'])):,}: effect of the replacement rate (Zipf reads, s = 1)\n")
    w("| replacements | config | hit rate | read µs | reduction vs cache off (95% CI) |")
    w("|---|---|---|---|---|")
    for tag, lab in (("_p0.0", "0%"), ("_p0.01", "1%"), ("", "10%")):
        if tag not in MIX:
            continue
        for r in MIX[tag]:
            w(f"| {lab} | {r['config']} | {float(r['hit_rate_pct_mean']):.1f}% | "
              f"{float(r['read_us_mean']):.2f} ± {float(r['read_us_sd']):.2f} | "
              f"{float(r['read_latency_reduction_vs_off_pct_mean']):.1f}% "
              f"({float(r['read_latency_reduction_vs_off_pct_ci_lo']):.1f} to {float(r['read_latency_reduction_vs_off_pct_ci_hi']):.1f}) |")
w(f"\n## Full results (mean ± SD, {ENV['runs']} runs)\n")
w("| n | structure | build µs/rec | read µs | cached µs | delete µs | replace µs | open ms | peak MiB | storage % | height |")
w("|---|---|---|---|---|---|---|---|---|---|---|")
for r in B:
    n, s = int(r["size"]), r["structure"]
    f = lambda m, dp=2: ms(s, m, n, dp) if b(s, m, n) is not None else "–"
    w(f"| {n:,} | {s} | {f('build_us_per_record')} | {f('read_us')} | {f('cached_us')} | {f('delete_us')} | "
      f"{f('replace_us')} | {f('open_ms')} | {b(s,'peak_memory_MiB',n):.2f} | {b(s,'storage_total_pct',n):.2f} | "
      f"{r.get('group_heights_LMHC') or int(b(s,'height',n))} |")
out = R / "placeholders.md"
with open(out, "w", encoding="utf-8", newline="\n") as fh:
    fh.write("\n".join(L) + "\n")
# Plain ASCII only: Windows consoles (cp1252) cannot print - > +- rho mu as Unicode.
print(f"placeholders.py v4: wrote {out} ({len(L)} lines). Open it in PyCharm to read the table.")
