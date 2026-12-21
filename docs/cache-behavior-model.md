# Basalt KV Prefix-Cache Behavior Model — empirically established 2026-12-18

Tested on two Basalt engines, GB10 (DGX Spark):
- **Lab**: dgx-2, container `basalt-lab`, Qwen4-35B-A3B **NVFP4**, loopback 127.0.0.1:8300, ctx=131072, max_running=8, kv=int8, spec=6. Config/key in `/home/lab/basalt-lab/`; totals at `config.totals.json`.
- **Prod**: dgx-1, the production Basalt container, Qwen4-35B-A3B **MXFP8**, max_running=2, ctx=1048576.

**Ground truth** (client-side TTFT is unreliable — first SSE chunk precedes prefill):
1. Per-response `usage.prompt_tokens_details.cached_tokens` (+ `timings.cache_n`) — API-readable.
2. Engine log per-request lines: `pp=<prompt>/<cached>c` (`docker logs`).
3. Totals file (requests/prompt/reused/written).

Scripts (all in [`probes/lab/`](../probes/lab/)): `lab_battery.py` (E2/E4/E6/E7/E8), `lab_e9_e10.py`, `lab_e11.py`, `lab_e12.py`, `lab_s1_session_headers.py`, `lab_s2_idle_unload.py`, `lab_s3_pressure.py`, `scale_basalt.py`, `pressure_load.py` (S4). Raw results: [`results/`](../results/) (`battery-results.json`, `e9-e10-results.json`, `e11-results.json`, `e12-results.json`, `s1-results.json` to `s3-results.json`, `scale-*.json`, `pressure-sustained.json`).

## The model (8 rules, each with evidence)

| # | Rule | Evidence |
| --- | --- | --- |
| 1 | **Matching is message-granular**: complete byte-identical messages match; **mid-message token sharing never matches** | E11-R2 (identical one-shot = 99.9%) vs E9 (same doc, unique question tails = 0c always) |
| 2 | **Matching is cross-conversation**: a new conversation hits *any* held cells, not just its own | E6 (new conv sharing system prefix = 93.5% turn-1), E11-R3 (same-S diff-tail = 71% = system size), E7 (fork = 99.4%) |
| 3 | **Growing-history continuation ≈ 99.5%** from turn 2; prefill 2.0s → 0.2s | E1 (5 turns), E2 |
| 4 | **No thrashing up to 8 interleaved conversations** (lab, max_running=8): every conv holds 0.995 | E2 (k=2/4/8) |
| 5 | **Retention ≥ 300 s idle** for held conversations (lab, idle) | E4 (10s/60s/300s gaps all 0.994) |
| 6 | **Completed one-shots are retained** (≥2 s tested; lab idle) | E11-R2 |
| 7 | **Fork/sub-agent inheritance ≈ 99.4%**: exact message copy + new turn | E7 |
| 8 | **Compaction costs one full re-prefill**, reuse re-establishes next turn | E8 |

## The prod mystery — RESOLVED (probe artifact, not engine failure)

Early probes (p1/p1b/p1c/p1d on prod) showed 0c for "identical content" one-shots. Cause: **every probe request carried a unique question tail**, so under message-granular matching nothing could ever align — the probes were structurally unmatchable, on any engine, under any load. The "agents get 0% reuse" claim was an artifact of probe shape, not of Basalt and not of contention. Real agent workloads (growing history + identical system prompts) already hit 99%+ within conversation and 71–93% across conversations.

**Open question at the time (prod pressure) — since resolved by S3 below (slot-cycling eviction at `max_running=2`):** p1b's D1 (byte-identical first message replayed ~15 s later, prod) got 0c while the lab retains one-shots ≥2 s and conversations ≥300 s idle. Suggests completed non-primary conversations release faster under prod pressure (173K-token holder + max_running=2). Not cleanly isolated — candidate follow-up (byte-identical repeat under hog on lab; prod-side test needs care).

## What an optimizing agent can actually do (surface + measured deltas)

