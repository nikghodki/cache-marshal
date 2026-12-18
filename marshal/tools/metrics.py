#!/usr/bin/env python3
"""Marshal tool: live engine metrics summary.

Polls GET /metrics + GET /health on the lab engine and prints a compact
JSON summary: engine state, slot activity, memory headroom, fleet-wide
reuse economics, and the last few per-request cache results.

Env: MARSHAL_ENGINE (default http://10.100.136.2:8300)
Key: marshal/lab_api_key (next to this script). Stdlib only.
"""
import json
import os
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("MARSHAL_ENGINE", "http://10.100.136.2:8300")


def api_key():
    with open(os.path.join(HERE, "lab_api_key")) as f:
        return f.read().strip()


def get(path):
    req = urllib.request.Request(BASE + path, headers={"Authorization": "Bearer " + api_key()})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def main():
    health = get("/health")
    m = get("/metrics")
    eng = m.get("engine", {})
    live = m.get("live", {})
    totals = m.get("totals", {})
    slots = live.get("slots") or {}
    prompt = totals.get("prompt") or 0
    reused = totals.get("reused") or 0
    out = {
        "engine": {
            "model": eng.get("model"),
            "status": health.get("status"),
            "loaded": health.get("loaded"),
            "max_context": eng.get("context"),
            "kv": eng.get("kv"),
            "batch_slots": eng.get("batch_slots"),
            "vram_free_mib": eng.get("vram_free_mib"),
            "arena_mib": eng.get("arena_mib"),
            "ram_experts_mib": eng.get("ram_experts_mib"),
            "expert_cache_mib": eng.get("expert_cache_mib"),
            "swap": eng.get("swap"),
        },
        "live": {
            "state": live.get("state"),
            "slots_active": slots.get("active"),
            "slots_total": slots.get("total"),
            "queue_depth": slots.get("queue_depth"),
        },
        "totals": {
            "requests": totals.get("requests"),
            "prompt_tokens": prompt,
            "reused_tokens": reused,
            "written_tokens": totals.get("written"),
            "reuse_pct": round(100.0 * reused / prompt, 1) if prompt else None,
        },
        "recent_requests": [
            {"id": r.get("id"), "prompt": r.get("prompt_tokens"), "reused": r.get("reused"),
             "ttft_s": r.get("ttft_s"), "slot": r.get("slot")}
            for r in (m.get("requests") or [])[:5]
        ],
    }
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()