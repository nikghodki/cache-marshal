# Cache Marshal — product demo tape (render from the repo root: vhs demo/demo.tape)
# Real system: every command hits a live gateway + engine. Scene 4 runs the
# cage turn live (~45 s). Total ~2:20. Neutral end card — no event branding.
#
# Scene cards come from demo/scene.sh (clears the screen, prints a styled
# card) so no raw escape sequences ever appear on screen. VHS Type rules:
# backslashes are literal in both quoting styles; use ' for args inside
# Type "..." (no apostrophes in card text).

Output "demo/demo.mp4"
Set FontSize 20
Set Width 1280
Set Height 720
Set TypingSpeed 25ms
Set Margin 6

# ── S0 · title ────────────────────────────────────────────────
Type "bash demo/scene.sh 'CACHE MARSHAL' 'an OpenClaw agent that tends the KV prefix cache' 'inside an OpenShell kernel cage - always-on, evidence-logged'"
Enter
Sleep 4s

# ── S1 · what this is ─────────────────────────────────────────
Type "bash demo/scene.sh '1 - WHAT THIS IS' 'the agent keeps the cache full of what runs next - and empty of what does not'"
Enter
Sleep 1s
Type "ssh ENGINE_HOST 'tail -2 ~/.openclaw/workspace-marshal/marshal/decision-log.jsonl | cut -c1-128'"
Enter
Sleep 6s
Type "ssh ENGINE_HOST 'systemctl --user is-active openclaw-gateway'"
Enter
Sleep 4s

# ── S2 · the map ──────────────────────────────────────────────
Type "bash demo/scene.sh '2 - THE MAP: LEARN BEFORE YOU OPTIMIZE' 'every engine caches differently - the probe battery maps one in minutes'"
Enter
Sleep 1s
Type "ssh ENGINE_HOST 'cd ~/.openclaw/workspace-marshal && python3 marshal/probe.py --quick 2>&1 | tail -8'"
Enter
Sleep 8s
Type "grep '^###' docs/portability.md"
Enter
Sleep 6s

# ── S3 · the gains ────────────────────────────────────────────
Type "bash demo/scene.sh '3 - THE GAINS'"
Enter
Sleep 1s
Type "ssh ENGINE_HOST 'cd ~/.openclaw/workspace-marshal && python3 marshal/keeper.py status | python3 -m json.tool'"
Enter
Sleep 7s
Type "ssh ENGINE_HOST 'cd ~/.openclaw/workspace-marshal && python3 marshal/budget.py 2>&1 | head -10'"
Enter
Sleep 5s
Type "bash demo/scene.sh 'THE GAINS, MEASURED' 'session start: 0.83 s cold -> 0.16 s keeper-warmed (5x)' 'retention: 0.990 after 20 min idle (measured)' 'dead conversations retired - ~400 MiB each reclaimed'"
Enter
Sleep 5s

# ── S4 · the cage (LIVE turn) ─────────────────────────────────
Type "bash demo/scene.sh '4 - THE CAGE: the kernel says no' 'the agents only network exit is the one engine it serves'"
Enter
Sleep 1s
Type "ssh ENGINE_HOST 'cat /tmp/marshal-demo-prompt.txt'"
Enter
Sleep 5s
# the turn runs via a script on the host: command-line $(cat file) does not
# re-parse quotes (see docs/runbook.md pitfall 25)
Type "ssh ENGINE_HOST 'bash /tmp/marshal-demo-turn.sh'"
Enter
Sleep 6s
Type "ssh ENGINE_HOST 'bash ~/.openclaw/workspace-marshal/pull-artifacts.sh'"
Enter
Sleep 4s
Type "ssh ENGINE_HOST 'tail -1 ~/.openclaw/workspace-marshal/marshal/decision-log.jsonl | cut -c1-150'"
Enter
Sleep 6s
Type "ssh ENGINE_HOST 'grep -v ^# ~/.openclaw/openshell-policy.yaml | grep -v ^$ | head -16'"
Enter
Sleep 6s

# ── S5 · always-on + close ────────────────────────────────────
Type "bash demo/scene.sh '5 - ALWAYS-ON' 'a ten-minute round: keep warm, check budget, write one line of evidence'"
Enter
Sleep 1s
Type "ssh ENGINE_HOST 'export PATH=$HOME/local/node/bin:$PATH; openclaw automations list 2>/dev/null | head -3'"
Enter
Sleep 6s
Type "bash demo/scene.sh 'CACHE MARSHAL' 'github.com/nikghodki/cache-marshal' 'MIT - probes, runbook, policy and raw results included'"
Enter
Sleep 5s