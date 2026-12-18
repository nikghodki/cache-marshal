#!/bin/sh
# dgx-2 lab recon + prep for a dedicated Basalt experiment instance.
# Read-only recon + writes only under ~/basalt-lab. No containers started.
set -e
echo "== image defaults =="
docker inspect basalt:local | python3 -c "
import json, sys
d = json.load(sys.stdin)[0]['Config']
print('Entrypoint:', d.get('Entrypoint'))
print('Cmd:', d.get('Cmd'))
print('User:', d.get('User'))
print('Volumes:', d.get('Volumes'))
print('WorkingDir:', d.get('WorkingDir'))
"
echo "== port 8300 =="
if ss -tln | grep -q ':8300 '; then echo BUSY; else echo free; fi
echo "== docker runtimes =="
docker info 2>/dev/null | sed -n '/Runtimes/,+2p' | head -4
echo "== nvidia containers runtime present? =="
command -v nvidia-container-runtime >/dev/null 2>&1 && echo yes || echo "nvidia-container-runtime not on PATH (check docker info above)"
echo "== pack =="
ls -la /home/nikghodki-dgx-2/.cache/huggingface/basalt/ 2>/dev/null | head -5
echo "== prep lab dir =="
mkdir -p /home/nikghodki-dgx-2/basalt-lab
cd /home/nikghodki-dgx-2/basalt-lab
if [ ! -f api_key ]; then openssl rand -hex 24 > api_key; chmod 600 api_key; echo "key generated"; else echo "key exists"; fi
cat > config.json <<'CFG'
{
  "version": 2,
  "server": {"host": "0.0.0.0", "port": 8100, "health_loading": "503"},
  "engine": {"max-context": 131072, "kv": "int8", "max_running": 8, "spec": 6},
  "models": [{"model": "/root/.cache/huggingface/basalt/Qwen4-35B-A3B-NVFP4.basalt", "alias": "qwen4-nvfp4-lab", "max_running": 8}]
}
CFG
python3 -m json.tool config.json > /dev/null && echo "config json valid"
ls -la