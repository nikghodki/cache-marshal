#!/bin/sh
# Poll the dgx-2 lab instance until loaded, then run a smoke completion.
i=0
while [ $i -lt 54 ]; do
  code=$(curl -s -o /tmp/labhealth_body -w "%{http_code}" -m 5 http://127.0.0.1:8300/health 2>/dev/null)
  echo "try $i: http=$code $(head -c 100 /tmp/labhealth_body 2>/dev/null)"
  if [ "$code" = "200" ]; then
    echo "LOADED"
    break
  fi
  i=$((i+1))
  sleep 10
done
if [ "$code" != "200" ]; then
  echo "TIMEOUT — last container log lines:"
  docker logs basalt-lab 2>&1 | tail -6
  exit 1
fi
echo "== smoke completion =="
KEY=$(cat /home/nikghodki-dgx-2/basalt-lab/api_key)
curl -s -m 90 http://127.0.0.1:8300/v1/chat/completions \
  -H "Authorization: Bearer $KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"qwen4-nvfp4-lab","messages":[{"role":"user","content":"Reply ok only."}],"max_tokens":8}' | head -c 500
echo
echo "== totals file on host =="
ls -la /home/nikghodki-dgx-2/basalt-lab/ | grep -i total || echo "(no totals file yet)"