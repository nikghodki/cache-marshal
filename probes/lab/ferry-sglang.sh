#!/bin/bash
# ferry-sglang.sh — runs ON dgx-1 (via: ssh dgx1 'nohup bash /tmp/ferry-sglang.sh ...'
# after scp). Two-stage and observable: save to a file (size checkable while
# streaming), then pipe to docker load on dgx-2. Markers in the log prove
# progress; the one-shot pipe version died silently once already.
set -x
echo SAVE-START $(date -u +%FT%TZ)
docker save lmsysorg/sglang:latest -o /tmp/sglang-lab.tar
echo SAVE-DONE $(stat -c%s /tmp/sglang-lab.tar) $(date -u +%FT%TZ)
ssh -o BatchMode=yes nikghodki-dgx-2@10.100.136.2 docker load < /tmp/sglang-lab.tar
echo LOAD-DONE $(date -u +%FT%TZ)
rm -f /tmp/sglang-lab.tar
echo FERRY-COMPLETE