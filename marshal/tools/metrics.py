#!/usr/bin/env python3
"""Marshal tool: live engine metrics summary — engine-family aware (v3).

Auto-detects the family from the /metrics response body (strict prefixes):
  basalt  JSON metadata -> engine.vram_free_mib, totals.{prompt,reused,written},
          live.slots.{active,total,queue_depth}, recent per-request cache lines
  vllm    Prometheus, vllm: names -> kv_cache_usage_perc, prefix_cache
          {queries,hits}_total, prompt_tokens_by_source_total{source=...}
  ninfer  Prometheus, ninfer: names -> prompt_tokens_cached_total ("input
          tokens supplied by exact checkpoints"), context_pool_live_bytes
          {domain,kind}, engine_ready, + any cache/kv/context/token metric
  raw     anything else (incl. unknown Prometheus or 404) -> note + head

Env: MARSHAL_ENGINE (base URL, default http://10.100.136.2:8300; trailing /v1
     tolerated), MARSHAL_FAMILY (override: basalt|vllm|ninfer|raw),
     MARSHAL_API_KEY_FILE (absent file or empty = no auth header).
Stdlib only. Also imported by budget.py — keep side-effect-free on import.
"""
import json
import os
import urllib.request
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("MARSHAL_ENGINE", "http://10.100.136.2:8300").rstrip("/")
if BASE.endswith("/v1"):
    BASE = BASE[:-3]

NINFER_KEYWORDS = ("cache", "kv", "context", "token", "ready", "checkpoint")


def api_key():
    p = os.environ.get("MARSHAL_API_KEY_FILE", os.path.join(HERE, "lab_api_key"))
    try:
        with open(p) as f:
            k = f.read().strip()
        return k or None
    except OSError:
        return None


def fetch(path, timeout=15):
    u = urlsplit(BASE)
    scheme = u.scheme or "http"
    host_port = "%s:%s" % (u.hostname, u.port or (443 if scheme == "https" else 80))
    req = urllib.request.Request("%s://%s%s" % (scheme, host_port, path))
    k = api_key()
    if k:
        req.add_header("Authorization", "Bearer " + k)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def detect_family(body):
    forced = os.environ.get("MARSHAL_FAMILY", "").lower()
    if forced:
        return forced
    if b"ninfer:" in body:
        return "ninfer"
    if b"vllm:" in body:
        return "vllm"
    if body.lstrip()[:1] == b"{":
        return "basalt"
    if b"# HELP" in body:
        return "raw"  # unknown Prometheus dialect — don't guess
    return "raw"


def parse_basalt(txt):
    m = json.loads(txt)
    eng = m.get("engine", {})
    live = m.get("live", {})
    totals = m.get("totals", {})
    slots = live.get("slots") or {}
    prompt = totals.get("prompt") or 0
    reused = totals.get("reused", 0) or 0
    return {
        "family": "basalt",
        "engine": {
            "model": eng.get("model"),
            "max_context": eng.get("context"),
            "kv": eng.get("kv"),
            "batch_slots": eng.get("batch_slots"),
            "vram_free_mib": eng.get("vram_free_mib"),
            "arena_mib": eng.get("arena_mib"),
            "ram_experts_mib": eng.get("ram_experts_mib"),
            "swap": eng.get("swap"),
        },
        "live": {"state": live.get("state"), "slots_active": slots.get("active"),
                 "slots_total": slots.get("total"), "queue_depth": slots.get("queue_depth")},
        "totals": {"requests": totals.get("requests"), "prompt_tokens": prompt,
                   "reused_tokens": reused, "written_tokens": totals.get("written"),
                   "reuse_pct": round(100.0 * reused / prompt, 1) if prompt else None},
        "recent_requests": [
            {"id": r.get("id"), "prompt": r.get("prompt_tokens"), "reused": r.get("reused"),
             "ttft_s": r.get("ttft_s"), "slot": r.get("slot")}
            for r in (m.get("requests") or [])[:5]],
    }


