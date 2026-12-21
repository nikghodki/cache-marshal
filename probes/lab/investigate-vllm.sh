#!/bin/bash
# investigate-vllm.sh — run ON dgx-2 (via: ssh dgx1 'ssh dgx-2 "bash -s"' < thisfile)
# Maps the vLLM lab API surface: models list, metrics format (cache-related),
# usage shape incl. cached_tokens, and identical-prompt cross-request behavior.
E=http://10.100.136.2:8500

echo "== /v1/models =="
curl -s -m 5 $E/v1/models | head -c 400; echo

echo "== /metrics: cache-related lines =="
curl -s -m 8 $E/metrics | grep -iE "prefix|cache" | grep -v "^#" | head -14

echo "== /metrics: first 12 non-comment lines (format sample) =="
curl -s -m 8 $E/metrics | grep -v "^#" | head -12

echo "== completion usage shape + identical-prompt repeat =="
python3 - <<'PYEOF'
import json, time, urllib.request

def once(tag):
    body = {"model": "qwen3-8b-lab",
            "messages": [{"role": "user", "content": "Say ok only. Identical probe tail."}],
            "max_tokens": 4, "temperature": 0}
    req = urllib.request.Request("http://10.100.136.2:8500/v1/chat/completions",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    d = json.loads(urllib.request.urlopen(req, timeout=120).read())
    wall = time.perf_counter() - t0
    u = d.get("usage") or {}
    print(tag, "usage:", json.dumps(u), "wall=%.2f" % wall, flush=True)

once("run1")
time.sleep(2)
once("run2-identical")
PYEOF

echo "== prefix-caching log lines =="
docker logs vllm-lab 2>&1 | grep -iE "prefix cach|automatic prefix|kv cache" | head -4

echo "== /health =="
curl -s -m 5 $E/health | head -c 120; echo
echo INVESTIGATE-DONE