| Lever | Mechanism | Measured delta |
| --- | --- | --- |
| **Prefix warming** | Keep the agent's system message (identity + tool schemas) held — one warm keeper conversation or sequencing — so every NEW conversation starts warm | New-conv turn 1: 0% → **71–93%** hit; ~4.6K prompt tokens → ~0.3K recomputed; ~1.0s → ~0.2s (E6/E11-R3) |
| **Fork discipline** | Schedule sub-agent forks while the parent conversation is held | Fork turn: **99.4%** inherited (E7) |
| **Compaction timing** | Track compaction events; batch/defer during active windows; pre-warm post-compaction | Each compaction costs 1 re-prefill; recovery next turn (E8) |
| **Anti-pattern guidance** | Never rely on mid-message duplication (pasted docs in user messages); structure shared context as messages | Mid-message sharing = 0c always (E9) |
| **Pressure-aware sequencing** | Monitor held-cell pressure; on prod-like contention, prioritize which conversations stay held | Retention capacity ≈ `max_running` (S3): sequence work to ≤ slots |

**Honest assessment:** for well-formed agent conversations the engine already delivers ~99% — the marshal's gains are (a) eliminating cold starts of *new* conversations via prefix warming (the headline, directly measurable), (b) preventing losses (compaction, mid-message anti-patterns, pressure). Incremental, not transformative. The novel artifact is the **behavior model itself** (nobody has mapped Basalt-family cache semantics publicly) plus an agent that continuously measures, applies, and proves it against engine counters.

## E12 — memory footprint + keeper economics (2026-12-18, lab)

