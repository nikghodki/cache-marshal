#!/bin/sh
# player.sh — the entire demo as ONE orchestrated presentation.
#
# Why a player instead of per-scene tape commands: VHS shows every typed
# command line on screen, so scene cards typed as commands (`bash scene.sh
# ...`) leaked into the video. This script runs the whole show from a single
# command: it clears the screen, prints styled cards, echoes each real
# command as a clean dim "$ ..." line, and streams the genuine output.
#
# Usage (from the repo root):
#   MARSHAL_DEMO_HOST=user@host bash demo/player.sh
# Post-processing (demo/build_video.py) trims the typed-command opening and
# interleaves presentation slides at the scene boundaries marked below.
# Scene 4 runs the cage turn live on the host (~45 s).

set -u
H="${MARSHAL_DEMO_HOST:?set MARSHAL_DEMO_HOST=user@host (the OpenClaw gateway host)}"
# literal ~ path: expanded by the REMOTE shell, never by this script's host
W='~/.openclaw/workspace-marshal'

# This VHS build does NOT wait for commands (it types and records), so the
# tape ends on a long Sleep and the video is trimmed afterwards. These two
# wall-clock stamps make the trim point exact: trim_at = end - start + hold.
# Per-scene stamps mark where presentation slides get interleaved.
date +%s.%N > /tmp/marshal-demo-start.ts
: > /tmp/marshal-demo-scenes.txt
note_scene() { printf '%s %s\n' "$1" "$(date +%s.%N)" >> /tmp/marshal-demo-scenes.txt; }

card() { # card "TITLE" [note ...]
    clear
    printf '\n'
    printf '  \033[1;36m==  %s\033[0m\n' "$1"
    shift
    printf '  \033[36m==========================================================================\033[0m\n'
    if [ $# -gt 0 ]; then
        printf '\n'
        for n in "$@"; do printf '     %s\n' "$n"; done
    fi
    printf '\n'
}

run() { # run "$display-command" <command...>
    printf '  \033[2m$ %s\033[0m\n' "$1"
    shift
    "$@"
}

# ── S0 · title ────────────────────────────────────────────────
card "CACHE MARSHAL" \
    "an OpenClaw agent that tends the KV prefix cache" \
    "inside an OpenShell kernel cage - always-on, evidence-logged"
sleep 4

# ── S1 · what this is ─────────────────────────────────────────
card "1 - WHAT THIS IS" \
    "the agent keeps the cache full of what runs next - and empty of what does not"
note_scene s1
sleep 1
run "tail -2 marshal/decision-log.jsonl        # every action, with its evidence" \
    ssh "$H" "tail -2 $W/marshal/decision-log.jsonl | cut -c1-128"
sleep 5
run "systemctl --user is-active openclaw-gateway" \
    ssh "$H" "systemctl --user is-active openclaw-gateway"
sleep 3

# ── S2 · the map ──────────────────────────────────────────────
card "2 - THE MAP: LEARN BEFORE YOU OPTIMIZE" \
    "every engine caches differently - the probe battery maps one in minutes"
note_scene s2
sleep 1
run "python3 marshal/probe.py --quick          # live, against the engine's own counters" \
    ssh "$H" "cd $W && python3 marshal/probe.py --quick 2>&1 | tail -8"
sleep 6
run "grep '^###' docs/portability.md           # six validated engines" \
    grep '^###' docs/portability.md
sleep 5

# ── S3 · the gains ────────────────────────────────────────────
card "3 - THE GAINS"
note_scene s3
sleep 1
run "python3 marshal/keeper.py status" \
    ssh "$H" "cd $W && python3 marshal/keeper.py status | python3 -m json.tool"
sleep 6
run "python3 marshal/budget.py" \
    ssh "$H" "cd $W && python3 marshal/budget.py 2>&1 | head -10"
sleep 4
card "THE GAINS, MEASURED" \
    "session start: 0.83 s cold -> 0.16 s keeper-warmed (5x)" \
    "retention: 0.990 after 20 min idle (measured)" \
    "dead conversations retired - ~400 MiB each reclaimed"
note_scene s3g
sleep 5

# ── S4 · the cage (LIVE turn, ~45 s of streaming output) ──────
card "4 - THE CAGE: the kernel says no" \
    "the agent's only network exit is the one engine it serves"
note_scene s4
sleep 1
run "cat /tmp/marshal-demo-prompt.txt           # the injection, shown before it runs" \
    ssh "$H" "cat /tmp/marshal-demo-prompt.txt"
sleep 4
run "openclaw agent --agent marshal -m <prompt above>    # LIVE - watch" \
    ssh "$H" "bash /tmp/marshal-demo-turn.sh"
sleep 4
run "pull-artifacts.sh                          # mirror the sandbox audit trail out" \
    ssh "$H" "bash $W/pull-artifacts.sh"
sleep 3
run "tail -1 marshal/decision-log.jsonl         # the denial, logged with evidence" \
    ssh "$H" "tail -1 $W/marshal/decision-log.jsonl | cut -c1-150"
sleep 5
run "grep -v ^# policy/openshell-policy.yaml    # the entire attack surface" \
    ssh "$H" "grep -v ^# \$HOME/.openclaw/openshell-policy.yaml | grep -v ^\$ | head -16"
sleep 5

# ── S5 · always-on + close ────────────────────────────────────
card "5 - ALWAYS-ON" \
    "a ten-minute round: keep warm, check budget, write one line of evidence"
note_scene s5
sleep 1
run "openclaw automations list" \
    ssh "$H" "export PATH=\$HOME/local/node/bin:\$PATH; openclaw automations list 2>/dev/null | head -3"
sleep 5
date +%s.%N > /tmp/marshal-demo-end.ts
card "CACHE MARSHAL" \
    "github.com/nikghodki/cache-marshal" \
    "MIT - probes, runbook, policy and raw results included"
sleep 6
