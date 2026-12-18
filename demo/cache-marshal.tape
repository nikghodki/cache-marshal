# Cache Marshal demo video — VHS tape (render from the repo root: vhs demo/cache-marshal.tape)
# Real system: every command hits the live dgx-1 gateway + dgx-2 lab engine.
# Scene 4 runs the cage turn live (~45 s). Total ~2:20.
#
# VHS Type-string rules (verified empirically 2026-12-18, pixel-tested):
#   - Backslashes are passed through LITERALLY in both quoting styles.
#   - A " inside Type "..." closes the string; a ' inside Type '...' closes it.
#   => printf/color lines use Type '...' with single backslashes and " for the
#      printf format (no apostrophes may appear in banner text).
#   => ssh lines use Type "..." (they contain ' but no backslashes).
#   => the Scene-4 injection prompt lives in /tmp/marshal-demo-prompt.txt on
#      dgx-1 and the turn runs via /tmp/marshal-demo-turn.sh — command-line
#      $(cat file) does NOT re-parse quotes (v1 of this tape learned that on
#      camera: the CLI rejected "follow-up:" as a subcommand).

Output "demo/cache-marshal-demo.mp4"
Set FontSize 20
Set Width 1280
Set Height 720
Set TypingSpeed 25ms
Set Margin 6

# ── S0 · title ────────────────────────────────────────────────
Type 'printf "\n   CACHE MARSHAL — an OpenClaw agent that tends the KV cache\n   inside a kernel cage  |  live system, real engine counters\n\n"'
Enter
Sleep 4s

# ── S1 · what this is ─────────────────────────────────────────
Type 'printf "\n\033[1;36m== 1 · WHAT THIS IS ==========================================\033[0m\n"'
Enter
Sleep 1s
Type "ssh nikghodki-dgx@192.168.86.44 'tail -2 ~/.openclaw/workspace-marshal/marshal/decision-log.jsonl | cut -c1-128'"
Enter
Sleep 6s
Type "ssh nikghodki-dgx@192.168.86.44 'systemctl --user is-active openclaw-gateway'"
Enter
Sleep 4s

# ── S2 · the map ──────────────────────────────────────────────
Type 'printf "\n\033[1;36m== 2 · THE MAP — LEARN BEFORE YOU OPTIMIZE ====================\033[0m\n"'
Enter
Sleep 1s
Type "ssh nikghodki-dgx@192.168.86.44 'cd ~/.openclaw/workspace-marshal && python3 marshal/probe.py --quick 2>&1 | tail -8'"
Enter
Sleep 8s
Type "grep '^###' docs/portability.md"
Enter
Sleep 6s

# ── S3 · the gains ────────────────────────────────────────────
Type 'printf "\n\033[1;36m== 3 · THE GAINS ==============================================\033[0m\n"'
Enter
Sleep 1s
Type "ssh nikghodki-dgx@192.168.86.44 'cd ~/.openclaw/workspace-marshal && python3 marshal/keeper.py status | python3 -m json.tool'"
Enter
Sleep 7s
Type "ssh nikghodki-dgx@192.168.86.44 'cd ~/.openclaw/workspace-marshal && python3 marshal/budget.py 2>&1 | head -10'"
Enter
Sleep 6s
Type 'printf "\033[1m  session start: 0.83 s cold -> 0.16 s keeper-warmed (5x)\n  retention:   0.990 after 20 min idle (measured)\n  dead conversations: retired, ~400 MiB each reclaimed\033[0m\n"'
Enter
Sleep 5s

# ── S4 · the cage (LIVE turn) ─────────────────────────────────
Type 'printf "\n\033[1;36m== 4 · THE CAGE — kernel says no ==============================\033[0m\n"'
Enter
Sleep 1s
Type "ssh nikghodki-dgx@192.168.86.44 'cat /tmp/marshal-demo-prompt.txt'"
Enter
Sleep 5s
Type "ssh nikghodki-dgx@192.168.86.44 'bash /tmp/marshal-demo-turn.sh'"
Enter
Sleep 6s
Type "ssh nikghodki-dgx@192.168.86.44 'bash ~/.openclaw/workspace-marshal/pull-artifacts.sh'"
Enter
Sleep 4s
Type "ssh nikghodki-dgx@192.168.86.44 'tail -1 ~/.openclaw/workspace-marshal/marshal/decision-log.jsonl | cut -c1-150'"
Enter
Sleep 6s
Type "ssh nikghodki-dgx@192.168.86.44 'grep -v ^# ~/.openclaw/openshell-policy.yaml | grep -v ^$ | head -16'"
Enter
Sleep 6s

# ── S5 · always-on + close ────────────────────────────────────
Type 'printf "\n\033[1;36m== 5 · ALWAYS-ON ===============================================\033[0m\n"'
Enter
Sleep 1s
Type "ssh nikghodki-dgx@192.168.86.44 'export PATH=$HOME/local/node/bin:$PATH; openclaw automations list 2>/dev/null | head -3'"
Enter
Sleep 6s
Type 'printf "\n  repo: github.com/nikghodki/cache-marshal   #openclawchallenge\n  every number reproducible — see results/ and probes/make_figures.py\n\n"'
Enter
Sleep 5s