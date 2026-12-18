# Cache Marshal

An OpenClaw agent that tends the KV prefix cache of a local Basalt inference
engine — always-on, inside an OpenShell sandbox, measuring everything through
the engine's own counters, and physically unable to reach anything else.

**What you get, measured on real hardware:**

- New agent sessions start **~5× faster** (0.83 s → 0.16 s first response):
  a ~45 MiB warming keeper holds the shared system prefix resident, and every
  new conversation sharing it hits **99.2–99.6% on turn 1**, zero-touch for
  150 s+ idle.
- Dead conversations stop squatting on cache — **9.4 MiB per 1K tokens** held
  (a 43K-token conversation ≈ 400 MiB after it ends) — reclaimed and reported.
- Sub-agent forks inherit **99.4%** of the parent's context.
- The operator can't be prompt-injected into touching prod: the agent's only
  network exit is one engine, kernel-enforced. Demonstrated: an injected
  `curl https://example.com` died with exit 7 inside the sandbox, got logged
  with its evidence, and the agent carried on with its job.
- A fleet finding you can act on: **retention capacity ≈ the engine's
  `max_running` slot count** — interleave more conversations than slots and
  the cache LRU-thrashes (everything misses, even 1.5 s continuations). An
  engine running 2 slots caches only the last ~2 conversations.

Everything here was measured on two NVIDIA DGX Spark nodes (GB10, 128 GB
unified memory): Basalt engine v0.7.2, OpenClaw 2026.12.15, OpenShell 0.1.12.
No number is estimated — every claim links to a probe script and raw results.

## Layout

| Path | What |
| --- | --- |
| `docs/cache-behavior-model.md` | The KV-cache behavior map (E1–E12, S1–S3 experiments) — the knowledge the Marshal acts on |
| `docs/architecture.md` | Always-on deployment: gateway service, automations, sandbox, puller |
| `docs/runbook.md` | Full reproduction walkthrough + the pitfall catalog |
| `docs/openshell-feedback-draft.md` | OpenShell feedback answers (contest survey) |
| `probes/` | Experiment scripts — `p1_*` (prod engine), `lab/` (battery E9–E12, S1–S3) |
| `marshal/` | The agent: role docs, tools (metrics/keeper/probe/budget), artifact puller |
| `policy/openshell-policy.yaml` | Sandbox policy: filesystem roots + single-engine network rule |
| `sandbox-image/Dockerfile.os` | Derived sandbox image (pre-creates `/sandbox` + `/agent`) |
| `results/` | Raw JSON results + a sample decision log |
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
6. Point the tools at any Basalt-class engine (`MARSHAL_ENGINE`), or adapt
   the four stdlib-only tools to your engine's metrics endpoint.

## Honest scope

- Gains are scale-dependent. A healthy single conversation already gets ~99.5%
  from the engine; the Marshal's wins compound with many sessions, large tool
  prompts, sub-agents, and load.
- The engine exposes no runtime pin/evict API. The Marshal works at the
  conversation level — warm, retire, sequence, explain. Policy, not surgery.
- Verified on Basalt v0.7.2 / GB10. Message-granular matching and
  slot-count retention are Basalt behaviors; other engines may differ. The
  probe suite in `probes/` is the tool to find out which.

## License

MIT — see [LICENSE](LICENSE).