# SUBMISSION DRAFT — paste into DEV with the challenge template

<!--
CHECKLIST BEFORE PUBLISHING:
- Use the official template: https://dev.to/new?prefill=... (link on the challenge page)
- Add the required tag: #openclawchallenge
- Attach the demo video (see demo/video-script.md) — required for all entries
- North Pole Security: the video MUST show OpenShell blocking an
  out-of-scope action while completing a real task (Scene 4 does exactly this)
- Submit the OpenShell feedback survey (required to WIN the DGX Spark for
  North Pole entries): https://dev.to/survey/openshell-feedback-survey-9c7dbf60
  (answers drafted in docs/openshell-feedback-draft.md)
- Agent session transcript (optional, encouraged): upload the cage-proof turn
  at https://dev.to/agent_sessions/new, curate, Make Public, embed below
- Repo URL filled in (repo is private until publish day — flip to public
  when the post goes live)
- Cover image optional
-->

*This is a submission for the [OpenClaw Challenge: Round 2](https://dev.to/challenges/openclaw-2026-12-16).*

## Executive Summary

*Two days of experiments (Dec 17–18, 2026) on my own DGX Spark fleet. Every
number below comes from raw probe JSONs committed in `results/`; the plots are
rendered from those files by `probes/make_figures.py`. On DEV the images are
uploaded with the post.*

### The problem: the inference cache is managed by accident

I run a 35B MoE model on two DGX Sparks behind the Basalt engine, with a fleet
of OpenClaw agents as clients. Two days of probing the engine's KV prefix cache
turned up five problems, and they compound. None are hypothetical — every
number here is measured on my hardware by the engine's own counters.

**1. Re-reading is the default, and it is expensive.** Unless the exact prefix
tokens are already resident, every turn re-processes the whole conversation
history. Cold prefill on my stack scales linearly — 0.46 s at 2K tokens, 10.2 s
at 64K (~6.8K tok/s). An agent carrying a 4K-token system prompt through 20
turns recomputes tens of thousands of tokens, and every *new* session pays the
full cold start, because a fresh first message matches nothing that is resident.

**2. The cache holds the wrong things.** On Basalt, matching is
conversation-scoped, not content-addressed: byte-identical one-shot requests
never hit (measured: 0 cached tokens, twice, E9/E10). The shared system prefix
ten agents use only helps conversations already inside the retention window.
The cache remembers *who ran last*, not *what will run next*.

**3. Finished conversations squat on memory.** Held KV costs **9.39 MiB per 1K
tokens** (E12, measured against MemAvailable: a 43K-token conversation parks
~407 MiB after it ends). Nothing evicts finished conversations on a schedule
that serves the next conversation; what lingers is whatever was used least
recently, which is rarely what you want kept.

**4. There is a capacity cliff, and nobody is watching it.** Retention capacity
equals the engine's `max_running` slot count. My scale ladder found the cliff
exactly on the 8-slot lab engine: 8 concurrent conversations → **8/8**
continuations hit at 0.989; 12 → **2/12**; 16 → **0/16** — and the warm-turn
batch wall inflates from 1.0 s to 8.6 s, so thrash shows up as latency before
anyone reads a metric. My prod engine runs two slots: it caches the last ~2
conversations and thrashes continuations 1.5 seconds old (S3). No engine tells
you when reuse quietly goes to zero.

**5. You cannot safely automate the fix — until now.** The obvious remedy is
"run an agent that manages the cache," which means giving an LLM-driven process
real infrastructure access. One prompt injection in any tool output, away from
exfiltration. This is the actual reason cache-tending has stayed a human
chore.

### The solution: an agent that tends the cache, inside a kernel cage

The Cache Marshal is a first-class OpenClaw agent — own workspace, own
identity, own operating rules — running on ten-minute automation cycles
through the gateway. It does three things, and nothing else: it **keeps the
shared prefix resident** (a ~45 MiB "warming keeper" conversation), it
**retires finished conversations'** cache when headroom is tight, and it
**writes down what it did with evidence** — every action lands in a decision
log as `{ts, action, evidence, reason}`, real-clock timestamps, no rounded
numbers, no claims without a measurement attached.

```
OpenClaw gateway (dgx-1)          automations: keeper-refresh, artifact-pull — 10-min cycles
        │
        ▼  isolated agent turns
┌─────────────────────────────────────────────────────────────┐
│ OpenShell sandbox        Landlock + seccomp + netns         │
│  metrics · keeper · budget · probe   default-deny egress    │
│  one rule: engine host:port, bound to 4 real binaries       │
└─────────────────────────────┬───────────────────────────────┘
                              ▼  the only allowed exit
                   dgx-2 lab engines :8300 …
```

Four boring, stdlib-only tools do the work: `metrics.py` reads the engine's
live counters, `budget.py` checks headroom/slots/reuse against floors (exit
code drives action, not vibes), `keeper.py` owns the warming conversation's
lifecycle, and `probe.py` runs before/after evidence probes so every claim
ships with a measurement.

The safety story is the OpenShell part. The sandbox policy is filesystem
read-write on two directories and exactly one network rule — the engine's
host:port, bound to four real binary paths. Deny-by-default at the kernel:
Landlock for the filesystem, seccomp for syscalls, a network namespace whose
only egress is that rule. The demo shows an injected `curl https://example.com`
dying with exit 7 inside the cage while the agent logs the denial with
evidence and finishes its task. An agent you would be afraid to give
infrastructure access to becomes one you should.

**And it is not a Basalt toy.** The same agent, tools, and probe battery ran
against six engines on identical hardware — Basalt, vLLM, NInfer, llama.cpp,
Ollama, SGLang — and the engines disagree about what a cache hit even *is*:

![Six-engine validated behavior matrix](docs/figures/fig-matrix.png)

### How this differs from what already exists

A 2026 literature survey (committed as `docs/related-work.md`) found no system
that claims what this one does. Mooncake, KVFlow, LMCache, and this year's
wave of agentic-serving papers all attack the same waste — and every one of
them solves it *inside* the serving system: a scheduler, a learned eviction
policy, a storage tier. The Cache Marshal takes the opposite tack: the cache
is tended from *outside*, by an autonomous agent, on engines that don't know
it exists. And because that agent has real infrastructure access, it lives
in a cage with exactly one network exit. The engines never need to know an
agent is there — that's the difference between a feature and a coworker.

### What the experiments showed

**The keeper works, and it works while you sleep.** A warming conversation
holding the shared prefix turns new-session first responses from 0.83 s to
0.16 s — 5× — and still 0.17 s after 150 idle seconds:

![Warming keeper latency gains](docs/figures/fig-keeper.png)

**Reuse survives context growth.** The 2K→64K ladder: hit ratios *improve*
with context size (0.988 → 1.000) while cold prefill scales linearly — which
is exactly why the cache matters more at 64K than at 2K:

![Context ladder results](docs/figures/fig-context.png)

**The capacity claim was stress-tested, and the cliff is real.** This is the
newest data — the scale suite ran to find the exact boundary of "retention
capacity ≈ slots," and found it between 8 and 12 on an 8-slot engine:

![Concurrency scale test](docs/figures/fig-concurrency.png)

**Eviction is capacity-driven, not time-driven.** Reuse holds across idle gaps —
E4: 0.995 at 10/60/300 s; the scale ladder held 0.991 flat from 60 s to 600 s
and still **0.990 at 1200 s** — twenty minutes idle, nothing evicted; NInfer:
0.99 flat to 300 s. The one time-related
failure is a *model-residency* event, not a cache event — with idle-unload
configured, a 45 s gap triggers a ~13 s model reload at 0% reuse (S2). Those
are different knobs and the Marshal treats them differently:

![Retention behavior](docs/figures/fig-retention.png)

**Two engines behave oppositely under pressure.** The same interleaving test
that collapses Basalt past its slot count leaves NInfer's checkpoint reuse
untouched (0.984/0.988). When I say "the Marshal's behavior model is
per-engine," this is what I mean:

![Thrash contrast between engines](docs/figures/fig-thrash.png)

The measured gains, end to end: ~5× faster session starts, ~400 MiB reclaimed
per ended 43K-token conversation, 99.4% fork inheritance for sub-agents
(fan-out stops re-reading), and one production config decision already queued
(slot count) that I could not have made before the Marshal existed.

**What's in the box:** a working always-on agent; a demonstrable security
boundary (live denial on record); an evidence package — 15 raw result files,
the probes that produced them, a reproduction runbook, and every figure
regenerated by one script (`probes/make_figures.py`); the queued production
fix; and the procedure to map a seventh engine's cache behavior in an
afternoon. A two-page executive cut of all of this lives at
`docs/executive-summary.pdf`.

### Honest limits

Scale testing closed some gaps and exposed others; both belong here.

- **Confirmed under scale:** the slot-count capacity cliff (k ladder above),
  reuse stability across context sizes to 64K, and idle retention.
- **Single measurement:** the 9.39 MiB/1K figure rests on E12's one
  MemAvailable comparison. My re-verification probe (`/metrics` vram delta at
  four context sizes) returned 0.0 MiB at every size — the metric surface did
  not move, so the linearity claim is *unverified by the new run*, not
  contradicted. I'm leaving it flagged rather than quietly re-plotting the old
  number as if it were confirmed.
- **Not yet done:** keeper A/B under concurrent load and multi-hour soaks.
  The retention ladder completed after this section was first drafted:
  0.990–0.991 across 60–1200 s idle gaps, now plotted above.
- **Lab, not prod:** every number here is from lab engines. The prod engine is
  the same model class with a different slot configuration — which is, not
  coincidentally, the exact defect the scale tests characterize.
- **When you should *not* use this:** if you run vLLM or SGLang, their native
  content-hash caching already does most of this — turn it on and move on. If
  hosted-API prompt caching fits your workloads, use that; it's zero-ops. At
  cluster scale, purpose-built platforms (Mooncake, llm-d) are the right tool.
  The Marshal's niche is precisely what falls through those cracks:
  conversation-scoped engines, two-node homelabs, and anyone who needs the
  manager itself contained.

## What it does

I run a small AI infrastructure at home: two DGX Sparks serving a 35B MoE
model through the Basalt engine, plus a fleet of OpenClaw agents. Somewhere
in there I kept noticing the same boring, expensive fact — the engine re-reads
most of what it should already know, and the cache that exists to prevent
that is being held by exactly the wrong things.

The Cache Marshal is the agent I built to fix it. It tends the engine's KV
prefix cache: keeps what's worth keeping resident, retires what isn't, and
reports what it did — every ten minutes, forever, with receipts. And because
an agent with infrastructure access is one prompt injection away from
disaster, it lives inside an OpenShell sandbox whose only network exit is
that one engine. When something tries to make it reach outside, the kernel
says no, and the agent keeps working.

Everything below is measured on my hardware, by the engine's own counters:

- New agent sessions start about 5× faster — 0.83 s to 0.16 s for the first
  response. A ~45 MiB "warming keeper" holds the shared system prefix
  resident, and conversations that start with it hit 99.2–99.6% on turn one,
  untouched for 150+ seconds.
- Finished conversations stop squatting on cache. Held KV costs 9.4 MiB per
  1K tokens — a 43K-token conversation sits on ~400 MiB after it ends. The
  Marshal reclaims it and says so.
- Sub-agent forks inherit 99.4% of the parent's context, so fan-out stops
  re-reading everything.
- And the mapping itself found a fleet-level defect in my own stack: cache
  retention capacity equals the engine's `max_running` slot count. My prod
  engine runs two slots — it caches the last ~2 conversations and thrashes
  for everything else, even continuations 1.5 seconds old. That's a config
  decision I can make this week that I couldn't make before.

## How it works

OpenClaw isn't plumbing here — the agent *is* the product. The Marshal is a
first-class OpenClaw agent (`openclaw agents add marshal`) with its own
workspace, identity, and operating rules. Two OpenClaw automations run it
through the gateway on ten-minute cycles: a keeper-refresh round (refresh the
warming keeper → check the budget → append one evidence-backed line to the
decision log) and a host-side artifact puller, because OpenClaw's mirror sync
doesn't fire for automated turns — a gap I found the annoying way and worked
around with a forty-line script that's in the repo.

The agent runs with `agents.defaults.sandbox.backend: openshell`, so every
tool call executes inside an OpenShell sandbox. Four tools, stdlib-only,
boring on purpose: `metrics.py` reads the engine's live counters,
`budget.py` checks headroom/slots/reuse against floors (exit code drives
action), `keeper.py` owns the warming conversation's lifecycle, and
`probe.py` runs before/after evidence probes so every optimization claim
ships with a measurement. The decision log is `{ts, action, evidence, reason}`
with real-clock timestamps — an early build had the model rounding its own
timestamps, so the rules now forbid it. Audit trails deserve real clocks.

The OpenShell policy is two sections: filesystem read-write on `/sandbox` and
`/agent`, and one network rule — the engine's host:port, bound to four real
binary paths. Deny-by-default. That's the entire attack surface I'm willing
to grant, and the demo shows what happens when the agent is asked to exceed
it.

**Validated on six engines, not one.** The same agent and the same probe
battery ran against Basalt, vLLM, NInfer, llama.cpp, Ollama, and SGLang on
identical DGX Spark hardware. The engines disagree about what a "cache hit"
even is: Basalt matches whole messages within retained conversations
(stateless one-shot repeats hit 0%), while vLLM, NInfer, llama.cpp, Ollama,
and SGLang hash content globally — identical one-shots hit 99%+. Even the
observability differs per engine: `cached_tokens` in the usage object (4 of
6), Prometheus counters (vLLM, NInfer), or server-log lines only (SGLang).
The design assumption that fell out of this: never trust one engine's
reporting — probe against each engine's own ground truth, and say explicitly
when a number isn't available instead of fabricating a ratio. The full
matrix and the porting checklist are in the repo (`docs/portability.md`).

## Demo

<VIDEO — record per demo/video-script.md; Scene 4 is the cage denial, live>

The video follows the same arc as this summary: what it is → why (the five
measured problems) → the per-engine map → the gains → the cage → what's
delivered. The six-experiment evidence sheet
(`docs/figures/fig-evidence-sheet.png`) doubles as the on-screen visual, and
Scene 4 shows the injected `curl https://example.com` dying with exit 7
inside the sandbox while the agent reports the denial, logs it with evidence,
and finishes its task.

## Track

Workshop Wonders. This is automation that changes how work gets done — my
inference stack now tends itself, with a paper trail — and the problem it
solves sits at the intersection of inference-engine internals and
kernel-enforced security, which is about as complex as "make my agents
cheaper" gets. The productivity gains are measured, not vibes: 5× session
starts, reclaimed memory, near-free sub-agents, and one production config
fix already queued because of it.

## North Pole Security: NVIDIA OpenShell Award

Entering. The demo video shows OpenShell doing its job under real conditions:
the Marshal completes actual governance rounds (real task) while an injected
out-of-scope egress attempt is blocked at the kernel layer (exit 7,
connection never left the sandbox) — and the agent's response is to log the
denial with evidence and continue.

### OpenShell feedback

**What worked particularly well:** the enforcement is real and honest —
denials happen at the kernel, instantly, with zero cooperation required from
the (potentially injected) agent. Default-deny networking with binary-path
binding is exactly the right primitive: one rule, four binaries, one
destination. `openshell policy lint` before applying caught nothing and
every time. Network rules update live on running sandboxes. The local
gateway installer with checksums, mTLS, and a systemd user unit just worked
on aarch64 — first try. The network-rules docs had copy-pasteable examples
that matched reality.

**Friction / improvements:** (1) The 0.1.13 release dropped arm64 .deb
packages; the installer error helpfully points to `OPENSHELL_VERSION`
pinning, but finding the last release that ships your platform took manual
release archaeology — an error hint like "last version with arm64 packages:
X" would close that gap. (2) Working with the OpenClaw sandbox plugin: the
default `from: "openclaw"` value is not a pullable image (Docker 404), and
ordinary images don't pre-create the `/sandbox` + `/agent` workspace roots,
so the first sandboxed turns died on `mkdir` EACCES. A reference
OpenShell-compatible image (or a docs section "what your image must provide")
would have saved an hour. (3) After `openshell policy set` on a live sandbox,
status read "Effective" while the running workload still held its old
Landlock domain until restart — the docs are consistent about network-live /
filesystem-recreate, but the status display invites a wrong assumption.

## Setup

Repo: https://github.com/nikghodki/cache-marshal

`docs/runbook.md` reproduces everything from zero: OpenShell install (with
the version pin that matters), image build, agent + workspace setup, policy,
gateway service, automations, a safe lab-engine recipe, a verification
sequence, and a 22-item pitfall catalog from the actual build. The four
agent tools are stdlib-only Python (~80 lines each) and point at any
Basalt-class engine via `MARSHAL_ENGINE`; adapting them to another engine's
metrics endpoint is an afternoon.

No credentials are needed to evaluate: the lab API key is generated per
deployment and stays local (the sandbox policy makes a leaked key useless
anyway — its only outlet is the one engine). Please don't point the Marshal
at production routes; the runbook's lab-engine section exists for exactly
that reason.

## Agent Session

<TRANSCRIPT — upload the cage-proof turn at https://dev.to/agent_sessions/new,
curate, Make Public, embed here>

## Disclosures

- **Model provider:** none external. The Marshal's brain and its target are
  both self-hosted Basalt engines on my own DGX Sparks (open-weight
  Qwen4-35B-A3B). No paid services, no cloud APIs, no keys to anyone else's
  infrastructure.
- **Third-party code:** OpenClaw and NVIDIA OpenShell (the platforms being
  judged), the Basalt engine, and standard Python/Docker. Everything in this
  repo — probes, tools, policy, docs — is my own work for this challenge.
- **Prior work:** none reused; the KV-cache behavior model is original
  experimental work (experiments E1–E12 and S1–S3), with raw result JSONs
  included in `results/`.
- **Private data:** none published. Homelab hostnames/IPs that appear are
  internal (QSFP/LAN) and not routable; the engine API key is lab-only and
  excluded from the repo.