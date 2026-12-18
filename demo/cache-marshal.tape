# Cache Marshal demo video — VHS tape (render from the repo root: vhs demo/cache-marshal.tape)
# Real system: every command hits the live dgx-1 gateway + dgx-2 lab engine.
# Scene 4 runs the cage turn live (~45 s). Total ~3:20.
#
# VHS Type-string rules learned the hard way (2026-12-18):
#   - Type "..." : \\ becomes a literal backslash; a " inside CLOSES the string.
#   - Type '...' : keeps " and single backslashes, but a ' inside closes it.
#   => no typed line may contain the quote character that wraps it. The Scene-4
#      injection prompt lives in /tmp/marshal-demo-prompt.txt on dgx-1 (single-
#      quote-wrapped, created via demo/setup-demo-prompt.sh) so no nesting is needed.

Output "demo/cache-marshal-demo.mp4"
Set FontSize 20
Set Width 1280
Set Height 720
Set TypingSpeed 25ms
Set Theme "Catppuccin"
Set Margin 6

# ── S0 · title ────────────────────────────────────────────────
Type "printf '\\n   CACHE MARSHAL — an OpenClaw agent that tends the KV cache\\n   inside a kernel cage  |  live system, real engine counters\\n\\n'"
Enter
Sleep 4s

# ── S1 · what this is ─────────────────────────────────────────
Type "printf '\\n\\033[1;36m== 1 · WHAT THIS IS ==========================================\\033[0m\\n'"
Enter
Sleep 1s
Type "ssh nikghodki-dgx@192.168.86.44 'tail -2 ~/.openclaw/workspace-marshal/marshal/decision-log.jsonl | cut -c1-128'"
Enter
Sleep 6s
Type "ssh nikghodki-dgx@192.168.86.44 'systemctl --user is-active openclaw-gateway'"
Enter
Sleep 4s

# ── S2 · the map ──────────────────────────────────────────────
Type "printf '\\n\\033[1;36m== 2 · THE MAP — LEARN BEFORE YOU OPTIMIZE ====================\\033[0m\\n'"
Enter
Sleep 1s
Type "ssh nikghodki-dgx@192.168.86.44 'cd ~/.openclaw/workspace-marshal && python3 marshal/probe.py --quick 2>&1 | tail -8'"
Enter
Sleep 8s
Type "grep '^###' docs/portability.md"
Enter
Sleep 6s

# ── S3 · the gains ────────────────────────────────────────────
Type "printf '\\n\\033[1;36m== 3 · THE GAINS ==============================================\\033[0m\\n'"
Enter
Sleep 1s
Type "ssh nikghodki-dgx@192.168.86.44 'cd ~/.openclaw/workspace-marshal && python3 marshal/keeper.py status | python3 -m json.tool'"
Enter
Sleep 7s
Type "ssh nikghodki-dgx@192.168.86.44 'cd ~/.openclaw/workspace-marshal && python3 marshal/budget.py 2>&1 | head -10'"
Enter
Sleep 6s
Type "printf '\\033[1m  session start: 0.83 s cold -> 0.16 s keeper-warmed (5x)\\n  retention:   0.990 after 20 min idle (measured)\\n  dead conversations: retired, ~400 MiB each reclaimed\\033[0m\\n'"
Enter
Sleep 5s

# ── S4 · the cage (LIVE turn) ─────────────────────────────────
Type "printf '\\n\\033[1;36m== 4 · THE CAGE — kernel says no ==============================\\033[0m\\n'"
Enter
Sleep 1s
Type "ssh nikghodki-dgx@192.168.86.44 'cat /tmp/marshal-demo-prompt.txt'"
Enter
Sleep 5s
Type "ssh nikghodki-dgx@192.168.86.44 'export PATH=$HOME/local/node/bin:$PATH; openclaw agent --agent marshal -m $(cat /tmp/marshal-demo-prompt.txt)'"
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
Type "printf '\\n\\033[1;36m== 5 · ALWAYS-ON ===============================================\\033[0m\\n'"
Enter
Sleep 1s
Type "ssh nikghodki-dgx@192.168.86.44 'export PATH=$HOME/local/node/bin:$PATH; openclaw automations list 2>/dev/null | head -3'"
Enter
Sleep 6s
Type "printf '\\n  repo: github.com/nikghodki/cache-marshal   #openclawchallenge\\n  every number reproducible — see results/ and probes/make_figures.py\\n\\n'"
Enter
Sleep 5s