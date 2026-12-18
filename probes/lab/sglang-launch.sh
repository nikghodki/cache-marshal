#!/bin/bash
# sglang-launch.sh — run ON dgx-2 (via: ssh dgx1 'ssh dgx-2 "bash -s"' < thisfile)
# SGLang lab server on Qwen3-8B (safetensors already local on dgx-2).
# Image entrypoint is NVIDIA's nvidia_entrypoint.sh (CMD=null), so the server
# command is passed at runtime. HF offline env: model path is local; dgx-2
# egress is unreliable and we never want a hub probe to hang the boot.
set -e

if docker ps -a --format '{{.Names}}' | grep -q '^sglang-lab$'; then
  docker rm -f sglang-lab >/dev/null
  echo "removed stale sglang-lab"
fi

docker run -d --name sglang-lab --gpus all --ipc=host \
  -e HF_HUB_OFFLINE=1 -e TRANSFORMERS_OFFLINE=1 \
  -v /home/nikghodki-dgx-2/.cache/huggingface/hub:/hf:ro \
  -p 10.100.136.2:8900:8800 \
  lmsysorg/sglang:latest \
  python3 -m sglang.launch_server \
    --model-path /hf/models--Qwen--Qwen3-8B/snapshots/b968826d9c46dd6066d109eabc6255188de91218 \
    --served-model-name qwen3-8b-lab \
    --host 0.0.0.0 --port 8800 \
    --context-length 8192 \
    --mem-fraction-static 0.25 \
    --trust-remote-code

sleep 25
docker ps --filter name=sglang-lab --format '{{.Names}} {{.Status}}'
echo "== log tail =="
docker logs sglang-lab 2>&1 | tail -12 | cut -c1-165
echo SGLANG-LAUNCH-RETURNED