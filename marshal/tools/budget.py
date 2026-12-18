#!/usr/bin/env python3
"""Marshal tool: KV/memory budget check + recommendations.

Reads live metrics (metrics.py logic, inlined) and reports:
  - memory headroom (vram_free_mib) vs a floor (--min-free-gib, default 20)
  - fleet reuse economics (totals reused/prompt)
  - slot pressure (active slots vs capacity, queue depth)
  - plain-language recommendations (retire keeper, refresh keeper,
    sequence conversations, raise max_running ...)

Exit code 0 = OK, 1 = WARN/pressure. Stdlib only.
Env: MARSHAL_ENGINE.
"""
import argparse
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
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-free-gib", type=float, default=20.0)
    args = ap.parse_args()

    m = get("/metrics")
    health = get("/health")
    eng = m.get("engine", {})
    live = m.get("live", {})
    totals = m.get("totals", {})
    slots = live.get("slots") or {}

    vram_free_gib = (eng.get("vram_free_mib") or 0) / 1024.0
    prompt = totals.get("prompt") or 0
    reused = totals.get("reused") or 0
    reuse_pct = round(100.0 * reused / prompt, 1) if prompt else None
    active = slots.get("active") or 0
    capacity = slots.get("total") or eng.get("batch_slots") or 0
    queued = slots.get("queue_depth") or 0

    recs = []
    status = "OK"
    if not health.get("loaded"):
        status = "WARN"
        recs.append("engine not loaded/loaded=false — first request pays expert warm-up (~13s); schedule keepers around cold starts")
    if vram_free_gib < args.min_free_gib:
        status = "WARN"
        recs.append("memory headroom %.1f GiB below floor %.1f GiB — retire idle keepers/conversations; KV held ~9.4 MiB per 1K tokens" % (vram_free_gib, args.min_free_gib))
    if capacity and active >= capacity:
        status = "WARN"
        recs.append("slots saturated (%d/%d active, queue %d) — retention capacity ~ slot count; interleaving MORE conversations than slots causes LRU thrash (S3): sequence work or raise max-running" % (active, capacity, queued))
    if reuse_pct is not None and reuse_pct < 30 and prompt > 50000:
        recs.append("fleet reuse low (%.1f%%) — start/refresh a warming keeper so new conversations begin warm (E12c: 99.6%% turn-1 hits for ~45 MiB)" % reuse_pct)

    out = {
        "status": status,
        "vram_free_gib": round(vram_free_gib, 1),
        "floor_gib": args.min_free_gib,
        "slots": {"active": active, "capacity": capacity, "queued": queued},
        "reuse_pct": reuse_pct,
        "recommendations": recs or ["no action needed — headroom, slots, and reuse all healthy"],
    }
    print(json.dumps(out, indent=1))
    raise SystemExit(0 if status == "OK" else 1)


if __name__ == "__main__":
    main()