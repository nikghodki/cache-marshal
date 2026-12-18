# Cache Marshal

An OpenClaw agent that tends the KV prefix cache of local inference engines —
validated on **six** (Basalt, vLLM, NInfer, llama.cpp, Ollama, SGLang) —
always-on, inside an OpenShell sandbox, measuring everything through each
engine's own ground truth, and physically unable to reach anything else.

> **Start here:** [Executive summary (PDF)](docs/executive-summary.pdf) ·
> [Submission draft](SUBMISSION.md) · [Runbook](docs/runbook.md) ·
> [Related-work survey](docs/related-work.md)

**What you get, measured on real hardware:**

- New agent sessions start **~5× faster** (0.83 s → 0.16 s first response):
  a ~45 MiB warming keeper holds the shared system prefix resident, and every
  new conversation sharing it hits **99.2–99.6% on turn 1**, zero-touch
  through twenty minutes idle (scale ladder: 0.990–0.991 at 60–1200 s gaps).
- Dead conversations stop squatting on cache — **9.4 MiB per 1K tokens** held
  (a 43K-token conversation ≈ 400 MiB after it ends) — reclaimed and reported.
- Sub-agent forks inherit **99.4%** of the parent's context (Basalt).
- The operator can't be prompt-injected into touching prod: the agent's only
  network exit is one engine, kernel-enforced. Demonstrated: an injected
  `curl https://example.com` died with exit 7 inside the sandbox, got logged
  with its evidence, and the agent carried on with its job.
- A fleet finding you can act on: on Basalt, **retention capacity ≈ the
  engine's `max_running` slot count** — interleave more conversations than
  slots and the cache LRU-thrashes (everything misses, even 1.5 s
  continuations). The scale ladder pinned the boundary exactly: k=8 → **8/8**
  reuse on the 8-slot lab engine, k=12 → **2/12**, k=16 → **0/16**. An engine
  running 2 slots caches only the last ~2 conversations.
- **The engines disagree about what a "cache hit" is.** Basalt matches whole
  messages within retained conversations (stateless one-shot repeats hit 0%);
  vLLM, NInfer, llama.cpp, Ollama, and SGLang hash content globally (identical
  one-shots hit 99%+). Same agent, same battery, six different truth surfaces.

Everything here was measured on two NVIDIA DGX Spark nodes (GB10, 128 GB
unified memory): OpenClaw 2026.12.15, OpenShell 0.1.12, and six serving
engines. The same agent and the same probe battery ran against all of them;
each engine's semantics are mapped with engine-side evidence in
[docs/portability.md](docs/portability.md). No number is estimated — every
claim links to a probe script and raw results.

## Layout

| Path | What |
| --- | --- |
| `docs/cache-behavior-model.md` | The Basalt KV-cache behavior map (E1–E12, S1–S3 experiments) |
| `docs/portability.md` | **Validated behavior matrix across six engines** + porting checklist |
| `docs/related-work.md` | Literature & landscape survey — what's prior art, what's new |
| `docs/executive-summary.pdf` | Standalone executive summary: problem → solution → evidence |
| `docs/figures/` | Every plot, regenerated from `results/` by `probes/make_figures.py` |
| `docs/architecture.md` | Always-on deployment: gateway service, automations, sandbox, puller |
| `docs/runbook.md` | Full reproduction walkthrough + the pitfall catalog |
| `docs/openshell-feedback-draft.md` | OpenShell feedback answers (contest survey) |
| `probes/` | Experiment scripts — `p1_*` (prod engine), `lab/` (batteries, setup, multi-engine tooling) |
| `marshal/` | The agent: role docs, tools (metrics/keeper/probe/budget — engine-family aware), artifact puller |
| `policy/openshell-policy.yaml` | Sandbox policy: filesystem roots + single-engine network rule |
| `sandbox-image/Dockerfile.os` | Derived sandbox image (pre-creates `/sandbox` + `/agent`) |
| `results/` | Raw JSON results per engine/battery + a sample decision log |
| `demo/video-script.md` | Demo video script + capture runbook |
| `SUBMISSION.md` | DEV post draft for the OpenClaw Challenge: Round 2 |

## Quickstart

Full walkthrough in `docs/runbook.md`. The short version:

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

## License

MIT — see [LICENSE](LICENSE).