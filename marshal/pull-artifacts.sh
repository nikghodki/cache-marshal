#!/bin/sh
# pull-artifacts.sh — host-side mirror for Cache Marshal artifacts. (v3)
#
# OpenClaw's mirror-mode sync-back does not fire for automation ("isolated")
# turns, so this pulls the authoritative artifacts OUT of the live OpenShell
# sandbox to the host workspace after every keeper-refresh round:
#   /sandbox/marshal/decision-log.jsonl                 ->  workspace-marshal/marshal/
#   /sandbox/marshal/keeper_state_<host>_<port>.json    ->  workspace-marshal/marshal/
#
# v3: union-merge from EVERY sandbox (v2 picked only the longest log, which
# misses entries appended in other session sandboxes — automation rounds and
# interactive turns each carry their own copy). The host log only ever grows.
#
# History of fixes (all found 2026-12-18):
#  v1: "last oc-* sandbox" + replace-semantics — broke with sandbox sprawl
#      and could drop diverged-lineage entries.
#  v2: longest-log + union-merge — still dropped entries living in other
#      sandboxes than the longest one.
#
# Scan cost scales with sandbox count; session-scoped sandboxes accumulate
# per automation round (known OpenClaw behavior with scope: session), so
# prune stale ones or accept the slower scan.

set -u
DEST="$HOME/.openclaw/workspace-marshal/marshal"
mkdir -p "$DEST"
touch "$DEST/decision-log.jsonl"

merged=0
scanned=0
for SB in $(openshell sandbox list 2>/dev/null | awk '/^oc-/{print $1}'); do
    openshell sandbox exec "$SB" -- test -f /sandbox/marshal/decision-log.jsonl 2>/dev/null || continue
    scanned=$((scanned + 1))
    openshell sandbox exec "$SB" -- cat /sandbox/marshal/decision-log.jsonl 2>/dev/null > /tmp/pull-artifacts-log.jsonl || continue
    while IFS= read -r line; do
        [ -z "$line" ] && continue
        grep -FqxF "$line" "$DEST/decision-log.jsonl" || { printf '%s\n' "$line" >> "$DEST/decision-log.jsonl"; merged=$((merged + 1)); }
    done < /tmp/pull-artifacts-log.jsonl
    # keeper state is per engine (keeper_state_<host>_<port>.json); the last
    # sandbox that has one wins (mirrors are near-identical)
    for f in $(openshell sandbox exec "$SB" -- sh -c 'ls /sandbox/marshal/keeper_state*.json 2>/dev/null' 2>/dev/null); do
        name="${f##*/}"
        if openshell sandbox exec "$SB" -- cat "$f" 2>/dev/null > "$DEST/$name.tmp" && [ -s "$DEST/$name.tmp" ]; then
            mv "$DEST/$name.tmp" "$DEST/$name"
        else
            rm -f "$DEST/$name.tmp"
        fi
    done
done
rm -f /tmp/pull-artifacts-log.jsonl

echo "pull-artifacts: sandboxes_scanned=$scanned new_merged=$merged host_lines=$(wc -l < "$DEST/decision-log.jsonl" 2>/dev/null || echo 0)"
