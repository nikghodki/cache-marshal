#!/usr/bin/env python3
"""Marshal tool: KV/memory budget check — engine-family aware.

basalt: vram_free_mib vs --min-free-gib floor; slot saturation (on Basalt,
        retention capacity == slot count); fleet reuse% from totals.
vllm:   kv_cache_usage_perc vs --max-kv-usage (default 0.90); prefix-cache
        hit pct (zero queries => APC likely disabled -> WARN); waiting queue.
raw:    no budget logic; inspect `metrics.py` output manually.

Exit 0 = OK, 1 = WARN/pressure.
Env: MARSHAL_ENGINE, MARSHAL_FAMILY, MARSHAL_API_KEY_FILE. Stdlib only.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import metrics as M  # noqa: E402  (sibling module; side-effect-free on import)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-free-gib", type=float, default=20.0)
    ap.add_argument("--max-kv-usage", type=float, default=0.90)
    args = ap.parse_args()

    body = M.fetch("/metrics")
    family = M.detect_family(body)
    recs = []
    status = "OK"

    if family == "basalt":
        s = M.parse_basalt(body.decode())
        free = (s["engine"].get("vram_free_mib") or 0) / 1024.0
        if free < args.min_free_gib:
            status = "WARN"
            recs.append("headroom %.1f GiB below floor %.1f — retire idle keepers/conversations (Basalt holds ~9.4 MiB per 1K tokens)" % (free, args.min_free_gib))
        act, cap = s["live"].get("slots_active"), s["live"].get("slots_total")
        if act and cap and act >= cap:
            status = "WARN"
            recs.append("slots saturated %s/%s queued %s — on Basalt, interleaving more conversations than slots thrashes the cache; sequence work to <= slots" % (act, cap, s["live"].get("queue_depth")))
        rp = s["totals"].get("reuse_pct")
        if rp is not None and rp < 30 and (s["totals"].get("prompt_tokens") or 0) > 50000:
            recs.append("fleet reuse low (%.1f%%) — refresh or start the warming keeper" % rp)
        out = {"family": family, "status": status,
               "vram_free_gib": round(free, 1), "floor_gib": args.min_free_gib,
               "reuse_pct": rp, "slots": s["live"],
               "recommendations": recs or ["no action needed — headroom, slots, and reuse all healthy"]}

    elif family == "vllm":
        s = M.parse_prometheus(body.decode(errors="replace"))
        kv = s.get("kv_cache_usage_perc")
        if kv is not None and kv > args.max_kv_usage:
            status = "WARN"
            recs.append("KV cache usage %.1f%% above %.0f%% — reduce concurrency or context length" % (kv * 100, args.max_kv_usage * 100))
        q = s.get("prefix_cache_queries_total") or 0.0
        hp = s.get("prefix_cache_hit_pct")
        if q == 0.0:
            status = "WARN"
            recs.append("no prefix-cache queries recorded — automatic prefix caching may be DISABLED on this engine; verify serve flags before trusting cache behavior")
        elif hp is not None and hp < 20:
            recs.append("prefix-cache hit rate low (%.1f%%) — check the warming/shared-prefix pattern for this workload" % hp)
        wait = s.get("requests_waiting")
        if wait:
            recs.append("%d requests waiting — queue pressure" % wait)
        out = {"family": family, "status": status,
               "kv_cache_usage_perc": kv, "prefix_cache_hit_pct": hp,
               "prompt_tokens_by_source": s.get("prompt_tokens_by_source"),
               "running": s.get("requests_running"), "waiting": wait,
               "recommendations": recs or ["no action needed — KV usage and cache health within bounds"]}

    elif family == "ninfer":
        s = M.parse_ninfer(body.decode(errors="replace"))
        ready = s.get("engine_ready")
        if ready is not None and ready not in (1, 1.0):
            status = "WARN"
            recs.append("ninfer engine_ready=%s — engine not accepting work" % ready)
        hp = s.get("cache_hit_pct")
        if hp is not None and hp < 20:
            recs.append("checkpoint-reuse hit rate low (%.1f%%) — check prefix_reuse / checkpoint_interval config" % hp)
        out = {"family": "ninfer", "status": status,
               "prompt_tokens_cached_total": s.get("prompt_tokens_cached_total"),
               "cache_hit_pct": hp, "engine_ready": ready,
               "context_pool_live_bytes": s.get("context_pool_live_bytes"),
               "recommendations": recs or ["no action needed — checkpoint reuse healthy"]}

    else:
        out = {"family": "raw", "status": "OK",
               "recommendations": ["no budget logic for this engine family yet — inspect metrics.py output and set engine-specific floors"]}

    print(json.dumps(out, indent=1))
    raise SystemExit(0 if status == "OK" else 1)


if __name__ == "__main__":
    main()
