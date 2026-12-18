#!/bin/sh
# pull-artifacts.sh — host-side mirror for Cache Marshal artifacts. (v2)
#
# OpenClaw's mirror-mode sync-back does not fire for automation ("isolated")
# turns, so this pulls the authoritative artifacts OUT of the live OpenShell
# sandbox to the host workspace after every keeper-refresh round:
#   /sandbox/marshal/decision-log.jsonl  ->  workspace-marshal/marshal/
#   /sandbox/marshal/keeper_state.json   ->  workspace-marshal/marshal/
#
# v2 fixes (found 2026-12-18 while staging the demo video):
#  1. The "last oc-* sandbox is the marshal's" heuristic broke once
#     session-scoped sandboxes accumulated — one per automation round.
#     Now: scan every oc-* sandbox and pick the one whose decision log
#     has the most lines.
#  2. Replace-semantics could DROP entries when two lineages diverged
#     (an automation-round sandbox and an interactive-session sandbox each
#     appended to their own copy of the log). Now: union-merge by line —
#     the host log only ever grows, never loses an entry.
#
# Runs as an OpenClaw automation command payload every 10m, and can be run
# manually any time. Scan cost scales with sandbox count; if automation
# rounds pile up session sandboxes (known OpenClaw behavior with
# scope: session), prune stale ones or accept the slower scan.

set -u
DEST="$HOME/.openclaw/workspace-marshal/marshal"
mkdir -p "$DEST"

# pick the sandbox with the largest decision log
best=""
bestn=0
for SB in $(openshell sandbox list 2>/dev/null | awk '/^oc-/{print $1}'); do
    n=$(openshell sandbox exec "$SB" -- sh -c 'wc -l < /sandbox/marshal/decision-log.jsonl 2>/dev/null' 2>/dev/null | tr -d ' ')
    case "$n" in ''|*[!0-9]*) continue ;; esac
    if [ "$n" -gt "$bestn" ]; then bestn="$n"; best="$SB"; fi
done

if [ -z "$best" ]; then
    echo "pull-artifacts: no oc-* sandbox with a decision log; nothing to pull"
    exit 0
fi

merged=0
for f in decision-log.jsonl keeper_state.json; do
    src="/sandbox/marshal/$f"
    openshell sandbox exec "$best" -- test -f "$src" 2>/dev/null || continue
    openshell sandbox exec "$best" -- cat "$src" 2>/dev/null > "/tmp/pull-artifacts-$f" || continue
    if [ "$f" = "decision-log.jsonl" ]; then
        touch "$DEST/$f"
        while IFS= read -r line; do
            [ -z "$line" ] && continue
            grep -FqxF "$line" "$DEST/$f" || { printf '%s\n' "$line" >> "$DEST/$f"; merged=$((merged + 1)); }
        done < "/tmp/pull-artifacts-$f"
    else
        cp "/tmp/pull-artifacts-$f" "$DEST/$f"
    fi
    rm -f "/tmp/pull-artifacts-$f"
done

echo "pull-artifacts: sandbox=$best source_lines=$bestn new_merged=$merged host_lines=$(wc -l < "$DEST/decision-log.jsonl" 2>/dev/null || echo 0)"