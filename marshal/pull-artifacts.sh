#!/bin/sh
# pull-artifacts.sh — host-side mirror for Cache Marshal artifacts.
#
# OpenClaw's mirror-mode sync-back does not fire for automation ("isolated")
# turns, so this pulls the authoritative artifacts OUT of the live OpenShell
# sandbox to the host workspace after every keeper-refresh round:
#   /sandbox/marshal/decision-log.jsonl  ->  workspace-marshal/marshal/
#   /sandbox/marshal/keeper_state.json   ->  workspace-marshal/marshal/
#
# Idempotent snapshot semantics: host copies are replaced by sandbox copies
# (the sandbox log is the superset). Runs as an OpenClaw automation command
# payload every 10m, and can be run manually any time.
#
# Assumes the most recent oc-* sandbox is the marshal's (true while the
# marshal is the only sandboxed agent with live rounds).

set -u
SB=$(openshell sandbox list 2>/dev/null | awk '/^oc-/ {last=$1} END {print last}')
if [ -z "$SB" ]; then
    echo "pull-artifacts: no oc-* sandbox found; nothing to pull"
    exit 0
fi
PHASE=$(openshell sandbox list 2>/dev/null | awk -v n="$SB" '$1==n {print $NF}' | head -1)
DEST="/home/nikghodki-dgx/.openclaw/workspace-marshal/marshal"
mkdir -p "$DEST"

pulled=0
for f in decision-log.jsonl keeper_state.json; do
    if openshell sandbox exec "$SB" -- test -f "/sandbox/marshal/$f" 2>/dev/null; then
        if openshell sandbox exec "$SB" -- cat "/sandbox/marshal/$f" > "$DEST/$f.tmp" 2>/dev/null; then
            mv "$DEST/$f.tmp" "$DEST/$f"
            pulled=$((pulled+1))
        else
            rm -f "$DEST/$f.tmp"
            echo "pull-artifacts: cat failed for $f" >&2
        fi
    fi
done

echo "pull-artifacts: sandbox=$SB phase=$PHASE pulled=$pulled/2 log_lines=$(wc -l < "$DEST/decision-log.jsonl" 2>/dev/null || echo 0)"