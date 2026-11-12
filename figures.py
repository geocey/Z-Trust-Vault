"""
figures.py - publication figures (vector PDF + PNG) from results/<dataset>/.

  python figures.py                    # natural dataset (default)
  python figures.py --dataset balanced

Writes figures/<dataset>/fig*.pdf and .png. Error bars are 95% confidence intervals
over the independent runs (t distribution), as in bench_summary.csv (R1.13, R1.25).
Every series has its own colour, marker and line style, so the figures also read in
greyscale and for colour-blind readers. Needs matplotlib (pip install matplotlib).
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))

from records import DATASET, results_dir
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker

ROOT = Path(__file__).resolve().parent
R = results_dir(ROOT)
OUT = ROOT / "figures" / DATASET
OUT.mkdir(parents=True, exist_ok=True)

# Validated categorical palette (fixed order, never cycled) + secondary encodings.
STYLE = {
    "B+ tree":        dict(color="#2a78d6", marker="o", ls="-"),
    "Merkle tree":    dict(color="#eb6834", marker="s", ls="--"),
    "MB-tree":        dict(color="#1baf7a", marker="^", ls="-."),
    "ZTV (no cache)": dict(color="#eda100", marker="D", ls=":"),
    "ZTV":            dict(color="#e87ba4", marker="v", ls="-"),
}
STRUCTS = list(STYLE)
CLASS_COLOURS = ["#86b6ef", "#3987e5", "#1c5cab", "#0d366b"]      # ordinal ramp Low -> Critical
CLASSES = ["Low", "Medium", "High", "Critical"]
INK, MUTED, GRID = "#1f1f1e", "#6b6a64", "#e4e3df"

plt.rcParams.update({
    "font.size": 8, "axes.titlesize": 9, "axes.labelsize": 8, "legend.fontsize": 7,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.edgecolor": MUTED,
    "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "lines.linewidth": 1.4, "lines.markersize": 4.5, "pdf.fonttype": 42, "ps.fonttype": 42,
    "savefig.bbox": "tight", "savefig.dpi": 300,
})
W1, W2 = 3.5, 7.16       # single- and double-column widths (inches)


def rows(name):
    p = R / name
    return list(csv.DictReader(open(p, encoding="utf-8"))) if p.exists() else []


def f(x):
    return float(x) if x not in (None, "") else None


B = rows("bench_summary.csv")
SIZES = sorted({int(r["size"]) for r in B})
NMAX = max(SIZES) if SIZES else None


def get(struct, n, metric):
    r = next((x for x in B if x["structure"] == struct and int(x["size"]) == n), None)
    if r is None or f(r.get(f"{metric}_mean")) is None:
        return None
    return f(r[f"{metric}_mean"]), f(r[f"{metric}_ci_lo"]), f(r[f"{metric}_ci_hi"])


def save(fig, name):
    for ext in ("pdf", "png"):
        fig.savefig(OUT / f"{name}.{ext}")
    plt.close(fig)
    print(f"  wrote figures/{DATASET}/{name}.pdf and .png")


def scale_plot(metric, title, ylabel, name, structs, extra=None, labels=None):
    """Metric versus number of Person Objects, log x, 95% CI error bars."""
    fig, ax = plt.subplots(figsize=(W1, 2.6))
    series = [(s, metric, s) for s in structs] + (extra or [])
    for label, m, style_of in series:
        pts = [(n, get(style_of, n, m)) for n in SIZES]
        pts = [(n, v) for n, v in pts if v]
        if not pts:
            continue
        st = dict(STYLE[style_of])
        if extra and (label, m, style_of) in extra:
            st.update(ls=(0, (1, 1)), marker="x", mfc="none")
        xs = [n for n, _ in pts]
        ys = [v[0] for _, v in pts]
        err = [[v[0] - v[1] for _, v in pts], [v[2] - v[0] for _, v in pts]]
        ax.errorbar(xs, ys, yerr=err, label=(labels or {}).get(label, label), capsize=2,
                    elinewidth=0.8, **st)
    ax.set_xscale("log")
    ax.set_xticks(SIZES, [f"$10^{{{len(str(n)) - 1}}}$" for n in SIZES])
    ax.minorticks_off()
    ax.set_xlabel("Person Objects in the vault (n)")
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc="left")
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.22))
    save(fig, name)


def fig_updates():
    """Delete and replace cost at the largest size, two panels, 95% CI."""
    fig, axes = plt.subplots(1, 2, figsize=(W2, 2.4), sharey=True)
    for ax, (metric, title) in zip(axes, [("delete_us", "Delete"), ("replace_us", "Replace (delete + insert)")]):
        for i, s in enumerate(STRUCTS):
            v = get(s, NMAX, metric)
            if not v:
                continue
            st = STYLE[s]
            ax.barh(i, v[0], height=0.62, color=st["color"], edgecolor="white", linewidth=1.5)
            ax.errorbar(v[0], i, xerr=[[v[0] - v[1]], [v[2] - v[0]]], color=INK, capsize=2, elinewidth=0.8)
            ax.text(v[2] + 0.6, i, f"{v[0]:.1f}", va="center", fontsize=7, color=MUTED)
        ax.set_title(f"{title}, n = {NMAX:,}", loc="left")
        ax.set_xlabel("µs per operation")
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(range(len(STRUCTS)), STRUCTS)
    axes[0].invert_yaxis()
    save(fig, "fig3_update_cost")


def fig_storage():
    """Storage overhead at the largest size, stacked by component."""
    parts = [("storage_index_pct", "Index (keys, pointers)", "#2a78d6"),
             ("storage_hashes_pct", "Hashes", "#eb6834"),
             ("storage_groups_pct", "Group bookkeeping, root tag", "#1baf7a")]
    fig, ax = plt.subplots(figsize=(W1, 2.3))
    for i, s in enumerate(STRUCTS):
        left = 0.0
        for metric, label, colour in parts:
            v = get(s, NMAX, metric)
            val = v[0] if v else 0.0
            ax.barh(i, val, left=left, height=0.62, color=colour, edgecolor="white", linewidth=1.5,
                    label=label if i == 0 else None)
            left += val
        ax.text(left + 0.6, i, f"{left:.1f}%", va="center", fontsize=7, color=MUTED)
    ax.set_yticks(range(len(STRUCTS)), STRUCTS)
    ax.invert_yaxis()
    ax.set_xlabel("Overhead, % of the raw Person Object bytes")
    ax.set_title(f"Storage overhead, n = {NMAX:,}", loc="left")
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, max(ax.get_xlim()[1], 45))
    ax.legend(frameon=False, ncol=2, loc="upper center", bbox_to_anchor=(0.45, -0.25))
    save(fig, "fig4_storage_overhead")


def fig_mixed():
    """Mixed workload: read latency and hit rate by replacement rate, cache on / off."""
    tags = [("_p0.0", "0%"), ("_p0.01", "1%"), ("", "10%")]
    data = [(lab, rows(f"mixed{t}_summary.csv")) for t, lab in tags]
    data = [(lab, rs) for lab, rs in data if rs]
    if not data:
        return
    configs = [("cache off", "#eda100", "///"), ("cache on (vault scope)", "#e87ba4", None),
               ("cache on (group scope)", "#6250d6", "..")]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(W2, 2.5))
    width = 0.26
    for j, (cfg, colour, hatch) in enumerate(configs):
        xs, ys, lo, hi, hr = [], [], [], [], []
        for i, (lab, rs) in enumerate(data):
            r = next((x for x in rs if x["config"] == cfg), None)
            if r is None:
                continue
            xs.append(i + (j - 1) * width)
            ys.append(f(r["read_us_mean"]))
            lo.append(f(r["read_us_mean"]) - f(r["read_us_ci_lo"]))
            hi.append(f(r["read_us_ci_hi"]) - f(r["read_us_mean"]))
            hr.append(f(r["hit_rate_pct_mean"]))
        a1.bar(xs, ys, width=width - 0.02, color=colour, edgecolor="white", linewidth=1.0,
               hatch=hatch, label=cfg)
        a1.errorbar(xs, ys, yerr=[lo, hi], fmt="none", ecolor=INK, capsize=2, elinewidth=0.8)
        if cfg != "cache off":
            a2.bar(xs, hr, width=width - 0.02, color=colour, edgecolor="white", linewidth=1.0,
                   hatch=hatch, label=cfg)
            for x, h in zip(xs, hr):
                a2.text(x, h + 1.0, f"{h:.0f}%", ha="center", fontsize=6.5, color=MUTED)
    n = int(float(data[0][1][0]["size"]))
    for ax in (a1, a2):
        ax.set_xticks(range(len(data)), [lab for lab, _ in data])
        ax.set_xlabel("Share of operations that replace a Person Object")
        ax.grid(axis="x", visible=False)
    a1.set_ylabel("Mean authenticated read, µs")
    a1.set_title(f"Read latency, n = {n:,} (Zipf reads, s = 1)", loc="left")
    a2.set_ylabel("Cache hit rate, %")
    a2.set_title("Cache hit rate", loc="left")
    a2.set_ylim(0, 100)
    fig.legend(*a1.get_legend_handles_labels(), frameon=False, ncol=3, loc="upper center",
               bbox_to_anchor=(0.5, -0.09))
    save(fig, "fig5_mixed_workload")


def fig_sensitivity():
    """Class distribution under the baseline and four parameter changes (largest size)."""
    S, T = rows("sensitivity.csv"), rows("sensitivity_transitions.csv")
    if not S:
        return
    n = max(int(r["size"]) for r in S)
    base = {c: 0 for c in CLASSES}
    for r in T:
        if int(r["size"]) == n and r["scenario"] == "rho_0":
            base[r["from"]] += int(r["count"])
    bars = [("Baseline (thresholds 0.5/1.0/1.5, ρ = 0.5)", {c: 100 * base[c] / n for c in CLASSES}, None)]
    names = {"thresholds_-0.1": "Thresholds −0.1", "thresholds_+0.1": "Thresholds +0.1",
             "rho_0": "ρ = 0", "rho_1": "ρ = 1"}
    for key, lab in names.items():
        r = next(x for x in S if x["scenario"] == key and int(x["size"]) == n)
        bars.append((lab, {c: f(r[f"new_pct_{c}"]) for c in CLASSES}, f(r["pct_changed"])))
    fig, ax = plt.subplots(figsize=(W2, 2.3))
    for i, (lab, dist, changed) in enumerate(bars):
        left = 0.0
        for c, colour in zip(CLASSES, CLASS_COLOURS):
            ax.barh(i, dist[c], left=left, height=0.62, color=colour, edgecolor="white", linewidth=1.5,
                    label=c if i == 0 else None)
            if dist[c] >= 6:
                ax.text(left + dist[c] / 2, i, f"{dist[c]:.1f}", ha="center", va="center", fontsize=6.5,
                        color="white" if c in ("High", "Critical", "Medium") else INK)
            left += dist[c]
        if changed is not None:
            ax.text(101.5, i, f"{changed:.1f}% changed", va="center", fontsize=7, color=MUTED)
    ax.set_yticks(range(len(bars)), [b[0] for b in bars])
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel(f"Share of events, % (n = {n:,})")
    ax.set_title("Risk-class distribution under parameter changes", loc="left")
    ax.grid(False)
    ax.legend(frameon=False, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.28))
    save(fig, "fig6_sensitivity")


def fig_groups():
    """ZTV group sizes and heights at the largest size (R1.15)."""
    r = next((x for x in B if x["structure"] == "ZTV" and int(x["size"]) == NMAX), None)
    if r is None or not r.get("group_sizes_LMHC"):
        return
    sizes = list(map(int, r["group_sizes_LMHC"].split("/")))
    heights = list(map(int, r["group_heights_LMHC"].split("/")))
    fig, ax = plt.subplots(figsize=(W1, 2.2))
    ax.bar(range(4), sizes, width=0.6, color=CLASS_COLOURS, edgecolor="white", linewidth=1.5)
    for i, (s, h) in enumerate(zip(sizes, heights)):
        ax.text(i, s + max(sizes) * 0.02, f"{s:,}\nheight {h}", ha="center", va="bottom", fontsize=7)
    mb = get("MB-tree", NMAX, "height")
    ax.set_xticks(range(4), CLASSES)
    ax.set_ylabel("Person Objects in group")
    ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("{x:,.0f}"))
    ax.set_ylim(0, max(sizes) * 1.3)
    ax.set_title(f"ZTV risk groups, n = {NMAX:,} (single MB-tree height {int(mb[0]) if mb else '?'})",
                 loc="left")
    ax.grid(axis="x", visible=False)
    save(fig, "fig7_group_sizes")


if __name__ == "__main__":
    if not B:
        raise SystemExit(f"no results in {R}; run bench.py first")
    print(f"figures for the {DATASET} dataset ->  figures/{DATASET}/")
    scale_plot("build_us_per_record", "Insertion cost (build)", "µs per Person Object",
               "fig1_build_cost", STRUCTS)
    scale_plot("read_us", "Point read (authenticated except B+ tree)", "µs per read",
               "fig2_read_latency", STRUCTS,
               extra=[("ZTV, cached (verified earlier)", "cached_us", "ZTV")],
               labels={"B+ tree": "B+ tree (no verification)", "ZTV": "ZTV, first read (cache empty)"})
    fig_updates()
    fig_storage()
    fig_mixed()
    fig_sensitivity()
    fig_groups()
