# Architecture — the always-on Cache Marshal

## Big picture

```
              dgx-1 (OpenClaw host)                          dgx-2 (engine host)
┌───────────────────────────────────────────────┐    ┌──────────────────────────────┐
│ systemd user service: openclaw-gateway        │    │ basalt-lab container         │
│  ├─ marshal agent                             │    │  qwen4-nvfp4-lab             │
│  │   └─ OpenShell sandbox (mirror mode)       │    │  10.100.136.2:8300 (QSFP)    │
│  │      policy: fs rw /sandbox,/agent         │───▶│  8 slots, ctx 131072         │
│  │              net: ONLY 10.100.136.2:8300  │    │  /metrics + SSE state stream  │
│  ├─ automation: keeper-refresh   (every 10m)  │    │  engine.log pp=/c= = truth   │
│  └─ automation: artifact-pull    (every 10m)  │    └──────────────────────────────┘
│                                               │
│ host workspace (~/.openclaw/workspace-marshal)│
│  ├─ marshal/{decision-log.jsonl,              │
│  │           keeper_state_*.json, *.py, key}  │
│  └─ MARSHAL.md, AGENTS.md (role), IDENTITY.md │
└───────────────────────────────────────────────┘
```

The agent's *brain* (model calls) runs host-side through the gateway against a
local engine; only its *tools* execute inside the sandbox. The dgx-2 lab
engine is the Marshal's target, not its brain.

## Components

**Gateway** — `openclaw-gateway.service`: systemd *user* service (linger on,
`Restart=on-failure`), ExecStart = absolute path to the `openclaw` binary
under the user's Node install. Logs: `journalctl --user -u openclaw-gateway`.

**Marshal agent** — `openclaw agents add marshal --non-interactive --workspace
<dir> --model <provider/model>`. OpenClaw scaffolds AGENTS/IDENTITY/SOUL/
BOOTSTRAP/USER.md; the role section (`marshal/AGENTS-role.md`) is appended to
AGENTS.md, IDENTITY.md is filled in, then
`openclaw agents set-identity --agent marshal --from-identity`. Operating
rules live in MARSHAL.md (behavior model summary, rules of engagement,
decision-log format, real-clock timestamp rule).

**Sandbox** — `agents.defaults.sandbox: {mode: all, backend: openshell,
scope: session, workspaceAccess: rw}`; plugin config `{from:
openclaw-sandbox:trixie-slim-os, mode: mirror, policy: <path>}`. Policy
(`policy/openshell-policy.yaml`): filesystem read-write limited to
the workspace roots `/sandbox` + `/agent`, plus `/tmp` and `/dev/null`;
network = one rule (the engine's host:port) bound to
real binary paths (`/usr/bin/python3.13`, `/usr/bin/curl`, `/usr/bin/dash`,
`/usr/bin/bash`) and limited to four requests (`GET /health`, `GET /metrics`,
`GET /v1/models`, `POST /v1/chat/completions`). Deny-by-default: other hosts
and ports are refused at connect time — demonstrated: `curl
https://example.com` → exit 7, connection never left the sandbox — and other
methods or paths on the engine get `403 policy_denied` from the sandbox
proxy.

**Automations** (OpenClaw cron, managed via the gateway):

| Job | Type | Schedule | What |
| --- | --- | --- | --- |
| `keeper-refresh` | agent (`--agent marshal`) | `--every 10m`, `--idle-only`, `--best-effort-deliver` | keeper refresh → budget check → one decision-log line → one-line status |
| `artifact-pull` | command (`--command`) | `--every 10m` | runs `pull-artifacts.sh` (workspace root) on the gateway host |

Syntax notes: the job *name* is a positional argument with `--every`
(`openclaw automations add keeper-refresh --every 10m ...`); `automations run`
takes the job **ID**, not the name.

**Artifact persistence** — OpenClaw's mirror-mode sync-back does **not fire
for automation ("isolated") turns** (observed: zero sync log lines, host
files stale; host→sandbox seeding works fine). `pull-artifacts.sh` is the
compensating mechanism: it `openshell sandbox exec`s `decision-log.jsonl` and
`keeper_state_<host>_<port>.json` out of every `oc-*` sandbox and union-merges
the logs into the host workspace. The host log only ever grows, so re-running
the puller is safe.

## Round lifecycle (every 10 minutes)

1. Gateway fires `keeper-refresh`; `--idle-only` yields if the agent is busy.
2. Session-scoped sandbox created or reused (local image — creation ~1–2 s,
   no registry round-trip).
3. Agent executes the round per MARSHAL.md:
   - `keeper.py refresh` — a continuation turn keeps the shared prefix's
     cells resident; if keeper state is lost, `start` re-establishes it.
   - `budget.py` — headroom vs floor, slot pressure, reuse economics; exit
     code 1 on WARN drives action per the rules of engagement.
   - One decision-log line: `{ts, action, evidence, reason}` — `ts` from the
     real clock, evidence from engine counters only.
   - One-line status report.
4. `artifact-pull` (its own automation) copies the artifacts to the host.

A quiet round reporting "no action needed" is the *successful* outcome —
rounds are cheap by design (a few hundred tokens on a local engine).

## Sizing & retention facts the design leans on

- Keeper warmth measured at **99.2–99.6%** for ≥150 s untouched; conversations
  retain ≥300 s idle; the 10-minute cycle is deliberate headroom, not a floor.
- Shared prefixes must be **≥~1K tokens** to form cacheable blocks (a 75-token
  system probed cold; 3.1K hit 99.2%). Keepers hold the *real* system prompt.
- Held KV ≈ **9.4 MiB per 1K tokens**; keeper ≈ 45 MiB. Budget floors in
  `budget.py` (default 20 GiB free) reflect a shared 128 GB card.
- If the engine ever runs `--idle-unload N`, the keeper must be refreshed
  inside the window or restarted after — unload wipes conversation KV and
  costs ~13 s + cold prefill to resume.

## Failure modes & recovery

| Failure | Recovery |
| --- | --- |
| Sandbox gone (reboot/crash) | Next round reseeds from host workspace; keeper re-starts; log continues from host snapshot |
| Gateway down | systemd `Restart=on-failure`; automations resume |
| Engine down | Tools fail; agent logs the failed round and escalates to the operator; **no self-repair attempts** (no engine control exists by design). Seen once: about 32 hours of failed rounds, then a verified keeper refresh after the operator restarted the engine |
| Slot pressure (demand > slots) | `budget.py` exits 1; agent adds no load, logs a `slot-pressure` line with peak demand and window reuse, and tells the operator to cap concurrency or raise `max_running` |
| Agent's own model provider down | OpenClaw's preflight fails and the round is recorded as `skipped` — nothing runs and nothing is logged until the provider is back (runbook pitfall #27) |
| Policy drift | Re-lint (`openshell policy lint`), recreate sandboxes (filesystem changes need recreation; network rules update live) |
| Config writes → sqlite-maintenance lock | Agent turns fail ~2 min; wait and retry (runbook pitfall #14) |

## What the cage buys (the point of all this)

An agent with operational access to serving infrastructure is one prompt
injection away from disaster *unless the worst case is impossible*. Here the
worst case is bounded by policy, not by the agent's good behavior: one
network destination and four requests on it, writes confined to the
workspace roots and `/tmp`, no
engine control API, an audit log of every action — and a demonstrated
denial when the boundary is probed.
That's the difference between "trust me" and "check the kernel."
