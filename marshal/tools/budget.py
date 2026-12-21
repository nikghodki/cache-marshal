#!/usr/bin/env python3
"""Marshal tool: KV/memory budget check — engine-family aware.

basalt: vram_free_mib vs --min-free-gib floor; slot pressure and reuse
        over a short watch window (--watch seconds, default 20; 0 = one
        sample). On Basalt, retention capacity == slot count, so WARN when
        peak demand (active + queued) exceeds the slots. One sample is not
        enough: under a 12-conversation load on 8 slots the engine showed
        1-6 active with 6-11 queued, never 8/8.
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
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import metrics as M  # noqa: E402  (sibling module; side-effect-free on import)


def watch_basalt(first, seconds, every=2.0):
    """Sample /metrics for `seconds`; return (last sample, window summary)."""
    def demand(s):
        return (s["live"].get("slots_active") or 0) + (s["live"].get("queue_depth") or 0)

    last = first
    peak_demand, peak_queue, samples = demand(first), first["live"].get("queue_depth") or 0, 1
    deadline = time.time() + seconds
    while time.time() < deadline:
        time.sleep(every)
        last = M.parse_basalt(M.fetch("/metrics").decode())
        peak_demand = max(peak_demand, demand(last))
        peak_queue = max(peak_queue, last["live"].get("queue_depth") or 0)
        samples += 1
    win = {"seconds": seconds, "samples": samples,
           "peak_demand": peak_demand, "peak_queue_depth": peak_queue}
    a, b = first["totals"], last["totals"]
    d_req = (b.get("requests") or 0) - (a.get("requests") or 0)
    d_prompt = (b.get("prompt_tokens") or 0) - (a.get("prompt_tokens") or 0)
    d_reused = (b.get("reused_tokens") or 0) - (a.get("reused_tokens") or 0)
    if d_req < 0 or d_prompt < 0:
        win["note"] = "engine counters went backwards during the window (restart?)"
    else:
        win.update({"requests": d_req, "prompt_tokens": d_prompt,
                    "reuse_pct": round(100.0 * d_reused / d_prompt, 1) if d_prompt else None})
    return last, win


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-free-gib", type=float, default=20.0)
    ap.add_argument("--max-kv-usage", type=float, default=0.90)
    ap.add_argument("--watch", type=float, default=20.0,
                    help="basalt: seconds to watch slots and reuse (0 = one sample)")
    ap.add_argument("--min-window-reuse", type=float, default=50.0,
                    help="basalt: reuse %% over the watch window below which it is reported")
    ap.add_argument("--min-window-tokens", type=int, default=5000,
                    help="basalt: prompt tokens needed in the window to judge its reuse")
    args = ap.parse_args()

    body = M.fetch("/metrics")
    family = M.detect_family(body)
    recs = []
    status = "OK"

    if family == "basalt":
        s = M.parse_basalt(body.decode())
        s, win = watch_basalt(s, args.watch)
        free = (s["engine"].get("vram_free_mib") or 0) / 1024.0
        if free < args.min_free_gib:
            status = "WARN"
            recs.append("headroom %.1f GiB below floor %.1f — retire idle keepers/conversations (Basalt holds ~9.4 MiB per 1K tokens)" % (free, args.min_free_gib))
        cap = s["live"].get("slots_total")
        wr = win.get("reuse_pct")
        judged = wr is not None and win.get("prompt_tokens", 0) >= args.min_window_tokens
        low = judged and wr < args.min_window_reuse
        if cap and win["peak_demand"] > cap:
            status = "WARN"
            msg = ("slot pressure: demand peaked at %d for %d slots (queue depth up to %d) — on Basalt, interleaving more conversations than slots thrashes the cache; sequence work to <= slots"
                   % (win["peak_demand"], cap, win["peak_queue_depth"]))
            if judged:
                msg += "; reuse over the %.0f s window was %.1f%% across %d requests / %d prompt tokens" % (
                    win["seconds"], wr, win["requests"], win["prompt_tokens"])
            recs.append(msg)
        elif cap and win["peak_demand"] == cap:
            recs.append("demand reached all %d slots — at capacity; one more interleaved conversation starts evicting" % cap)
        if low and status == "OK":
            recs.append("reuse over the %.0f s window was %.1f%% across %d requests / %d prompt tokens with no slot pressure — cold starts or one-shot traffic; check the warming keeper" % (
                win["seconds"], wr, win["requests"], win["prompt_tokens"]))
        rp = s["totals"].get("reuse_pct")
        if rp is not None and rp < 30 and (s["totals"].get("prompt_tokens") or 0) > 50000:
            recs.append("fleet reuse low (%.1f%%) — refresh or start the warming keeper" % rp)
        out = {"family": family, "status": status,
               "vram_free_gib": round(free, 1), "floor_gib": args.min_free_gib,
               "reuse_pct": rp, "slots": s["live"], "window": win,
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
