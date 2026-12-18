#!/bin/bash
# fix-ninfer-libs.sh v2 — run ON dgx-1.
# ITERATIVE dependency resolution: ldd on dgx-2 can only discover deps of
# libs it can already open, so missing trees (FFmpeg pulls ~40 libs deep)
# require repeat rounds: resolve -> copy -> re-resolve -> repeat.
set -u
DGX2="nikghodki-dgx-2@10.100.136.2"
SSHO="-o BatchMode=yes"
mkdir -p /tmp/ninfer-syslibs

for round in 1 2 3 4 5 6 7 8; do
  MISSING=$(ssh $SSHO $DGX2 "cd ~/ninfer-port && LD_LIBRARY_PATH=lib:syslibs ldd apps/ninfer-serve apps/ninfer 2>/dev/null | grep 'not found' | awk '{print \$1}' | sort -u")
  COUNT=$(printf '%s\n' "$MISSING" | grep -c . || true)
  echo "round $round: missing=$COUNT"
  if [ "$COUNT" = "0" ]; then break; fi
  GOT=0
  for lib in $MISSING; do
    P=$(ldconfig -p | grep -F "$lib " | head -1 | awk '{print $NF}')
    if [ -n "$P" ] && [ -f "$P" ]; then
      cp -L "$P" /tmp/ninfer-syslibs/ && GOT=$((GOT+1))
    else
      echo "MISS-ON-DGX1: $lib"
    fi
  done
  if [ "$GOT" = "0" ]; then echo "no progress this round — stopping"; break; fi
  rsync -a /tmp/ninfer-syslibs/ $DGX2:~/ninfer-port/syslibs/
done

echo "== final check on dgx-2 =="
ssh $SSHO $DGX2 "cd ~/ninfer-port && echo still-missing: \$(LD_LIBRARY_PATH=lib:syslibs ldd apps/ninfer-serve 2>/dev/null | grep -c 'not found'); echo '== ninfer-serve --help =='; LD_LIBRARY_PATH=lib:syslibs ./apps/ninfer-serve --help 2>&1 | head -14; echo '== ninfer --help =='; LD_LIBRARY_PATH=lib:syslibs ./apps/ninfer --help 2>&1 | head -8"