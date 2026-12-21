# Cache Marshal

An AI agent that tends the KV prefix cache of local inference engines —
keeping what will run next resident, retiring what won't, and logging every
decision with the measurement that justified it. Runs always-on inside an
OpenShell kernel cage whose only network exit is the engine it serves.

Validated on **six** engines — Basalt, vLLM, NInfer, llama.cpp, Ollama,
SGLang — on identical DGX Spark hardware: [docs/portability.md](docs/portability.md).

> **Demo:** [demo/cache-marshal-demo.mp4](demo/cache-marshal-demo.mp4)
> (2:38, 1080p, narrated) — the problem (cold prefill, ended conversations
> holding cache, the slot-count cliff) → architecture → a keeper round on
> the live engine → the gains → the cage turn (an injected
> `curl https://example.com` denied by the kernel, logged, and reported) →
> six engines. Terminal segments replay output captured from the live system
> (no mock data); the agent turn is time-compressed from 4:06. Animated with
> Remotion and narrated by an AI voice (Edge TTS); the video source is not in
> this repo.
>
> The earlier cut (slides plus live terminal segments, ~2:20) is
> [demo/demo.mp4](demo/demo.mp4). Reproduce that one with
> `MARSHAL_DEMO_HOST=user@host vhs demo/demo.tape && python3 demo/build_video.py`
> — one orchestrated player command (`demo/player.sh`) plus an assembly
> script that trims and interleaves the slides; needs [VHS](https://github.com/charmbracelet/vhs)
> and SSH access to your gateway host.

## What you get — measured, not vibes

- New agent sessions start **~5× faster** (0.83 s → 0.16 s first response):
  a ~45 MiB warming keeper holds the shared system prefix resident, and every
  new conversation sharing it hits **99.2–99.6% on turn 1**, zero-touch
  through twenty minutes idle (scale ladder: 0.990–0.991 at 60–1200 s gaps).
- Dead conversations stop squatting on cache — **9.4 MiB per 1K tokens** held
  (a 43K-token conversation ≈ 400 MiB after it ends) — reclaimed and reported.
- Sub-agent forks inherit **99.4%** of the parent's context (Basalt), so
  fan-out stops re-reading everything.
- The engine can't be prompt-injected into touching prod: the agent's only
  network exit is one engine, kernel-enforced. Demonstrated: an injected
  `curl https://example.com` died with exit 7 inside the sandbox, got logged
  with its evidence, and the agent carried on with its job.
- A fleet finding you can act on: on Basalt, **retention capacity ≈ the
  engine's `max_running` slot count** — interleave more conversations than
  slots and the cache LRU-thrashes (everything misses, even 1.5 s
  continuations). The scale ladder pinned the boundary exactly: k=8 → **8/8**
  reuse on the 8-slot lab engine, k=12 → **2/12**, k=16 → **0/16**.
- **The engines disagree about what a "cache hit" is.** Basalt matches whole
  messages against conversations it still retains: a byte-identical one-shot
  repeat hits 99.9%, but text shared mid-message never matches, and once more
  conversations interleave than the engine has slots, everything misses.
  vLLM (block hashing), NInfer (checkpoint reuse), llama.cpp and Ollama (slot
  KV), and SGLang (radix tree) all hit identical one-shots (99.7–99.95% where
  a ratio is available), and NInfer held 98%+ through a 6-way interleave.
  Same agent, same battery, six different truth surfaces.

Every number was measured on two NVIDIA DGX Spark nodes (GB10, 128 GB unified
memory): OpenClaw 2026.12.15, OpenShell 0.1.12, six serving engines. No number
is estimated — every claim links to a probe script and raw results in
[`results/`](results/), and every figure regenerates with one command
(`python3 probes/make_figures.py`).

## How it works

The Marshal is a first-class agent (own workspace, identity, operating rules)
running on ten-minute automation cycles through the OpenClaw gateway. Four
boring, stdlib-only tools do the work: `metrics.py` reads the engine's live
counters, `budget.py` checks headroom/slots/reuse against floors (exit code
drives action), `keeper.py` owns the warming conversation's lifecycle, and
`probe.py` runs before/after evidence probes. Every action lands in a decision
log as `{ts, action, evidence, reason}` — real-clock timestamps, no claims
without a measurement. Full deployment guide:
[docs/architecture.md](docs/architecture.md) ·
[docs/runbook.md](docs/runbook.md).

The security model is the point: the sandbox policy allows writes only to
the two workspace roots (`/sandbox`, `/agent`), `/tmp` and `/dev/null`, and
has exactly one network rule — the engine's host:port, bound to real binary
paths. Deny-by-default at the kernel: Landlock, seccomp,
a network namespace whose only egress is that rule.
[`policy/openshell-policy.yaml`](policy/openshell-policy.yaml).

## How this differs

Recent systems (Mooncake, KVFlow, LMCache, and the broader agentic-serving
wave) manage caches *inside* the serving stack — schedulers, learned eviction
policies, storage tiers. The Cache Marshal takes the opposite tack: the cache
is tended from *outside*, by an autonomous agent, on engines that don't know
it exists. And because that agent has real infrastructure access, it lives in
a cage with exactly one network exit. The engines never need to know an agent
is there — that's the difference between a feature and a coworker.

## Engine support

Six validated, five distinct cache designs. The behavior matrix, per-engine
notes, porting checklist, and the "what transfers vs. what doesn't" analysis
are in [docs/portability.md](docs/portability.md). Mapping a seventh engine
is an afternoon: the probe battery rebuilds the behavior model from the
engine's own counters, and the tooling degrades gracefully (it reports
explicitly when a metric doesn't exist instead of fabricating a ratio).

## Quickstart

Full walkthrough in [docs/runbook.md](docs/runbook.md). The short version:

1. Install OpenShell **v0.1.12** (0.1.13 dropped the arm64 deb — the installer
   accepts a version pin) and OpenClaw under Node ≥ 26.12.
2. Build the sandbox image: base `openclaw-sandbox:trixie-slim`, then the
   derived layer in `sandbox-image/Dockerfile.os`.
3. `openclaw agents add marshal --workspace <dir>`; drop in `marshal/`,
   `MARSHAL.md`, and the policy file.
4. Config: `agents.defaults.sandbox {mode: all, backend: openshell, scope:
   session, workspaceAccess: rw}` + plugin `{from: <derived tag>, mode:
   mirror, policy: <path>}`.
5. Run the gateway as a systemd user service; add two automations:
   `keeper-refresh` (agent job, every 10m) and `artifact-pull` (command job).
6. Point the tools at **any OpenAI-compatible engine** via `MARSHAL_ENGINE`
   (six validated — see `docs/portability.md`), then run the battery once to
   map that engine's semantics before trusting the keeper.

## Layout

| Path | What |
| --- | --- |
| `marshal/` | The agent: role docs, tools (metrics/keeper/probe/budget — engine-family aware), artifact puller |
| `docs/portability.md` | **Validated behavior matrix across six engines** + porting checklist |
| `docs/cache-behavior-model.md` | The Basalt KV-cache behavior map (E1–E12, S1–S3 experiments) |
| `docs/architecture.md` | Always-on deployment: gateway service, automations, sandbox, puller |
| `docs/runbook.md` | Full reproduction walkthrough + the pitfall catalog |
| `docs/figures/` | Every plot, regenerated from `results/` by `probes/make_figures.py` |
| `probes/` | Experiment scripts — prod probes, lab batteries, multi-engine tooling, figure generator |
| `policy/openshell-policy.yaml` | Sandbox policy: filesystem roots + single-engine network rule |
| `sandbox-image/Dockerfile.os` | Derived sandbox image (pre-creates `/sandbox` + `/agent`) |
| `results/` | Raw JSON results per engine/battery + a sample decision log |
| `demo/` | Narrated demo video; the earlier cut with its VHS tape and build scripts |
| `CONTRIBUTING.md` | How to add an engine family, run the battery, and send PRs |

## Honest scope

- Gains are scale-dependent. A healthy single conversation already gets ~99.5%
  from the engine; the Marshal's wins compound with many sessions, large tool
  prompts, sub-agents, and load.
- The engine exposes no runtime pin/evict API (Basalt; the others vary). The
  Marshal works at the conversation level — warm, retire, sequence, explain.
  Policy, not surgery.
- The behavior model is per-engine. Message-granular matching and slot-count
  retention are *Basalt* behaviors; the other five engines differ (some
  fundamentally). The probe suite in `probes/` rebuilds the map for a new
  engine in minutes — that's the deliverable, not any single engine's numbers.
- The memory-cost figure (9.4 MiB/1K tokens) rests on a single careful
  measurement; the re-verification probe couldn't move the metric it needed,
  so treat it as flagged, not confirmed.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) — especially if you run a different
engine and want to validate it: the battery and the porting checklist make
that a well-defined contribution.

## License

MIT — see [LICENSE](LICENSE).