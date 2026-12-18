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
- Replace <REPO-URL> once the repo is public
- Cover image optional
-->

*This is a submission for the [OpenClaw Challenge: Round 2](https://dev.to/challenges/openclaw-2026-12-16).*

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

The video shows a full governance round, the warming gains with before/after
numbers, and the injected `curl https://example.com` dying with exit 7 inside
the sandbox while the agent reports the denial, logs it with evidence, and
finishes its task.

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

Repo: <REPO-URL>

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