#!/bin/bash
# ollama-setup.sh — run ON dgx-2 (via: ssh dgx1 'ssh dgx-2 "bash -s"' < thisfile)
# Launch ollama lab container, import the local Inkling GGUF via Modelfile
# (no registry pull — dgx-2 egress is unreliable), verify the API.
set -e

if ! docker ps -a --format '{{.Names}}' | grep -q '^ollama-lab$'; then
  docker run -d --name ollama-lab --gpus all \
    -v ollama-lab:/root/.ollama \
    -v /home/nikghodki-dgx-2/.cache/huggingface/hub:/hf:ro \
    -p 10.100.136.2:8800:11434 \
    ollama/ollama:latest
fi
sleep 8
docker ps --filter name=ollama-lab --format '{{.Names}} {{.Status}}'

echo "== write Modelfile =="
docker exec ollama-lab sh -c 'printf "FROM /hf/models--ggml-org--Inkling-2-Mini-GGUF/snapshots/e8a2cecf0e78914f07cc27b9be711a9b2c7561d9/Inkling-2-Mini-IQ4_NL.gguf\n" > /tmp/Modelfile && cat /tmp/Modelfile'

echo "== import model (copies 17GB into the volume) =="
docker exec ollama-lab ollama create inkling-lab -f /tmp/Modelfile 2>&1 | tail -3

echo "== list + API check =="
docker exec ollama-lab ollama list 2>&1 | head -3
curl -s -m 5 http://10.100.136.2:8800/api/tags | head -c 300
echo
echo OLLAMA-SETUP-DONE