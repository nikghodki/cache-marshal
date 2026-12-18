#!/usr/bin/env python3
"""Render the submission figures from the captured experiment JSONs in ../results.

Every number plotted here comes from a JSON produced by a probe run on the lab
fleet (see docs/portability.md and docs/cache-behavior-model.md for what each
experiment measured). The six-engine matrix figure is rendered from the
validated table in docs/portability.md — it is documentation, not new data.

Usage:  python3 make_figures.py     (needs matplotlib; writes docs/figures/*.png)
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
    a1.axvspan(3.5, 4.5, color=BAD, alpha=0.08)
    a1.annotate("cliff between k=8 and k=12:\nretention capacity \u2248 running slots",
                xy=(4, 13.5), ha="center", fontsize=9, color=BAD)

    w = 0.38
    a2.bar([x - w / 2 for x in range(len(ks))], t1b, w, label="turn 1 (cold)", color=MUTED)
    a2.bar([x + w / 2 for x in range(len(ks))], t2b, w, label="turn 2 (warm)", color=ACCENT)
    a2.set_xticks(range(len(ks)))
    a2.set_xticklabels(["k=%d" % k for k in ks])
    a2.set_ylabel("batch wall time (s)")
    a2.set_title("Thrash shows up as latency too")
    a2.legend(frameon=False)
    a2.annotate("warm turns stop being warm\nonce k > slots", xy=(4.6, 6.5),
                ha="center", fontsize=9, color=BAD)
    fig.suptitle("Scale test \u2014 concurrent conversations, Basalt lab engine (8 slots)",
                 y=1.02, fontsize=12, fontweight="bold")
    fig.savefig(FIG / "fig-concurrency.png")
    plt.close(fig)


# ---------------------------------------------------------------- fig 2
def fig_context():
    d = load("scale-context.json")["results"]
    labels = [r["label"] for r in d]
    wall = [r["cold_wall_s"] for r in d]
    tps = [r["prefill_tps"] for r in d]
    ratio = [r["turn2_ratio"] for r in d]

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10.5, 4.2))
    a1.bar(labels, wall, color=ACCENT)
    a1.set_ylabel("cold prefill wall (s)")
    a1.set_title("Cold prefill grows linearly with context")
    for x, v in enumerate(wall):
        a1.text(x, v + 0.2, "%.2fs" % v, ha="center", fontsize=9)
    ax2 = a1.twinx()
    ax2.plot(labels, tps, color=WARN, marker="o", lw=1.5)
    ax2.set_ylim(0, 8000)
    ax2.set_ylabel("prefill throughput (tok/s)", color=WARN)
    ax2.tick_params(axis="y", colors=WARN)
    ax2.grid(False)
    for x, v in enumerate(tps):
        ax2.text(x, v + 250, "%s" % format(v, ","), ha="center", fontsize=9, color=WARN)

    a2.bar(labels, ratio, color=GOOD)
    a2.set_ylim(0.95, 1.01)
    a2.set_ylabel("turn-2 reuse ratio")
    a2.set_title("Reuse holds \u2014 and improves \u2014 at 64K context")
    for x, v in enumerate(ratio):
        a2.text(x, v + 0.0012, "%.3f" % v, ha="center", fontsize=9)
    fig.suptitle("Scale test \u2014 context ladder 2K\u219264K tokens, Basalt lab engine",
                 y=1.02, fontsize=12, fontweight="bold")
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

    fig, ax = plt.subplots(figsize=(7.5, 4.4))
    ax.semilogx(gaps, ratios, "-o", color=ACCENT, label="Basalt \u2014 retained conversation (E4)")
    ax.semilogx(ni_gaps, ni_r, "-s", color=GOOD, label="NInfer \u2014 checkpoint reuse")
    for g, r in zip(gaps, ratios):
        ax.annotate("%.3f" % r, (g, r), textcoords="offset points", xytext=(0, 8),
                    ha="center", fontsize=9)
    for g, r in zip(ni_gaps, ni_r):
        ax.annotate("%.3f" % r, (g, r), textcoords="offset points", xytext=(0, -14),
                    ha="center", fontsize=9)

    scale_path = RES / "scale-retention.json"
    if scale_path.exists():
        sc = load("scale-retention.json")["results"]
        sc = [r for r in sc if r.get("ratio") is not None and r["gap_s"] > 0]
        if sc:
            ax.semilogx([r["gap_s"] for r in sc], [r["ratio"] for r in sc],
                        "--^", color=WARN, label="Basalt \u2014 scale ladder (3K ctx)")
            for r in sc:
                ax.annotate("%.3f" % r["ratio"], (r["gap_s"], r["ratio"]),
                            textcoords="offset points", xytext=(0, 8),
                            ha="center", fontsize=9)

    ax.set_xlabel("idle gap before the continuation turn (s, log scale)")
    ax.set_ylabel("prefix reuse ratio")
    ax.set_ylim(0.9, 1.02)
    ax.set_title("Reuse survives idle time \u2014 eviction is capacity-driven, not time-driven")
    ax.legend(frameon=False, loc="lower right")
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

    labels = ["Basalt prod\n2 slots, interleaved", "Basalt lab k=12\n8-slot engine, over",
              "Basalt lab k=8\nwithin capacity", "NInfer 6-way\ncontinuation",
              "NInfer 6-way\nshared prefix"]
    vals = [s3["P2_pair_rep"]["ratio"],
            scale[12]["turn2_med_ratio"],
            scale[8]["turn2_med_ratio"],
            ni[0]["ratio"], ni[1]["ratio"]]
    colors = [BAD, BAD, GOOD, GOOD, GOOD]

    fig, ax = plt.subplots(figsize=(8.5, 4.4))
    bars = ax.bar(labels, vals, color=colors)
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
    w = 0.35
    b1 = ax.bar([x - w / 2 for x in xs], cold, w, label="first turn, cold", color=MUTED)
    b2 = ax.bar([x + w / 2 for x in xs], [x if x else 0 for x in warm], w,
                label="continuation / warmed start", color=ACCENT)
    ax.set_yscale("log")
    ax.set_ylim(0.03, 3)
    ax.set_ylabel("first-response wall time (s, log)")
    ax.set_title("What the warming keeper buys: ~5\u00d7 faster session starts")
    for b, v in list(zip(b1, cold)) + [(b, v) for b, v in zip(b2, warm) if v]:
        ax.text(b.get_x() + b.get_width() / 2, v * 1.12, "%.2f" % v,
                ha="center", fontsize=9)
    ax.annotate("0.83 s \u2192 0.16 s\nand still 0.17 s at t+150 s\n(keeper keeps the prefix resident)",
                xy=(1.2, 0.5), fontsize=9, color=ACCENT)
    ax.legend(frameon=False, loc="upper right")
    fig.savefig(FIG / "fig-keeper.png")
    plt.close(fig)


# ---------------------------------------------------------------- fig 6
def fig_matrix():
    cols = ["Engine", "Identical\none-shot", "Continuation", "Shared\nprefix",
            "cached_tokens\nin usage", "Ground-truth surface", "Warm wall"]
    rows = [
        ["Basalt v0.7.2", "0%  (conv-scoped)", "99.6%", "93\u201399%", "yes",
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
            cell.set_facecolor("#24292f")
            cell.set_text_props(color="white", fontweight="bold")
            continue
        v = rows[r - 1][c]
        if c in (1, 2, 3):
            cell.set_facecolor(red if v.startswith("0%") else green)
        elif c == 4:
            cell.set_facecolor(green if v == "yes" else gray)
    ax.set_title("Six engines, six cache designs \u2014 measured on identical DGX Spark hardware\n"
                 "* vLLM: hit confirmed by Prometheus counters; OpenAI layer emits no ratio. "
                 "\u2020 SGLang: log-verified; no usage field.",
                 fontsize=10.5, fontweight="bold", pad=14)
    fig.savefig(FIG / "fig-matrix.png")
    plt.close(fig)


# ---------------------------------------------------------------- fig 7
def fig_architecture():
    import numpy as np
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    fig = plt.figure(figsize=(11, 7))
    ax = fig.add_subplot(111, projection="3d")

    def slab(x, y, z, dx, dy, dz, color, alpha=0.9):
        verts = [
            [(x, y, z), (x + dx, y, z), (x + dx, y + dy, z), (x, y + dy, z)],
            [(x, y, z + dz), (x + dx, y, z + dz), (x + dx, y + dy, z + dz), (x, y + dy, z + dz)],
            [(x, y, z), (x + dx, y, z), (x + dx, y, z + dz), (x, y, z + dz)],
            [(x, y + dy, z), (x + dx, y + dy, z), (x + dx, y + dy, z + dz), (x, y + dy, z + dz)],
            [(x, y, z), (x, y + dy, z), (x, y + dy, z + dz), (x, y, z + dz)],
            [(x + dx, y, z), (x + dx, y + dy, z), (x + dx, y + dy, z + dz), (x + dx, y, z + dz)],
        ]
        pc = Poly3DCollection(verts, facecolor=color, edgecolor="#24292f",
                              linewidths=0.8, alpha=alpha)
        ax.add_collection3d(pc)

    # top: gateway + automations (dgx-1)
    slab(0, 0, 6.2, 10, 4, 1.0, "#ddf4ff")
    ax.text(5, 2, 7.9, "OpenClaw gateway  \u00b7  dgx-1\n"
                       "automations (10-min cycles): keeper-refresh \u00b7 artifact-pull",
            ha="center", va="center", fontsize=9.5, fontweight="bold", color="#0969da")

    # middle: OpenShell cage with the four tools inside
    slab(0, 0, 3.0, 10, 4, 2.2, "#fff8c5", alpha=0.55)
    ax.text(5, 2, 5.55, "OpenShell sandbox \u2014 Landlock + seccomp + network namespace\n"
                        "default-deny egress  \u00b7  one rule: the engine's host:port, bound to 4 binaries",
            ha="center", va="center", fontsize=9.5, fontweight="bold", color="#7d4e00")
    for i, tool in enumerate(["metrics.py", "keeper.py", "budget.py", "probe.py"]):
        slab(0.7 + i * 2.35, 1.2, 3.1, 1.9, 1.6, 0.9, "#1f6feb", alpha=0.92)
        ax.text(0.7 + i * 2.35 + 0.95, 2.0, 3.15, tool, ha="center", va="bottom",
                fontsize=8.5, color="white", fontweight="bold")

    # bottom: engine fleet (dgx-2)
    slab(0, 0, 0, 10, 4, 1.0, "#dafbe1")
    ax.text(5, 2, -0.7, "dgx-2 lab engines\n"
                        "Basalt  \u00b7  vLLM  \u00b7  NInfer  \u00b7  llama.cpp  \u00b7  Ollama  \u00b7  SGLang",
            ha="center", va="center", fontsize=9.5, fontweight="bold", color="#1a7f37")

    # arrows: gateway -> cage, cage -> engines, and the denied egress
    ax.quiver(5, 2, 6.1, 0, 0, -0.8, color="#0969da", arrow_length_ratio=0.25, lw=2)
    ax.text(5.4, 2, 5.9, "isolated agent turns", fontsize=8.5, color="#0969da")
    ax.quiver(5, 2, 2.9, 0, 0, -0.8, color="#1a7f37", arrow_length_ratio=0.25, lw=2)
    ax.text(5.4, 2, 2.6, "the one allowed egress", fontsize=8.5, color="#1a7f37")
    ax.quiver(10.2, 2, 4.1, 2.0, 0, 0, color=BAD, arrow_length_ratio=0.2, lw=2)
    ax.text(12.4, 2, 4.5, "internet \u2014 DENIED at the kernel\n(curl https://example.com \u2192 exit 7)",
            ha="center", fontsize=8.5, color=BAD, fontweight="bold")

    ax.set_xlim(0, 14)
    ax.set_ylim(-1, 5)
    ax.set_zlim(-1.5, 9)
    ax.set_axis_off()
    ax.view_init(elev=16, azim=-58)
    ax.set_title("Cache Marshal \u2014 always-on, kernel-caged, evidence-logging",
                 fontsize=13, fontweight="bold", pad=0)
    fig.savefig(FIG / "fig-architecture.png")
    plt.close(fig)


def main():
    for fn in (fig_concurrency, fig_context, fig_retention, fig_thrash,
               fig_keeper, fig_matrix, fig_architecture):
        fn()
        print("saved " + FIG.name + "/" + fn.__name__.replace("fig_", "fig-") + ".png")


if __name__ == "__main__":
    main()