def _prom_lines(txt):
    """Yield (name, labelstring, value) for every sample line."""
    for line in txt.splitlines():
        if not line or line.startswith("#"):
            continue
        name_labels, _, val_s = line.rpartition(" ")
        try:
            val = float(val_s)
        except ValueError:
            continue
        yield name_labels.split("{", 1)[0], name_labels, val


def parse_vllm(txt):
    kv_usage = None
    queries = 0.0
    hits = 0.0
    by_source = {}
    running = None
    waiting = None
    for name, nl, val in _prom_lines(txt):
        if name == "vllm:kv_cache_usage_perc":
            kv_usage = val
        elif name == "vllm:prefix_cache_queries_total":
            queries += val
        elif name == "vllm:prefix_cache_hits_total":
            hits += val
        elif name == "vllm:prompt_tokens_by_source_total":
            src = "other"
            if 'source="' in nl:
                src = nl.split('source="', 1)[1].split('"', 1)[0]
            by_source[src] = by_source.get(src, 0.0) + val
        elif name == "vllm:num_requests_running":
            running = (running or 0.0) + val
        elif name == "vllm:num_requests_waiting":
            waiting = (waiting or 0.0) + val
    total_src = sum(by_source.values())
    return {
        "family": "vllm",
        "kv_cache_usage_perc": kv_usage,
        "prefix_cache_queries_total": queries,
        "prefix_cache_hits_total": hits,
        "prefix_cache_hit_pct": round(100.0 * hits / queries, 1) if queries else None,
        "prompt_tokens_by_source": by_source,
        "local_cache_hit_pct": round(100.0 * by_source.get("local_cache_hit", 0.0) / total_src, 1) if total_src else None,
        "requests_running": running,
        "requests_waiting": waiting,
    }


def parse_ninfer(txt):
    cached = 0.0
    prompt_total = 0.0
    ready = None
    pool = {}
    others = {}
    for name, nl, val in _prom_lines(txt):
        if not name.startswith("ninfer:"):
            continue
        if name == "ninfer:prompt_tokens_cached_total":
            cached += val
        elif name == "ninfer:prompt_tokens_total":
            prompt_total += val
        elif name == "ninfer:engine_ready":
            ready = val
        elif name == "ninfer:context_pool_live_bytes":
            # keep domain/kind breakdown
            dom = kind = "?"
            if 'domain="' in nl:
                dom = nl.split('domain="', 1)[1].split('"', 1)[0]
            if 'kind="' in nl:
                kind = nl.split('kind="', 1)[1].split('"', 1)[0]
            pool["%s/%s" % (dom, kind)] = pool.get("%s/%s" % (dom, kind), 0.0) + val
        elif any(k in name for k in NINFER_KEYWORDS) and len(others) < 40:
            others[name + ("{" + nl.split("{", 1)[1] if "{" in nl else "")] = val
    out = {
        "family": "ninfer",
        "prompt_tokens_cached_total": cached,
        "prompt_tokens_total": prompt_total or None,
        "cache_hit_pct": round(100.0 * cached / prompt_total, 1) if prompt_total else None,
        "engine_ready": ready,
        "context_pool_live_bytes": pool,
    }
    if others:
        out["other_cache_metrics"] = others
    return out


def main():
    try:
        body = fetch("/metrics")
    except Exception as e:
        body = None
        err = "%s: %s" % (type(e).__name__, str(e)[:160])
    family = detect_family(body) if body is not None else "error"
    if family == "basalt" and body is not None:
        out = parse_basalt(body.decode())
    elif family == "vllm" and body is not None:
        out = parse_vllm(body.decode(errors="replace"))
    elif family == "ninfer" and body is not None:
        out = parse_ninfer(body.decode(errors="replace"))
    elif body is not None:
        out = {"family": "raw", "note": "unrecognized /metrics format",
               "head": body.decode(errors="replace")[:1500]}
    else:
        out = {"family": "error", "note": "metrics fetch failed", "error": err}
    try:
        out["health_raw"] = fetch("/health", timeout=8).decode(errors="replace")[:200]
    except Exception:
        out["health_raw"] = None
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
