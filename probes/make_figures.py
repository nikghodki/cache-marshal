#!/usr/bin/env python3
"""Render the project figures from the captured experiment JSONs in ../results.

Every number plotted here comes from a JSON produced by a probe run on the lab
fleet (see docs/portability.md and docs/cache-behavior-model.md for what each
experiment measured). The six-engine matrix figure is rendered from the
validated table in docs/portability.md — it is documentation, not new data.

Usage:  python3 probes/make_figures.py   (needs matplotlib; writes docs/figures/*.png)
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "results"
FIG = ROOT / "docs" / "figures"
FIG.mkdir(parents=True, exist_ok=True)

ACCENT = "#1f6feb"
WARN = "#d29922"
BAD = "#da3633"
GOOD = "#2ea043"
MUTED = "#8b949e"

plt.rcParams.update({
    "figure.dpi": 150, "savefig.dpi": 150, "savefig.bbox": "tight",
    "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.alpha": 0.25, "grid.linestyle": ":",
    "axes.titlesize": 11, "axes.titleweight": "bold",
})


def load(name):
    with open(RES / name) as f:
        return json.load(f)


# ---------------------------------------------------------------- fig 1
def fig_concurrency():
    d = load("scale-concurrency.json")["results"]
    ks = [r["k"] for r in d]
    hits = [r["hits_gt_90pct"] for r in d]
    med = [r["turn2_med_ratio"] for r in d]
    t1b = [r["turn1_batch_s"] for r in d]
    t2b = [r["turn2_batch_s"] for r in d]

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10.5, 4.2))
    colors = [GOOD if h == k else (WARN if h else BAD) for h, k in zip(hits, ks)]
    a1.bar(range(len(ks)), hits, color=colors)
    a1.set_ylim(0, 17.5)
    a1.set_xticks(range(len(ks)))
    a1.set_xticklabels(["k=%d" % k for k in ks])
    a1.set_ylabel("conversations with >90% turn-2 reuse")
    a1.set_title("Reuse collapses past the slot boundary")
    for x, (h, k) in enumerate(zip(hits, ks)):
        a1.text(x, h + 0.4, "%d/%d" % (h, k), ha="center", fontsize=9)
    ax2 = a1.twinx()
    ax2.plot(range(len(ks)), med, color=ACCENT, marker="o", lw=1.5)
    ax2.set_ylim(0, 1.05)
    ax2.set_ylabel("median reuse ratio", color=ACCENT)
    ax2.tick_params(axis="y", colors=ACCENT)
    ax2.grid(False)
    a1.annotate("cliff between k=8\nand k=12: retention\ncapacity \u2248 running slots",
                xy=(-0.3, 10.6), ha="left", fontsize=9, color=BAD)

    w = 0.36
    a2.bar([x - w / 2 for x in range(len(ks))], t1b, w, label="turn 1 (cold)", color=MUTED)
    a2.bar([x + w / 2 for x in range(len(ks))], t2b, w, label="turn 2 (warm)", color=ACCENT)
    a2.set_xticks(range(len(ks)))
    a2.set_xticklabels(["k=%d" % k for k in ks])
    a2.set_ylabel("batch wall time (s)")
    a2.set_title("Thrash shows up as latency too")
    a2.legend(frameon=False)
    a2.annotate("warm turns stop being warm\nonce k > slots", xy=(1.9, 7.0),
                ha="center", fontsize=9, color=BAD)
    fig.suptitle("Scale test \u2014 concurrent conversations, Basalt lab engine (8 slots)",
                 y=1.02, fontsize=12, fontweight="bold")
    fig.subplots_adjust(wspace=0.42)
    fig.savefig(FIG / "fig-concurrency.png")
    plt.close(fig)


# ---------------------------------------------------------------- fig 2
def fig_context():
    d = load("scale-context.json")["results"]
    labels = [r["label"] for r in d]
    wall = [r["cold_wall_s"] for r in d]
    tps = [r["prefill_tps"] for r in d]
    ratio = [r["turn2_ratio"] for r in d]

    # Three independent panels — a twin axis here let the throughput labels
    # land on the wall bars at 64K, which read as overlapping text.
    fig, (a1, a2, a3) = plt.subplots(1, 3, figsize=(12.5, 4.0))
    a1.bar(labels, wall, color=ACCENT)
    a1.set_ylabel("cold prefill wall (s)")
    a1.set_title("Cold prefill scales\nlinearly with context")
    a1.set_ylim(0, max(wall) * 1.18)
    for x, v in enumerate(wall):
        a1.text(x, v + 0.25, "%.2fs" % v, ha="center", fontsize=9)

    a2.plot(labels, tps, "-o", color=WARN, lw=1.5)
    a2.set_ylabel("prefill throughput (tok/s)")
    a2.set_title("Throughput rises,\nthen plateaus")
    a2.set_ylim(0, max(tps) * 1.25)
    a2.margins(x=0.14)
    for x, v in enumerate(tps):
        a2.annotate(format(v, ","), (x, v), textcoords="offset points",
                    xytext=(0, 9), ha="center", fontsize=9, color=WARN)

    a3.bar(labels, ratio, color=GOOD)
    a3.set_ylim(0.95, 1.015)
    a3.set_ylabel("turn-2 reuse ratio")
    a3.set_title("Reuse holds \u2014 and\nimproves \u2014 at 64K")
    for x, v in enumerate(ratio):
        a3.text(x, v + 0.0015, "%.3f" % v, ha="center", fontsize=9)
    fig.suptitle("Scale test \u2014 context ladder 2K\u219264K tokens, Basalt lab engine",
                 y=1.04, fontsize=12, fontweight="bold")
    fig.savefig(FIG / "fig-context.png")
    plt.close(fig)


# ---------------------------------------------------------------- fig 3
def fig_retention():
    bat = load("battery-results.json")["e4_retention"]
    gaps = bat["gaps"]
    ratios = [h["cached"] / h["prompt"] for h in bat["hist"][1:]]

    nin = load("ninfer-retention-results.json")["retention"][1:]
    ni_gaps = [r["gap_s"] for r in nin]
    ni_r = [r["ratio"] for r in nin]

    # The three series sit within ~0.005 of each other, so per-point value
    # labels collide — the values go in one summary box instead.
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    ax.semilogx(gaps, ratios, "-o", color=ACCENT, label="Basalt \u2014 retained conversation (E4)")
    ax.semilogx(ni_gaps, ni_r, "-s", color=GOOD, label="NInfer \u2014 checkpoint reuse")

    scale_path = RES / "scale-retention.json"
    if scale_path.exists():
        sc = load("scale-retention.json")["results"]
        sc = [r for r in sc if r.get("ratio") is not None and r["gap_s"] > 0]
        if sc:
            ax.semilogx([r["gap_s"] for r in sc], [r["ratio"] for r in sc],
                        "--^", color=WARN, label="Basalt \u2014 scale ladder (3K ctx)")

    ax.set_xlabel("idle gap before the continuation turn (s, log scale)")
    ax.set_ylabel("prefix reuse ratio")
    ax.set_ylim(0.85, 1.02)
    ax.set_title("Reuse survives idle time \u2014 eviction is capacity-driven, not time-driven")
    ax.legend(frameon=False, loc="center", bbox_to_anchor=(0.5, 0.64), fontsize=9)
    ax.text(0.5, 0.42,
            "Basalt E4: 0.995 @ 10\u2013300 s   \u00b7   Basalt scale ladder: 0.991 @ 60\u2013600 s, "
            "0.990 @ 1200 s\nNInfer: 0.99 @ 30\u2013300 s",
            transform=ax.transAxes, ha="center", va="center", fontsize=9,
            bbox=dict(boxstyle="round,pad=0.4", fc="white", ec="#d0d7de"))
    ax.text(0.02, 0.04,
            "Separate failure mode (S2): with idle-unload configured, a 45 s idle gap\n"
            "triggers a model unload \u2014 the next turn pays ~13 s reload at 0% reuse.\n"
            "That is a model-residency event, not a cache-eviction event.",
            transform=ax.transAxes, fontsize=8.5, color=MUTED, va="bottom")
    fig.savefig(FIG / "fig-retention.png")
    plt.close(fig)


# ---------------------------------------------------------------- fig 4
def fig_thrash():
    s3 = load("s3-results.json")
    scale = {r["k"]: r for r in load("scale-concurrency.json")["results"]}
    ni = load("ninfer-retention-results.json")["interleave"]

    labels = ["Basalt, 2 slots\n4 interleaved", "Basalt, 8 slots\n12 concurrent",
              "Basalt, 8 slots\n8 concurrent", "NInfer 6-way\ncontinuation",
              "NInfer 6-way\nshared prefix"]
    vals = [s3["P2_pair_rep"]["ratio"],
            scale[12]["turn2_med_ratio"],
            scale[8]["turn2_med_ratio"],
            ni[0]["ratio"], ni[1]["ratio"]]
    colors = [BAD, BAD, GOOD, GOOD, GOOD]

    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    bars = ax.bar(labels, vals, color=colors, width=0.62)
    ax.tick_params(axis="x", labelsize=9)
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.025, "%.3f" % v,
                ha="center", fontsize=10, fontweight="bold")
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("turn-2 prefix reuse ratio")
    ax.set_title("The same test, two engines: Basalt thrashes past capacity,\n"
                 "NInfer's checkpoint reuse holds under 6-way interleaving")
    ax.axhline(0.9, color=MUTED, lw=0.8, ls=":")
    fig.savefig(FIG / "fig-thrash.png")
    plt.close(fig)


# ---------------------------------------------------------------- fig 5
def fig_keeper():
    e12 = load("e12-results.json")["e12c"]
    nb = load("results_ninfer.json")["probes"]
    groups = ["Basalt\n(no keeper)", "Basalt\n(keeper warmed)", "NInfer"]
    cold = [e12["keeper"]["wall"], e12["new_t30"]["wall"], nb["pair_cold"]["wall"]]
    warm = [None, e12["new_t150"]["wall"], nb["pair_identical_2s"]["wall"]]

    fig, ax = plt.subplots(figsize=(7.5, 4.4))
    xs = range(len(groups))
    w = 0.33
    b1 = ax.bar([x - w / 2 for x in xs], cold, w, label="first turn, cold", color=MUTED)
    b2 = ax.bar([x + w / 2 for x in xs], [x if x else 0 for x in warm], w,
                label="continuation / warmed start", color=ACCENT)
    ax.set_xticks(list(xs))
    ax.set_xticklabels(groups)
    ax.set_yscale("log")
    ax.set_ylim(0.03, 3)
    ax.set_ylabel("first-response wall time (s, log)")
    ax.set_title("What the warming keeper buys: ~5\u00d7 faster session starts")
    for b, v in list(zip(b1, cold)) + [(b, v) for b, v in zip(b2, warm) if v]:
        ax.text(b.get_x() + b.get_width() / 2, v * 1.12, "%.2f" % v,
                ha="center", fontsize=9)
    # axes-fraction placement: the upper-middle band is empty across all groups
    ax.annotate("0.83 s \u2192 0.16 s\nand still 0.17 s at t+150 s\n(keeper keeps the prefix resident)",
                xy=(0.30, 0.78), xycoords="axes fraction", va="top",
                fontsize=9, color=ACCENT)
    ax.legend(frameon=False, loc="upper right")
    fig.savefig(FIG / "fig-keeper.png")
    plt.close(fig)


# ---------------------------------------------------------------- fig 6
def fig_matrix():
    cols = ["Engine", "Identical\none-shot", "Continuation", "Shared\nprefix",
            "cached_tokens\nin usage", "Ground-truth surface", "Warm wall"]
    rows = [
        ["Basalt v0.7.2", "99.9%  (retained)", "99.6%", "93\u201399%", "yes",
         "engine log pp=/c= + /metrics", "0.16\u20130.36 s"],
        ["vLLM v0.35.0", "hit *", "hit *", "hit *", "no",
         "Prometheus counters", "0.59 s"],
        ["NInfer", "99.7%", "98.7%", "98.9%", "yes",
         "serve log + ninfer:* metrics", "0.08\u20130.13 s"],
        ["llama.cpp", "99.8%", "99.0%", "99.2%", "yes",
         "usage + server log", "0.27\u20130.38 s"],
        ["Ollama", "99.8%", "99.0%", "99.2%", "yes",
         "usage + ollama ps", "0.29\u20130.38 s"],
        ["SGLang", "99.95% \u2020", "99.1%", "99.4%", "no",
         "server log #cached-token:", "0.60\u20130.62 s"],
    ]
    green, red, gray = "#e6f4ea", "#fdecea", "#f0f1f2"

    fig, ax = plt.subplots(figsize=(13, 3.6))
    ax.axis("off")
    tbl = ax.table(cellText=rows, colLabels=cols, loc="center",
                   cellLoc="center", colWidths=[0.13, 0.13, 0.11, 0.10, 0.11, 0.24, 0.12])
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(9)
    tbl.scale(1, 1.7)
    for (r, c), cell in tbl.get_celld().items():
        cell.set_edgecolor("#d0d7de")
        if r == 0:
            cell.set_height(cell.get_height() * 1.55)
            cell.set_facecolor("#24292f")
            cell.set_text_props(color="white", fontweight="bold")
            continue
        v = rows[r - 1][c]
        if c in (1, 2, 3):
            cell.set_facecolor(red if v.startswith("0%") else green)
        elif c == 4:
            cell.set_facecolor(green if v == "yes" else gray)
    ax.set_title("Six engines, five cache designs \u2014 measured on identical DGX Spark hardware\n"
                 "* vLLM: hit confirmed by Prometheus counters; OpenAI layer emits no ratio. "
                 "\u2020 SGLang: log-verified; no usage field.",
                 fontsize=10.5, fontweight="bold", pad=14)
    fig.savefig(FIG / "fig-matrix.png")
    plt.close(fig)


# ---------------------------------------------------------------- sheet
def fig_evidence_sheet():
    """One canvas, six compact panels — the 2-page executive PDF's page 2.

    Fonts are sized for ~64% print scale (11in sheet at 7in wide), so panel
    text stays readable where the standalone figures' 9-10pt would not.
    """
    bat = load("battery-results.json")
    conc = load("scale-concurrency.json")["results"]
    ctx = load("scale-context.json")["results"]
    nin_ret = load("ninfer-retention-results.json")
    s3 = load("s3-results.json")
    e12 = load("e12-results.json")["e12c"]
    nb = load("results_ninfer.json")["probes"]

    def panel_title(ax, head, sub):
        lines = sub.count("\n") + 1
        ax.set_title(head, fontsize=11.5, fontweight="bold", pad=8 + 13 * lines)
        ax.annotate(sub, xy=(0.5, 1.0), xycoords="axes fraction", xytext=(0, 6),
                    textcoords="offset points", ha="center", va="bottom",
                    fontsize=9.5, color="#57606a", linespacing=1.25)

    fig, axs = plt.subplots(2, 3, figsize=(11.2, 7.8))
    fig.suptitle("The evidence \u2014 six experiments, our hardware, the engines' own counters",
                 fontsize=14, fontweight="bold", y=0.99)

    # 1 keeper
    ax = axs[0, 0]
    bars = ax.bar(["cold\nsession", "with\nkeeper"], [e12["keeper"]["wall"], e12["new_t30"]["wall"]],
                  color=[MUTED, ACCENT], width=0.55)
    for b, v in zip(bars, [e12["keeper"]["wall"], e12["new_t30"]["wall"]]):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.02, "%.2f s" % v, ha="center", fontsize=11)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("first response (s)", fontsize=10)
    panel_title(ax, "1 \u00b7 Warming keeper",
                "~5\u00d7 faster session starts,\nstill warm at 150 s+")
    ax.tick_params(labelsize=9)

    # 2 concurrency cliff
    ax = axs[0, 1]
    ks = [r["k"] for r in conc]
    hits = [r["hits_gt_90pct"] for r in conc]
    colors = [GOOD if h == k else (WARN if h else BAD) for h, k in zip(hits, ks)]
    ax.bar(range(len(ks)), hits, color=colors)
    ax.set_xticks(range(len(ks)))
    ax.set_xticklabels(["%d" % k for k in ks], fontsize=9)
    ax.set_xlabel("concurrent conversations", fontsize=10)
    ax.set_ylabel("cache hits", fontsize=10)
    ax.set_ylim(0, 17.5)
    ax.annotate("cliff at 8\u219212:\ncapacity = worker slots", xy=(2.6, 12.5),
                ha="center", fontsize=10, color=BAD)
    panel_title(ax, "2 \u00b7 Capacity cliff",
                "100% hits at 8, zero at 16 \u2014\nsilent, unmonitored")
    ax.tick_params(labelsize=9)

    # 3 retention
    ax = axs[0, 2]
    gaps = bat["e4_retention"]["gaps"]
    ratios = [h["cached"] / h["prompt"] for h in bat["e4_retention"]["hist"][1:]]
    ax.semilogx(gaps, ratios, "-o", color=ACCENT, label="Basalt", ms=5)
    ax.semilogx([r["gap_s"] for r in nin_ret["retention"][1:]],
                [r["ratio"] for r in nin_ret["retention"][1:]], "-s", color=GOOD, label="NInfer", ms=5)
    scale_path = RES / "scale-retention.json"
    if scale_path.exists():
        sc = [r for r in load("scale-retention.json")["results"] if r["gap_s"] > 0]
        ax.semilogx([r["gap_s"] for r in sc], [r["ratio"] for r in sc], "--^",
                    color=WARN, label="Basalt scale", ms=5)
    ax.set_ylim(0.85, 1.03)
    ax.set_xlabel("idle gap (s)", fontsize=10)
    ax.set_ylabel("reuse ratio", fontsize=10)
    ax.legend(frameon=False, fontsize=9, loc="lower right")
    panel_title(ax, "3 \u00b7 Idle retention",
                "~99% for 20 minutes \u2014\neviction is capacity-driven")
    ax.tick_params(labelsize=9)

    # 4 context ladder
    ax = axs[1, 0]
    ax.bar([r["label"] for r in ctx], [r["turn2_ratio"] for r in ctx], color=GOOD)
    ax.set_ylim(0.95, 1.015)
    for x, r in enumerate(ctx):
        ax.text(x, r["turn2_ratio"] + 0.0015, "%.3f" % r["turn2_ratio"], ha="center", fontsize=10)
    ax.set_ylabel("turn-2 reuse ratio", fontsize=10)
    panel_title(ax, "4 \u00b7 Context ladder 2K\u219264K",
                "Reuse improves as conversations grow;\ncold cost grows linearly")
    ax.tick_params(labelsize=9)

    # 5 six-engine matrix (compact: engine + three ratios)
    ax = axs[1, 1]
    ax.axis("off")
    rows = [["Basalt", "99.9%", "99.6%", "93\u201399%"],
            ["vLLM", "hit*", "hit*", "hit*"],
            ["NInfer", "99.7%", "98.7%", "98.9%"],
            ["llama.cpp", "99.8%", "99.0%", "99.2%"],
            ["Ollama", "99.8%", "99.0%", "99.2%"],
            ["SGLang", "99.95%\u2020", "99.1%", "99.4%"]]
    green, red = "#e6f4ea", "#fdecea"
    tbl = ax.table(cellText=rows, colLabels=["Engine", "one-shot", "cont.", "shared"],
                   loc="center", cellLoc="center", colWidths=[0.28, 0.27, 0.20, 0.25])
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(9)
    tbl.scale(1, 1.55)
    for (r, c), cell in tbl.get_celld().items():
        cell.set_edgecolor("#d0d7de")
        if r == 0:
            cell.set_facecolor("#24292f")
            cell.set_text_props(color="white", fontweight="bold")
        elif c > 0:
            cell.set_facecolor(red if rows[r - 1][c].startswith("0%") else green)
    panel_title(ax, "5 \u00b7 Six engines",
                "Five different cache designs\n* Prometheus-verified  \u2020 log-verified")

    # 6 thrash contrast
    ax = axs[1, 2]
    scale = {r["k"]: r for r in conc}
    labels = ["Basalt 2 slots,\n4 interleaved", "Basalt 8 slots,\n12 concurrent",
              "Basalt 8 slots,\n8 concurrent", "NInfer 6-way,\ncontinuation",
              "NInfer 6-way,\nshared prefix"]
    vals = [s3["P2_pair_rep"]["ratio"], scale[12]["turn2_med_ratio"], scale[8]["turn2_med_ratio"],
            nin_ret["interleave"][0]["ratio"], nin_ret["interleave"][1]["ratio"]]
    # horizontal bars: five two-line labels do not fit under a 3-inch panel
    bars = ax.barh(labels, vals, color=[BAD, BAD, GOOD, GOOD, GOOD], height=0.6)
    for b, v in zip(bars, vals):
        ax.text(v + 0.03, b.get_y() + b.get_height() / 2, "%.2f" % v, va="center", fontsize=10)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.22)
    ax.set_xlabel("reuse ratio", fontsize=10)
    ax.tick_params(labelsize=9)
    ax.grid(axis="y", visible=False)
    panel_title(ax, "6 \u00b7 Under pressure",
                "One engine collapses to 0,\none holds 98%+")

    fig.tight_layout(rect=(0, 0, 1, 0.965), h_pad=2.2, w_pad=2.0)
    fig.savefig(FIG / "fig-evidence-sheet.png")
    plt.close(fig)


def main():
    for fn in (fig_concurrency, fig_context, fig_retention, fig_thrash,
               fig_keeper, fig_matrix, fig_evidence_sheet):
        fn()
        print("done: " + fn.__name__)


if __name__ == "__main__":
    main()
