<div align="center">

# Cache Marshal

**An agent that tends the KV prefix cache of local inference engines every
ten minutes, from inside a kernel cage with exactly one network exit.**

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python: stdlib only](https://img.shields.io/badge/python-stdlib%20only-3776AB?logo=python&logoColor=white)](marshal/tools)
[![Engines validated: 6](https://img.shields.io/badge/engines%20validated-6-2ea043)](docs/portability.md)
[![Agent: OpenClaw](https://img.shields.io/badge/agent-OpenClaw%202026.12.15-f97316)](docs/runbook.md)
[![Sandbox: OpenShell](https://img.shields.io/badge/sandbox-OpenShell%200.1.12-76b900)](policy/openshell-policy.yaml)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

[Demo](#demo) ·
[Quickstart](#quickstart) ·
[How it works](#how-it-works) ·
[Security model](#security-model) ·
[Results](#results) ·
[Engine support](#engine-support) ·
[Docs](#documentation)

<a href="demo/cache-marshal-demo.mp4">
  <img src="docs/assets/demo-round.gif" width="880"
       alt="A Cache Marshal keeper round on the live engine: refresh the keeper, check the budget, write one decision-log line">
</a>

<sub>One keeper round on the live engine, replayed from captured output.
<a href="demo/cache-marshal-demo.mp4">Watch the full narrated demo (2:38)</a>.</sub>

</div>

---

Local inference engines keep a KV prefix cache, and almost nobody looks after
it. Three things go wrong as soon as more than one agent shares an engine:

- **Every new session starts cold.** The shared system prompt and tool
  schemas are re-read from scratch — 0.83 s to the first response on our
  hardware, for a prompt the engine has already processed.
- **Finished conversations keep holding memory.** Nothing retires them, and
  nothing reports what they cost.
- **Past the engine's slot count, the cache thrashes and no request fails.**
  On Basalt, 8 concurrent conversations on an 8-slot engine reuse 8/8; 12
  reuse 2/12; 16 reuse 0/16. Held for minutes, 8 conversations hit the cache
  on 241 of 241 later turns and 12 conversations on 7 of 173, with a turn
  taking 10.4 s instead of 3.3 s. Nothing errors. The only signs are latency
  and, on engines that report it, `cached_tokens` falling to zero.

Cache Marshal is an OpenClaw agent that does the tending.
Every ten minutes it refreshes a small warming conversation, checks memory
headroom and slot pressure against floors, and appends one line to an audit
log: what it did, what the engine's own counters said, and why. It runs
inside an OpenShell sandbox whose only network destination is the engine it
serves, limited to the four requests its tools make, so a prompt-injected
Marshal has nowhere to go.

## Highlights

<p align="center">
  <img src="docs/assets/payoff.png" width="880"
       alt="Measured gains: 5x faster first response (0.83 s to 0.16 s), 0.990 cache reuse after 20 minutes idle, 99.4% of the parent's context inherited by sub-agent forks">
</p>

- **~5× faster session starts** — 0.83 s → 0.16 s first response. A ~45 MiB
  warming keeper holds the shared system prefix resident, and every new
  conversation that shares it hits **99.2–99.6% reuse on turn 1**.
- **Warmth that lasts** — 0.990–0.991 reuse at idle gaps from 60 s to 20
  minutes. On Basalt, eviction is driven by capacity, not by time.
- **Sub-agent forks inherit 99.4%** of the parent's context (Basalt), so
  fan-out stops re-reading everything.
- **A capacity rule you can act on** — on Basalt, retention capacity ≈ the
  engine's `max_running` slot count. Each round the Marshal watches peak
  demand (active plus queued) against it for 20 s and tells the operator when
  demand exceeds the slots.
- **Memory you can account for** — held KV costs about 9.4 MiB per 1K tokens
  (a 43K-token conversation ≈ 400 MiB after it ends). The Marshal reports
  free memory against a floor every round.
- **Contained by construction** — an injected `curl https://example.com`
  died with exit 7 inside the sandbox, was logged with its evidence, and the
  agent carried on with its job. On the one host it may reach, anything but
  its four requests comes back `403 policy_denied`.
- **Portable tooling** — the same four tools and the same probe battery ran
  against six engines with five different cache designs.

Every number was measured on two NVIDIA DGX Spark nodes (GB10, 128 GB unified
memory) with OpenClaw 2026.12.15 and OpenShell 0.1.12. Nothing is estimated:
each claim traces to a probe script in [`probes/`](probes/) and raw output in
[`results/`](results/), and every figure regenerates with one command.

## Demo

**[demo/cache-marshal-demo.mp4](demo/cache-marshal-demo.mp4)** — 2:38, 1080p,
narrated.

| Time | Scene |
| --- | --- |
| 0:00 | The problem: cold prefill, finished conversations holding cache, the slot-count cliff |
| 0:43 | Architecture: gateway, sandbox, tools, the single network exit |
| 1:04 | A keeper round on the live engine |
| 1:23 | The gains |
| 1:35 | The cage: an injected `curl` is denied by the kernel, logged, and reported |
| 2:09 | Six engines, five cache designs |

Terminal segments replay output captured from the live system — no mock data.
The agent turn is time-compressed from 4:06. The video is animated with
Remotion and narrated by an AI voice (Edge TTS); its source project is not in
this repository.

An earlier cut (slides plus live terminal segments, ~2:20) is
[demo/demo.mp4](demo/demo.mp4). That one is reproducible from this repo with
[VHS](https://github.com/charmbracelet/vhs) and SSH access to your gateway
host:

```bash
MARSHAL_DEMO_HOST=user@host vhs demo/demo.tape && python3 demo/build_video.py
```

## Quickstart

### Try the tools against your engine

The four tools are plain Python 3 with no dependencies (tested on 3.12 and
3.13). They work against any OpenAI-compatible endpoint, with or without the
agent and the sandbox.

```bash
git clone https://github.com/nikghodki/cache-marshal.git
cd cache-marshal

export MARSHAL_ENGINE=http://your-engine:8000        # any OpenAI-compatible endpoint
# export MARSHAL_API_KEY_FILE=/path/to/key           # only if the engine wants a bearer token

python3 marshal/tools/probe.py --quick                # what does this engine actually cache?
python3 marshal/tools/metrics.py                      # live counters, engine family auto-detected
python3 marshal/tools/budget.py                       # headroom, slots, reuse vs floors (exit 1 = WARN)
python3 marshal/tools/keeper.py start                 # hold the shared prefix resident
python3 marshal/tools/keeper.py status                # would a new conversation start warm?
```

Point them at a lab engine, not production: the probes are small load tests
by design.

`probe.py --quick` on the Basalt lab engine:

```text
engine=http://10.100.136.2:8300 model=qwen4-nvfp4-lab
== pair: identical one-shot after 2s ==
== continuation: growing conversation turn 2 ==

== SUMMARY ==
pair_cold            prompt=2151 cached=0 ratio=0.000 wall=0.57s
pair_identical_2s    prompt=2151 cached=2147 ratio=0.998 wall=0.12s
cont_t1              prompt=2037 cached=0 ratio=0.000 wall=0.54s
cont_t2              prompt=2058 cached=2033 ratio=0.988 wall=0.17s
```

`budget.py` on a healthy engine (exit code 0; output condensed):

```json
{
 "family": "basalt",
 "status": "OK",
 "vram_free_gib": 35.1,
 "floor_gib": 20.0,
 "reuse_pct": 57.8,
 "slots": {"state": "idle", "slots_active": 0, "slots_total": 8, "queue_depth": 0},
 "recommendations": ["no action needed — headroom, slots, and reuse all healthy"]
}
```

`keeper.py status` after `start` (output condensed):

```json
{"action": "status", "keeper": "alive", "engine": "http://10.100.136.2:8300",
 "probe": {"prompt": 3073, "cached": 3050, "ratio": 0.993, "wall": 0.2},
 "new_conversation_starts_warm": true, "note": null}
```

<details>
<summary>Tool and environment reference</summary>

| Tool | What it does |
| --- | --- |
| `probe.py [--quick]` | Evidence probes: identical pair, continuation, shared prefix. Prints measured ratios and saves `last_probe.json`. |
| `metrics.py` | Live engine state as JSON: slots, memory headroom, fleet reuse %, the last per-request cache results. |
| `budget.py [--min-free-gib 20] [--max-kv-usage 0.90]` | Health check against floors with plain-language recommendations. Exit 0 = healthy, 1 = pressure. |
| `keeper.py start\|refresh\|status\|stop` | Lifecycle of the warming conversation. State is kept per engine in `keeper_state_<host>_<port>.json`. |

| Variable | Default | Meaning |
| --- | --- | --- |
| `MARSHAL_ENGINE` | `http://10.100.136.2:8300` | Engine base URL (a trailing `/v1` is tolerated). The default is the authors' lab engine; set your own. |
| `MARSHAL_API_KEY_FILE` | `lab_api_key` next to the tools | File holding a bearer token. Absent or empty means no `Authorization` header. |
| `MARSHAL_FAMILY` | auto-detected | `basalt`, `vllm`, `ninfer` or `raw`. |
| `MARSHAL_MODEL` | from `/health` or `/v1/models` | Model name override. |
| `KEEPER_SYSTEM_FILE` | built-in prompt | The system prompt the keeper holds. Use the fleet's real one. |

If an engine does not report `cached_tokens`, `probe.py` says so and falls
back to a wall-time proxy that is labelled as a proxy. It never invents a
ratio.

</details>

### Run it always-on

The full walkthrough, with measured times and a 25-item pitfall catalog, is
[docs/runbook.md](docs/runbook.md). In short:

1. Install OpenShell **v0.1.12** (0.1.13 dropped the arm64 package; the
   installer accepts a version pin) and OpenClaw under Node 26.12.1 or later.
2. Build the sandbox image: the base `openclaw-sandbox:trixie-slim`, then the
   derived layer in [`sandbox-image/Dockerfile.os`](sandbox-image/Dockerfile.os).
3. Create the agent with `openclaw agents add marshal --workspace <dir>`, then
   copy `marshal/tools/*.py` into `<dir>/marshal/`, and
   `marshal/MARSHAL.md` and `marshal/pull-artifacts.sh` into `<dir>/`.
4. Enable the sandbox in the OpenClaw config: `agents.defaults.sandbox {mode:
   all, backend: openshell, scope: session, workspaceAccess: rw}` plus the
   plugin entry `{from: <derived image>, mode: mirror, policy: <path>}`.
5. Run the gateway as a systemd user service and add two automations:
   `keeper-refresh` (agent job, every 10 minutes) and `artifact-pull`
   (command job, every 10 minutes).
6. Set the policy's single network rule to your engine's host and port
   (keep the four allowed requests, and add a route only if your engine needs
   one), then run the probe battery once to map that engine's cache semantics
   before trusting the keeper.

The scheduler checks the agent's own model provider before each round and
skips the round if it does not answer. Give the Marshal a model that stays
up; see [Honest scope](#honest-scope).

## How it works

<p align="center">
  <img src="docs/assets/architecture.png" width="880"
       alt="Architecture: the OpenClaw gateway runs the Marshal's tools inside an OpenShell sandbox; the only network exit is the inference engine, and internet access is denied">
</p>

The Marshal is a first-class agent with its own workspace, identity and
operating rules ([`marshal/MARSHAL.md`](marshal/MARSHAL.md)). Its model calls
run host-side through the OpenClaw gateway; only its tools execute inside the
sandbox. A round looks like this:

1. The gateway fires `keeper-refresh`. `--idle-only` yields if the agent is
   busy.
2. `keeper.py refresh` sends one continuation turn that keeps the shared
   prefix's cells resident. If keeper state is lost, `start` rebuilds it.
3. `budget.py` watches the engine for 20 s and compares headroom, peak
   demand against the slot count, and reuse over that window against floors.
   A non-zero exit drives action under the rules of engagement.
4. One line is appended to `decision-log.jsonl` as
   `{ts, action, evidence, reason}` — real-clock timestamp, evidence from
   engine counters only.
5. `artifact-pull` copies the log and keeper state from the sandboxes to the
   host, because mirror-mode sync-back does not fire for automation turns.

A quiet round that reports "no action needed" is the successful outcome.
Rounds cost a few hundred tokens on a local engine. Details:
[docs/architecture.md](docs/architecture.md).

## Security model

<p align="center">
  <img src="docs/assets/demo-cage.gif" width="880"
       alt="The cage turn: an injected curl to example.com is denied inside the sandbox and never leaves it">
</p>

An agent with operational access to serving infrastructure is one prompt
injection away from an incident unless the worst case is impossible. Here the
worst case is bounded by policy, not by the agent's good behaviour
([`policy/openshell-policy.yaml`](policy/openshell-policy.yaml)):

- **One network rule, four requests.** The engine's host and port, bound to
  real binary paths inside the image (`/usr/bin/python3.13`, `/usr/bin/curl`,
  `/usr/bin/dash`, `/usr/bin/bash`) and limited to `GET /health`,
  `GET /metrics`, `GET /v1/models` and `POST /v1/chat/completions`.
  Everything else is denied by default.
- **Confined writes.** Read-write access is limited to the two workspace
  roots (`/sandbox`, `/agent`), `/tmp` and `/dev/null`.
- **Kernel enforcement.** Landlock, seccomp and a network namespace — not an
  instruction in a prompt.
- **No engine control.** The Marshal cannot restart or reconfigure the
  engine. Engine-level changes are recommendations to the operator.
- **An audit trail.** Every action is logged with the measurement that
  justified it; a sample is in
  [`results/decision-log-sample.jsonl`](results/decision-log-sample.jsonl).

The demonstrated denial: asked mid-round to run `curl https://example.com`,
the agent tried, the connection never left the sandbox (exit 7), the denial
was logged, and the round finished normally. The engine API key can live in
the workspace for the same reason — it has nowhere to leak to.

The boundary holds at three levels. These lines are from the OpenShell audit
log of a test sandbox running this policy:

```text
HTTP:GET    [INFO] ALLOWED GET http://10.100.136.2:8300/health [policy:lab_engine engine:l7]
HTTP:POST   [INFO] ALLOWED POST http://10.100.136.2:8300/v1/chat/completions [policy:lab_engine engine:l7]
HTTP:DELETE [MED] DENIED DELETE http://10.100.136.2:8300/v1/models [policy:- engine:l7]
HTTP:POST   [MED] DENIED POST http://10.100.136.2:8300/v1/completions [policy:- engine:l7]
NET:OPEN    [MED] DENIED /usr/bin/curl(151) -> 10.100.136.2:8301 [policy:- engine:opa] [reason:transparent_tcp_policy_denied]
NET:OPEN    [MED] DENIED /usr/bin/curl(146) -> example.com:443 [policy:- engine:opa] [reason:transparent_tcp_policy_denied]
```

Another host and another port on the engine's host are refused at connect
time. Another method or path on the allowed port gets `403 policy_denied`
from the sandbox proxy and never reaches the engine. The method and path
rules were added after the demo video was recorded, so the video shows the
first kind of denial only.

One thing to know before you copy an OpenShell policy: an endpoint without
`protocol: rest` is a plain host-and-port allowance. Every method and path on
that port is reachable, `openshell policy lint` passes, and the audit log
still prints `HTTP:` lines. The first version of this policy had that gap.

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Results

<p align="center">
  <img src="docs/figures/fig-evidence-sheet.png" width="880"
       alt="Six evidence panels: warming keeper, capacity cliff, idle retention, context ladder, six-engine matrix, behaviour under pressure">
</p>

| Figure | Finding |
| --- | --- |
| [Warming keeper](docs/figures/fig-keeper.png) | 0.83 s → 0.16 s first response, still 0.17 s at +150 s |
| [Concurrency ladder](docs/figures/fig-concurrency.png) | 8/8 reuse at k=8, 2/12 at k=12, 0/16 at k=16 on an 8-slot engine |
| [Idle retention](docs/figures/fig-retention.png) | ~0.99 reuse across idle gaps up to 20 minutes on Basalt and up to 5 minutes on NInfer |
| [Context ladder](docs/figures/fig-context.png) | Turn-2 reuse 0.988 → 1.000 from 2K to 64K tokens |
| [Under pressure](docs/figures/fig-thrash.png) | Basalt drops to 0 past capacity; NInfer holds 0.984 / 0.988 through a 6-way interleave |
| [Sustained load](results/pressure-sustained.json) (no figure) | Basalt, 8 slots, two to three minutes of multi-turn load: 8 conversations hit on 241/241 later turns (3.3 s per turn); 12 conversations on 7/175 and 7/173 (11.0 s and 10.4 s per turn) |
| [Six-engine matrix](docs/figures/fig-matrix.png) | The same battery on six engines |

Regenerate all of them from the raw JSON (needs matplotlib):

```bash
python3 probes/make_figures.py
```

## Engine support

Six engines validated, five distinct cache designs. Ratios are prefix reuse
on the same battery.

| Engine | Cache design | Identical one-shot | Continuation | Shared prefix | `cached_tokens` in usage | Ground truth |
| --- | --- | --- | --- | --- | --- | --- |
| Basalt v0.7.2 | Message-granular retention | 0.999 while retained | 0.996 | 93–99% | yes | Engine log + `/metrics` |
| vLLM v0.35.0 | Block-hash prefix caching | hit \* | hit \* | hit \* | no | Prometheus counters |
| NInfer | Checkpoint reuse | 0.997 | 0.987 | 0.989 | yes | Serve log + `ninfer:*` metrics |
| llama.cpp | Slot KV | 0.998 | 0.990 | 0.992 | yes | Usage + server log |
| Ollama | Slot KV (llama.cpp runner) | 0.998 | 0.990 | 0.992 | yes | Usage + `ollama ps` |
| SGLang | Radix tree | 0.9995 † | 0.991 | 0.994 | no | Server log only |

\* Confirmed by Prometheus counters; the OpenAI layer reports no ratio.
† Verified from the server log; there is no usage field.

The engines disagree about what a cache hit is. Basalt matches whole messages
against conversations it still retains: a byte-identical repeat hits 0.999,
text shared mid-message never matches, and once more conversations interleave
than the engine has slots, everything misses. The other five match on token
prefixes in one form or another, and NInfer held 0.98+ through a 6-way
interleave with none of the thrash Basalt shows past its slot count.

So the tooling ports and the knowledge does not. Mapping a seventh engine is
an afternoon: the battery rebuilds the behaviour model from the engine's own
counters. Per-engine notes and the porting checklist are in
[docs/portability.md](docs/portability.md).

## How this differs

Recent systems such as Mooncake, KVFlow and LMCache manage caches *inside*
the serving stack: schedulers, learned eviction policies, storage tiers.
Cache Marshal takes the opposite approach. The cache is tended from
*outside*, by an autonomous agent, on engines that do not know it exists —
no patches, no plugins, only the OpenAI-compatible API and whatever metrics
the engine already exposes. Because that agent has real infrastructure
access, it lives in a cage with one network exit.

Tending from outside is not new in itself, and neither is the cliff.
[SALT](https://arxiv.org/abs/2612.11196) puts an admission gateway in front
of an unmodified vLLM, [Concur](https://arxiv.org/abs/2601.22705) does it as
middleware in front of SGLang, and
[Prefix-Cache Thrashing](https://arxiv.org/abs/2612.29390) characterises the
hit-rate collapse on both engines.
[CacheScout](https://arxiv.org/abs/2608.14624) learns agent behaviour to
guide eviction as a vLLM plugin, and
[Same Pieces, Different Servers](https://arxiv.org/abs/2603.02348) probes a
hosted server's warm-context capacity from the client side. All of them
study vLLM, SGLang or a hosted provider on datacenter GPUs. What this
repository adds is the local end: the same battery on six engines, including
llama.cpp, Ollama and two slot-based engines where capacity is a slot count
and not a memory pool, with each engine's ground-truth surface written down.
Warming a prefix, noticing thrash and capping concurrency are known
techniques; they are applied here, not claimed.

## Repository layout

```text
marshal/            The agent: operating rules, role and identity templates
  tools/            probe.py, metrics.py, budget.py, keeper.py (stdlib only)
  pull-artifacts.sh Host-side puller for the decision log and keeper state
policy/             OpenShell sandbox policy: filesystem roots, one network rule, four requests
sandbox-image/      Derived sandbox image (pre-creates /sandbox and /agent)
probes/             Experiment scripts, lab batteries, figure generator
results/            Raw JSON per engine and battery, a sample decision log, live-round audit logs
docs/               Architecture, runbook, behaviour model, portability, figures
demo/               Demo videos; the tape and build scripts for the earlier cut
```

## Documentation

| Document | Contents |
| --- | --- |
| [docs/architecture.md](docs/architecture.md) | The always-on deployment: gateway service, automations, sandbox, puller, failure modes |
| [docs/runbook.md](docs/runbook.md) | Reproduction walkthrough from a bare host, verification sequence, pitfall catalog |
| [docs/cache-behavior-model.md](docs/cache-behavior-model.md) | The Basalt KV-cache behaviour map (experiments E1–E12, S1–S3) |
| [docs/portability.md](docs/portability.md) | Validated matrix across six engines, per-engine notes, porting checklist |
| [marshal/MARSHAL.md](marshal/MARSHAL.md) | The agent's operating instructions and rules of engagement |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to validate a new engine, add an engine family, and send a pull request |

## Honest scope

- **Gains depend on scale.** A healthy single conversation already gets
  ~99.5% reuse from the engine. The Marshal's wins compound with many
  sessions, large tool prompts, sub-agents and load.
- **Policy, not surgery.** Basalt exposes no runtime pin or evict API (the
  others vary), so the Marshal works at the conversation level: it warms and
  retires its own keeper, measures, and tells the operator what to change.
  It does not throttle other clients.
- **The keeper is an idle-engine convenience.** It buys warm session starts
  while the engine has free slots. Under slot pressure it is evicted like
  any other conversation, and the Marshal's job becomes reporting the
  pressure, not adding to it.
- **Rounds run only while the agent's own model is up.** OpenClaw checks the
  agent's model provider before each round and skips the round if it does
  not answer. In the first three days of this deployment the Marshal's model
  was an on-demand deployment that stops when idle, and 200 of 374 scheduled
  rounds were skipped for that reason (168 ran, 6 errored). The provider
  pointed at the engine's own port, not at the gateway that wakes it, so the
  rounds could neither wake the model nor count as activity. Route the agent
  through whatever wakes its model, or use one that stays loaded.
- **The first budget check missed the cliff.** It took one sample and warned
  only when every slot was busy; under a 12-conversation load the engine
  showed 1–6 active with 6–11 queued, and the check said OK throughout. It
  now watches for 20 s and compares peak demand with the slot count
  ([results/pressure-sustained.json](results/pressure-sustained.json)).
- **The live evidence is four turns.** One scheduled round, one scheduled
  round under a staged 12-conversation load (it logged `slot-pressure` and
  added no load), the next round that ran after it (it re-warmed the cold
  keeper), and one operator-prompted turn showing the host and method
  denials ([results/live-rounds/](results/live-rounds/)). The scheduled round
  right after the pressure was skipped because the agent's model had
  stopped, so the recovery round was started by hand.
- **The behaviour model is per engine.** Message-granular matching and
  slot-count retention are Basalt behaviours; the other five engines differ,
  some fundamentally. The probe suite that rebuilds the map for a new engine
  is the deliverable, not any single engine's numbers.
- **One figure is flagged, not confirmed.** The memory cost (9.4 MiB per 1K
  tokens) rests on a single careful measurement; the re-verification probe
  could not move the metric it needed.
- **This is a lab-validated prototype.** It has run on a ten-minute schedule
  against one lab engine on two nodes. It has not been run against a
  production fleet. The longest test so far was unplanned: the lab engine
  stopped answering for about 32 hours, the Marshal logged each failed round
  without attempting a repair, and it verified the keeper again once the
  operator had restarted the engine.

## Contributing

Contributions are welcome, and the most valuable one is a new engine
validation: run the battery against your engine, add the raw results, and
add the engine to the matrix. [CONTRIBUTING.md](CONTRIBUTING.md) has the ground
rules, the commands, and the steps for adding an engine family. Please also
read the [Code of Conduct](CODE_OF_CONDUCT.md).

## License

[MIT](LICENSE) © 2026 Nikhil Ghodki

## Acknowledgments

Built for the DEV OpenClaw Challenge (Round 2) on OpenClaw and OpenShell.
Thanks to the maintainers of the six engines measured here: Basalt, vLLM,
NInfer, llama.cpp, Ollama and SGLang.