- **Held-KV cost ≈ 9.4 MiB per 1K prompt tokens**: a 43,355-token conversation held 407 MiB (MemAvailable delta, host ground truth). Engine `kv_room` = 12 GiB for 1M tokens (≈12 KiB/token) — same order. A full 131K lab context ≈ 1.2–1.5 GiB.
- **Release is gradual, not instant**: ~180 MiB of the 407 returned within 60 s idle; the remainder still held at 150 s+ (consistent with E4's 300 s). On prod, release looked faster (p1b-D1 data point); S3 later explained that as slot-cycling eviction, not a memory effect.
- **The minimal warming-keeper works**: a system-message-only conversation (4,634 tokens) made **every new conversation sharing that prefix hit 99.6% at +30 s AND +150 s idle, zero touch** — 0.16 s vs 0.83 s cold (≈5×). Keeper cost ≈ 45–55 MiB expected at the measured rate (the 12 MiB sampled delta was masked by the big conv's concurrent release — caveat).
- **No runtime KV swap/pin/evict API**: metrics show `swap: null`; memory knobs are startup-only (`--kv-pool/--no-kv-pool`, `--max-running`, `--max-context`, `--idle-unload`, `--model-cache-mib`, `--min-free-vram-mib`). Metrics expose engine-internal guards: `conversation_cache_slots: 4`, `conversation_cache_min_free_mib: 2560`, `elastic_kv_ceiling`, `arena_mib`, `ram_experts_mib`, `expert_cache_mib`, `vram_free_mib`.

## Metrics surface for the marshal (discovered 2026-12-18)

- `GET /metrics` (API-key auth) — JSON: engine internals, live state (`slots.active`, `queue_depth`), **per-request history with `reused`, `ttft_s`, `prompt_ms`, slot id**, totals (prompt/reused/written), `ram_parts` (experts/page_cache/other), hardware (temp/power/util/clocks), models.
- `GET /api/state/stream` (SSE, auth) — per-slot live `ctx_used`, state, reused, ttft.
- `GET /api/logs/stream` (SSE, auth) — engine log stream.
- `/` — Basalt web dashboard (HTML/JS UI; `/api/pricing` 404 on lab).
- The marshal polls these instead of scraping docker logs; per-response `usage.prompt_tokens_details.cached_tokens` remains the per-request truth.

## S1–S3 — flag semantics + cache-under-pressure (2026-12-18)

**S1 — `--session-headers` is a no-op for cache matching.** Identical content matched at 1.000 across *different* X-Session values and even with *no* header; headers are not recorded in /metrics. Matching is fully content-based and global. (No-op for other purposes untested.)

**S2 — `--idle-unload N` = model-level unload.** After N s idle the engine unloads the model (`model unloads after 30.0 s idle`) and conversation KV goes with it. Resume cost = model load + expert warm-up (**~13.3 s** measured) + one cold prefill; caching re-establishes immediately (next turn 0.993). This is the true "mount-on-demand" knob — memory-vs-resume-latency, at model granularity, not conversation granularity. Bonus surface: the engine logs live KV occupancy (`kv 0.1/12.1GiB cuda0 elastic slots=8 ceiling=1048576`).

**S3 — retention capacity ≈ `max_running`; interleaving past it thrashes everything.** With max_running=2 + a 100K-token holder:
- ≤2 interleaved conversations: identical one-shot replays hit **0.999–1.000 @2s/@15s/@17s**; growing conversation continued at 0.993. Delay is NOT the driver.
- 4–5 interleaved conversations: **every request misses** — including continuations 1.5 s after their own previous turn. LRU eviction cascade.
- With E2 (8 convs @ max_running=8 → all 0.995): **interleaved conversations beyond the slot count evict each other's KV.**

**Prod D1 mystery — RESOLVED.** Prod runs max_running=2; between A1 and D1, B1/B2/C1 cycled the second slot (the assistant session held the first) → A1's cells were evicted. Not MXFP8, not the gateway path, not the delay: **slot-cycling eviction.** Operational implication: a prod engine at max_running=2 caches only the last ~2 conversations; everything else re-prefills. Raising max_running (batch windows cost memory) or sequencing agent work to ≤ slots is a direct, measurable fleet cache win.

**S4 — the cliff holds under sustained load, and one sample does not show it (2026-12-21).** `pressure_load.py` keeps K multi-turn conversations going for two to three minutes on the 8-slot lab engine (each with its own ~1,550-token system prompt). K=8: **241/241** later turns above 0.9 reuse, median 0.979, 3.29 s per turn. K=12, two runs: **7/175 and 7/173** later turns above 0.9, median reuse 0.000, 10.97 s and 10.41 s per turn — slower than the cold first turns at K=8 (3.96 s), because each turn is prefilled from scratch and also waits in the queue. During the K=12 runs `/metrics` never showed 8/8 slots active: it showed 1–6 active with 6–11 queued. The budget check that warned on `slots_active >= slots_total` therefore said OK throughout; it now samples for 20 s and compares peak active + queued with the slot count (WARN at K=12 with 11.6% window reuse over 25 requests; OK at K=8 with 97.8% over 50 requests). Raw: `results/pressure-sustained.json` and `results/pressure-sustained/`.

**Cold-start footnote:** first request after engine restart pays ~13 s expert warm-up (S1 H1: 4.3K prompt took 13.7 s; S3 P1: 101K took 15.6 s).

**Sandbox real binary paths (openclaw-sandbox:trixie-slim-os):** `/usr/bin/python3.13`, `/usr/bin/curl`, `/usr/bin/dash` (real path of `/bin/sh`), `/usr/bin/bash` — for policy `binaries` lists (docs require real paths, not symlinks).

**Granularity floor for cross-conversation matching (Marshal keeper build, 2026-12-18):** a ~75-token system prefix shared across two conversations matched **0.0**; the same test with a ~3.1K-token system prefix matched **99.2%** (3057/3081, zero touch, +3 s). Shared messages must be large enough to form cacheable blocks — sub-~1K-token prefixes may never match. Real agent system prompts (identity + tool schemas) are thousands of tokens, so warming keepers should hold the real prompt, not a toy. (Exact block/cell size unmeasured — see Not yet tested.)

## Not yet tested

- `--kv-pool` / `--no-kv-pool` effects on retention/matching/memory.
- `conversation_cache_*` knobs (defaults observed: slots=4, min_free_mib=2560) and whether they are config-file adjustable.
- Exact eviction order (LRU vs recency-by-slot) beyond capacity — P4 shows the cascade, not the order.
