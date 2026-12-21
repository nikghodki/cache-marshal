# Runbook — reproducing the Cache Marshal from scratch

Everything below was done for real on 2026-12-18 against two DGX Spark (GB10,
aarch64, 121 GiB unified) nodes running Ubuntu 24.04. Times are measured.
The pitfall catalog at the end is the hard-won part — read it before
debugging anything.

## 0. Prerequisites

- Linux host for OpenClaw (dgx-1) + a Basalt-class engine endpoint (dgx-2).
  Any OpenAI-compatible engine works if you adapt the tools' metrics calls;
  the behavior model is Basalt-specific.
- Docker ≥ 28 on both (we ran 29.6.2), NVIDIA container runtime, user in the
  `docker` group.
- ~60 GiB free disk for images; check engine memory headroom before standing
  up a second model instance (see pitfall #21).

## 1. OpenShell (pin v0.1.12)

```bash
# Official installer; 0.1.13 dropped the arm64 deb, so pin the last one
# that ships packages for your platform:
curl -fsSL https://raw.githubusercontent.com/nvidia/openshell/main/install.sh \
  | OPENSHELL_VERSION=v0.1.12 sh -s -- --yes   # exact flags per current installer docs
openshell --version    # 0.1.12
openshell doctor       # expect all green
```

Verify Landlock is available (kernel LSM list must include `landlock`):
`cat /sys/kernel/security/lsm`. Our GB10 kernel (7.0.0-1025-nvidia) has it;
BTF is present too (needed for eBPF-based tooling).

## 2. Node + OpenClaw

```bash
# Node from the official tarball (SHA-verified), user-local:
# https://nodejs.org/dist/v26.12.1/ — extract to ~/local/node, add bin to PATH.
# Do NOT use an older 26.10.x: OpenClaw warns it is below the security patch
# level (Oct 2026 eMudhra incident); 26.12.1+ is the floor.
npm install -g openclaw          # 2026.12.15 at time of writing
openclaw --version
```

Pitfall #7: if you later swap the Node install (symlink), **reinstall global
npm packages** — the old tree's bins vanish from PATH silently.

## 3. Sandbox image (base + derived)

```bash
# Base image via OpenClaw's builder (produces openclaw-sandbox:trixie-slim):
bash "$(npm root -g)/openclaw/scripts/sandbox-image-build.sh"

# Derived layer (sandbox-image/Dockerfile.os): the base runs as USER sandbox,
# which cannot mkdir /sandbox at /. Pre-create both workspace roots:
docker build -t openclaw-sandbox:trixie-slim-os -f sandbox-image/Dockerfile.os .
```

Without the derived layer every sandboxed turn dies with
`mkdir: cannot create directory '/sandbox': Permission denied` (pitfall #3).

## 4. Agent + workspace

```bash
openclaw agents add marshal --non-interactive \
  --workspace ~/.openclaw/workspace-marshal \
  --model <provider>/<model-id>          # the Marshal's brain model

# Copy from this repo into the workspace. The tools sit flat in marshal/;
# MARSHAL.md and the puller sit at the workspace root.
W=~/.openclaw/workspace-marshal
mkdir -p "$W/marshal"
cp marshal/tools/*.py        "$W/marshal/"
cp marshal/MARSHAL.md        "$W/MARSHAL.md"
cp marshal/pull-artifacts.sh "$W/pull-artifacts.sh" && chmod +x "$W/pull-artifacts.sh"
# Engine API key, if the engine needs one (never commit it):
install -m 600 /path/to/engine_api_key "$W/marshal/lab_api_key"

# Append the role section to the scaffolded AGENTS.md:
cat marshal/AGENTS-role.md >> "$W/AGENTS.md"
# Fill in IDENTITY.md (see marshal/IDENTITY-example.md), then:
openclaw agents set-identity --agent marshal --from-identity
```

Note the `--agent` **flag** on set-identity/agent commands (positional agent
name → "Too many arguments", pitfall #16).

Path note: in this repository the tools live in `marshal/tools/`; in the
deployed workspace (and so inside the sandbox) they are `marshal/keeper.py`,
`marshal/budget.py` and so on. The automation prompt in §7 and the
verification steps in §8 use the deployed paths.

## 5. Policy

`policy/openshell-policy.yaml` — filesystem read-write limited to the
workspace roots `/sandbox` + `/agent`, plus `/tmp` and `/dev/null`; network =
single `lab_engine` rule (engine host:port) bound to the real binary paths
inside the image (`readlink -f` them: on Debian trixie `/bin/sh` →
`/usr/bin/dash`, `/usr/bin/python3` → `/usr/bin/python3.13`) and limited to
the four requests the tools make: `GET /health`, `GET /metrics`,
`GET /v1/models`, `POST /v1/chat/completions`.

Keep the `protocol: rest`, `enforcement: enforce` and `rules` lines. An
endpoint without `protocol` allows every method and path on that port (see
pitfall #26).

```bash
cp policy/openshell-policy.yaml ~/.openclaw/openshell-policy.yaml
# edit the network rule's host/port to your engine, then:
openshell policy lint ~/.openclaw/openshell-policy.yaml   # must pass before use
```

Wire it in `~/.openclaw/openclaw.json`:

```json
{
  "agents": {"defaults": {"sandbox": {
    "mode": "all", "backend": "openshell",
    "scope": "session", "workspaceAccess": "rw"}}},
  "plugins": {"entries": {"openshell": {"enabled": true, "config": {
    "from": "openclaw-sandbox:trixie-slim-os",
    "mode": "mirror",
    "policy": "/home/<user>/.openclaw/openshell-policy.yaml"}}}}
}
```

`from` must be a **real, buildable image reference** — the plugin default
`"openclaw"` is not pullable and fails with a Docker 404 (pitfall #2).
`openclaw config validate` after editing.

## 6. Gateway service

```bash
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/openclaw-gateway.service <<'EOF'
[Unit]
Description=OpenClaw Gateway (Cache Marshal host)
After=network-online.target

[Service]
Type=simple
ExecStart=/home/<user>/local/node/bin/openclaw gateway
Restart=on-failure
RestartSec=5
Environment=PATH=/home/<user>/local/node/bin:/usr/local/bin:/usr/bin:/bin

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now openclaw-gateway.service
loginctl show-user $USER | grep Linger     # must be yes (else: loginctl enable-linger)
```

## 7. Automations + puller

```bash
# Keeper-refresh rounds (job name is POSITIONAL with --every):
openclaw automations add keeper-refresh --every 10m --agent marshal \
  --display-name "Cache Marshal round" \
  --description "Scheduled round: keeper refresh + budget check + decision log" \
  --idle-only --best-effort-deliver \
  --message "Scheduled round (every 10m). Follow MARSHAL.md. 1) python3 marshal/keeper.py refresh - if no keeper state exists, run start, then confirm with status. 2) python3 marshal/budget.py - if WARN, act per MARSHAL.md rules. 3) Append exactly one decision-log line for this round with the engine evidence. Finish with a one-line status."

# Artifact puller (mirror sync-back does NOT fire for automation turns):
openclaw automations add artifact-pull --every 10m \
  --command /home/<user>/.openclaw/workspace-marshal/pull-artifacts.sh \
  --display-name "artifact-pull" --best-effort-deliver

openclaw automations list
openclaw automations run <job-id>     # ID, not name (pitfall #16)
openclaw automations runs <job-id>    # history + summaries
```

## 8. Verification sequence (do these in order)

1. `openshell doctor` — green.
2. `openshell policy lint <policy>` — valid.
3. First sandboxed turn:
   `openclaw agent --agent marshal --local -m "Run hostname, whoami, pwd"`
   → expect sandbox identity (container hostname, `sandbox` user, `/sandbox`).
   First request after an engine restart pays ~13 s expert warm-up — normal.
4. Egress allow: run `marshal/metrics.py` in the turn → real engine numbers.
5. Egress deny (the cage proof): ask it to `curl -s -m 8 https://example.com`
   → expect exit 7, no output, agent reports the denial and continues.
   Then the same for the allowed host: ask it to run
   `curl -s -o /dev/null -w '%{http_code}' -X DELETE http://<engine>/v1/models`
   → expect `403`. `openshell logs <sandbox>` shows the first as
   `NET:OPEN … DENIED` and the second as `HTTP:DELETE … DENIED … engine:l7`.
   If the second request reaches the engine, the endpoint is missing
   `protocol: rest`.
6. Automation test-fire → `automations runs` shows an agent summary.
7. Puller: run `pull-artifacts.sh` manually → host workspace gains
   `decision-log.jsonl` + fresh `keeper_state_<host>_<port>.json`.
8. Wait one cycle (~10 m): a fully autonomous round should land a second
   decision-log entry on the host without any human input.

## 9. Lab engine (optional — for a safe target)

A dedicated Basalt container so the Marshal never touches prod routes:

```bash
docker run -d --name basalt-lab --gpus all --ipc=host \
  -v /home/<user>/.cache/huggingface:/root/.cache/huggingface:ro \
  -v /home/<user>/basalt-lab:/lab \
  -p <engine-ip>:8300:8100 \
  --entrypoint basalt basalt:local \
  serve --config /lab/config.json --host 0.0.0.0 --port 8100 \
  --api-key-file /lab/api_key
```

`config.json` shape (v2): `server {host, port}`, `engine {max-context, kv:
"int8", max_running, spec}`, `models [{model: <pack path>, alias, max_running}]`.
Bind to a non-LAN interface when possible; generate the API key yourself
(`openssl rand -hex 24`, chmod 600). Startup line to confirm: `max-running=N`.
Health: `curl http://<ip>:8300/health` → `"loaded": true`.

The tools read the engine URL from `MARSHAL_ENGINE` (default
`http://10.100.136.2:8300`) and the key from `marshal/lab_api_key`
(override with `MARSHAL_API_KEY_FILE`).
**Put the policy's network rule host:port to match your engine**, then
re-lint and recreate sandboxes (policy is applied at creation; network rules
can also update live via `openshell policy update`). The four allowed
requests cover every call the tools make on all six validated engines.

## 10. Pitfall catalog (everything that bit us, in order of pain)

1. **OpenShell 0.1.13 dropped arm64 debs.** Installer error names the fix
   (`OPENSHELL_VERSION` pin), but finding the last deb-shipping release took
   release archaeology. Pin v0.1.12 (or whatever your platform last shipped).
2. **Plugin default `from: "openclaw"` is not a pullable image** → Docker
   404 "repository does not exist". `from` must be a real image you built.
3. **Base sandbox image runs `USER sandbox`** → cannot `mkdir /sandbox` at
   `/`. Derived image must pre-create both roots with correct ownership.
4. **Restrictive default policy denies `/sandbox` writes** → custom policy
   YAML via the plugin's `policy` key; always `openshell policy lint` first.
5. **Landlock binds at process start**: `openshell policy set` on a live
   sandbox shows "Effective" but the running workload keeps its old domain
   until stop/start (or fresh creation). Filesystem changes need recreation;
   network rules update live.
6. **`openclaw sandbox recreate` hangs** while an Error-phase sandbox exists
   gateway-side. Always `openshell sandbox delete <name>` gateway-side FIRST,
   then recreate.
7. **Node symlink swap orphans `npm -g` packages.** Reinstall under the new
   tree; PATH pointing at an empty bin/ looks like "command not found".
8. **Basalt client-side TTFT lies** — the first SSE chunk precedes prefill
   completion. Ground truth: response `usage.prompt_tokens_details.cached_tokens`
   and engine-log `pp=<prompt>/<cached>c` lines.
9. **First request after engine restart pays ~13 s expert warm-up.** Don't
   mistake it for a cache failure.
10. **Granularity floor**: shared prefixes <~1K tokens never form cacheable
    blocks (75-token system = 0c; 3.1K = 99.2%). Keepers must hold realistically
    sized prompts (real system prompts are — use them).
11. **Retention capacity ≈ `max_running`.** Interleave more conversations
    than slots → LRU thrash: everything misses, even continuations 1.5 s old.
    At 2 slots, ~2 conversations cached, full stop. Held for minutes on the
    8-slot lab engine, 12 conversations hit on 4% of later turns where 8 hit
    on 100% (`results/pressure-sustained.json`). A single `/metrics` sample
    does not show it: the engine reports 1–6 active with the rest queued,
    never 8/8, which is why `budget.py` watches for 20 s and compares
    active + queued with the slot count.
12. **`--session-headers` is a no-op for cache matching** — matching is
    content-based and global; headers aren't even recorded in metrics.
13. **`--idle-unload N` unloads the MODEL** after N s idle → conversation KV
    goes with it; resume = ~13 s + cold prefill, then re-caches normally.
14. **sqlite-maintenance lock**: config/identity writes trigger a maintenance
    process holding a schema lock on `~/.openclaw/state/openclaw.sqlite` for
    ~2 min; concurrent `openclaw agent` turns fail at startup ("config could
    not be read"). Wait, then retry.
15. **exec tool parameter is `timeoutSeconds`**, not `timeout` (the agent
    recovers automatically, but scripted prompts should know).
16. **CLI arg shapes**: `set-identity`/`agent` take `--agent <id>` (flag, not
    positional); `automations add` takes the job NAME positionally with
    `--every`; `automations run/runs` take the job ID.
17. **Mirror sync-back doesn't fire for automation (isolated) turns** — zero
    sync log lines, host files stay stale. The puller script is the
    persistence mechanism; host→sandbox seeding works fine.
18. **`pgrep -f` self-matches** your own wrapper command line in wait loops —
    loops "wait" for themselves until the iteration cap. Match on the binary
    path or use `pgrep -x`, or exclude `$PPID`.
19. **Headless gateway**: automations with `announce → last` delivery have no
    route ("ok (not delivered)"). Use `--best-effort-deliver` so runs stay
    green; wire a channel later if you want mobile reports.
20. **Agent-written timestamps can be guessed/rounded** (observed: log `ts`
    predating its own sandbox's creation). MARSHAL.md now mandates real-clock
    stamps (`date -u +%FT%TZ`). Audit trails deserve real clocks.
21. **Second engine instance needs real headroom**: a 35B-class instance
    wanted ~37 GiB while prod held the rest; earlyoom was armed. Check
    `free -h` (unified memory = system RAM on GB10) before lab spin-ups.
22. **Never benchmark through the route serving your own assistant session**
    — contamination. Use a dedicated lab engine (this repo's whole `probes/lab`
    suite assumes one).
23. **The agent claimed a log append that never happened**: the first cage-turn
    dry run reported "one entry appended" — no entry existed in any sandbox or
    on the host. Re-running with a mandatory read-back (`tail -1` of the
    written file, output included in the report) produced a real, verified
    entry. Rule: any prompt that requires a write must require read-back
    evidence, and the host log gets verified after interactive turns.
24. **Session-scoped sandboxes accumulate per automation round**: 34 Ready
    `oc-*` sandboxes in one day (scope: session + 10-minute rounds). Prune
    stale ones before demos; `pull-artifacts.sh` (v3) scans every sandbox
    and **union-merges** all of their decision logs into the host copy. v1's
    "last sandbox + replace" semantics could drop entries when the
    automation-round and interactive-session lineages diverged, and v2's
    "longest log wins" still missed entries living in other sandboxes.
25. **`openclaw agent --local` refuses while the gateway runs** (it demands
    exclusive offline state ownership). Interactive turns go *through* the
    gateway — omit `--local`. Related infra noise: the sync layer warns
    `'/sandbox' is outside the sandbox workspace ('/home/sandbox')` on exec —
    the host puller is the reliable audit-trail path (which is why it exists).

26. **An OpenShell endpoint without `protocol` allows every method and
    path.** `host` + `port` alone is a plain TCP allowance: `DELETE`, `PUT`
    and any route on that port go through. `openshell policy lint` passes
    and the audit log still prints `HTTP:` lines, so nothing tells you. Add
    `protocol: rest`, `enforcement: enforce` and explicit `rules`; allowed
    requests then log with `engine:l7`, and anything else gets
    `403 policy_denied`. `openshell policy update --add-allow` also refuses
    to work on an endpoint that has no `protocol`.
27. **Rounds are skipped while the agent's own model is down.** OpenClaw
    runs a provider preflight before each automation round; if the agent's
    model endpoint refuses the connection, the run is recorded as `skipped`
    and nothing is logged in the decision log. An on-demand model that stops
    when idle will not be woken by the rounds if they bypass whatever wakes
    it. Here the provider's `baseUrl` was the engine container's own port
    while the model manager wakes the deployment only for requests through
    its gateway, so the preflight found nothing listening. That cost 200 of
    374 scheduled rounds in three days, and one more during the recording in
    `results/live-rounds/`. Check `openclaw automations runs <job-id>` for
    `skipped`, and either point the provider at the gateway that wakes the
    model or give the Marshal a model that stays loaded.

## 11. Tuning notes

- **Refresh interval vs retention**: keeper warmth held ≥150 s untouched in
  testing; conversations ≥300 s. The 10-minute cycle has ~4–6× headroom. On a
  loaded engine, tighten to 5m (retention shrinks under pressure — see #11).
- **Sandbox scope**: `session` = one sandbox per session (automations get
  their own). `agent` would share one sandbox across the Marshal's sessions —
  fewer sandboxes, same policy. Watch for accumulation if many sessions spawn.
- **Keeper size**: hold the agent's *real* system prompt (identity + tool
  schemas). That's also the honest demo: warming what the fleet actually
  shares.
- **Budget floors**: `budget.py --min-free-gib` default 20 GiB assumes a
  shared 128 GB card. Tune per node.
