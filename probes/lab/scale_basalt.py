#!/usr/bin/env python3
"""Basalt lab SCALE tests — do the README claims hold under scale? (v2: auth + fail-loud)

v2 fixes: lab engine requires an API key (401 otherwise); http.client does not
raise on 4xx, so v1 silently recorded errors as ratio=None. v2 sends the key
and RAISES on any non-200 — a broken run must be loud, never quiet data.

Modes
  concurrency  Ladder k=1,2,4,8,12,16 concurrent conversations (~2K-token
               system+user contexts). Concurrent turn-1 batch (threads), then
               concurrent turn-2 continuations. Reports batch walls (queueing
               signal), turn-2 hit ratios (min/median), hits>0.9 count.
               -> tests "retention capacity ~ max_running slots / LRU thrash"
               and finds the real boundary on the 8-slot lab engine.
  context      Ladder ~2K/8K/32K/64K-token single conversations: cold prefill
               wall + rate, turn-2 ratio, /metrics vram_free delta -> MiB/1K
               held. -> tests "9.4 MiB per 1K tokens" linearity + "hits hold
               at scale".
  retention    Single conversation, idle gaps 60/300/600/1200 s between
               continuation turns; ratio per gap. -> extends E4's 300 s
               boundary. (~37 min — run under nohup.)

Ground truth: usage.prompt_tokens_details.cached_tokens (Basalt reports it).
Run on dgx-1 (reaches the lab engine at 10.100.136.2:8300). Stdlib only.

NOTE: these tests flush the always-on keeper's cells (capacity pressure);
keeper-refresh automation should be paused during the run and re-enabled after.
"""
import argparse
import concurrent.futures as cf
import http.client
import json
import os
import random
import statistics
import time
import urllib.request

HOST, PORT = "10.100.136.2", 8300
MODEL = None   # resolved at runtime
API_KEY = None  # loaded at runtime

WORDS = (
    "time year people world life way thing man woman child program system data network "
    "service server client request response cache memory disk processor kernel thread "
    "process file directory folder path name number value key token model layer weight "
    "vector matrix tensor batch stream queue stack heap table index query result error "
    "log trace metric gauge counter alert policy rule action event state change commit "
    "branch merge release version build test deploy monitor dashboard report summary"
).split()


def load_key(path):
    global API_KEY
    try:
        with open(path) as f:
            API_KEY = f.read().strip() or None
    except OSError:
        API_KEY = None
    if not API_KEY:
        raise SystemExit("no API key at %s (engine has api_key=true) — "
                         "pass --key-file or set MARSHAL_API_KEY_FILE" % path)


def make_prefix(tag, n_words, rng):
    parts = ["[doc %s :: begin %06x]" % (tag, rng.getrandbits(24))]
    for j in range(n_words // 20):
        parts.append("%s.%d: %s" % (tag, j, " ".join(rng.choice(WORDS) for _ in range(20))))
    parts.append("[doc %s :: end %06x]" % (tag, rng.getrandbits(24)))
    return "\n".join(parts)


def _auth_headers():
    h = {"Content-Type": "application/json"}
    if API_KEY:
        h["Authorization"] = "Bearer " + API_KEY
    return h


def resolve_model():
    # /health needs no auth on Basalt and carries the model id
    try:
        with urllib.request.urlopen("http://%s:%d/health" % (HOST, PORT), timeout=10) as r:
            d = json.loads(r.read())
        if d.get("model"):
            return d["model"]
    except Exception:
        pass
    try:
        req = urllib.request.Request("http://%s:%d/v1/models" % (HOST, PORT),
                                     headers=_auth_headers())
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.loads(r.read())
        return d["data"][0]["id"]
    except Exception:
        return "qwen4-nvfp4-lab"


def chat(msgs, timeout=600):
    body = json.dumps({"model": MODEL, "messages": msgs,
                       "max_tokens": 4, "temperature": 0})
    conn = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    t0 = time.perf_counter()
    conn.request("POST", "/v1/chat/completions", body=body, headers=_auth_headers())
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    if resp.status != 200:
        raise RuntimeError("HTTP %s: %s" % (resp.status, raw[:200].decode(errors="replace")))
    d = json.loads(raw)
    u = d.get("usage") or {}
    p = u.get("prompt_tokens")
    c = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    ratio = round(c / p, 3) if (p and c is not None) else None
    return {"prompt": p, "cached": c, "ratio": ratio,
            "wall": round(time.perf_counter() - t0, 2)}


def _find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj and isinstance(obj[key], (int, float)):
            return obj[key]
        for v in obj.values():
            r = _find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_key(v, key)
            if r is not None:
                return r
    return None


def vram_free_mib():
    try:
        req = urllib.request.Request("http://%s:%d/metrics" % (HOST, PORT),
                                     headers=_auth_headers())
        with urllib.request.urlopen(req, timeout=10) as r:
            m = json.loads(r.read())
        v = _find_key(m, "vram_free_mib")
        return float(v) if v is not None else None
    except Exception:
        return None


def mode_concurrency(args, rng):
    results = []
    for k in args.ks:
        tag = "sc-k%d" % k
        prefixes = [make_prefix("%s-c%d" % (tag, i), args.ctx_words, rng) for i in range(k)]
        t1 = [[{"role": "system", "content": p},
               {"role": "user", "content": "Turn 1. Reply ok only."}] for p in prefixes]
        t0 = time.time()
        with cf.ThreadPoolExecutor(max_workers=k) as ex:
            r1 = list(ex.map(chat, t1))
        w1 = time.time() - t0
        time.sleep(1.0)
        t2 = [m + [{"role": "assistant", "content": "ok"},
                   {"role": "user", "content": "Turn 2. Reply ok only."}] for m in t1]
        t0 = time.time()
        with cf.ThreadPoolExecutor(max_workers=k) as ex:
            r2 = list(ex.map(chat, t2))
        w2 = time.time() - t0
        ratios = [x["ratio"] for x in r2 if x["ratio"] is not None]
        hits = sum(1 for x in r2 if x["ratio"] is not None and x["ratio"] > 0.9)
        row = {"k": k,
               "turn1_batch_s": round(w1, 1),
               "turn1_mean_wall_s": round(sum(x["wall"] for x in r1) / k, 2),
               "turn2_batch_s": round(w2, 1),
               "turn2_min_ratio": min(ratios) if ratios else None,
               "turn2_med_ratio": round(statistics.median(ratios), 3) if ratios else None,
               "hits_gt_90pct": hits, "of": k}
        results.append(row)
        print("k=%2d t1batch=%6.1fs t1mean=%5.2fs | t2batch=%6.1fs min=%s med=%s hits=%d/%d"
              % (k, w1, row["turn1_mean_wall_s"], w2, row["turn2_min_ratio"],
                 row["turn2_med_ratio"], hits, k), flush=True)
        time.sleep(2.0)
    return results


def mode_context(args, rng):
    results = []
    for words, label in ((1400, "~2K"), (5600, "~8K"), (22000, "~32K"), (44000, "~64K")):
        prefix = make_prefix("ctx%s" % label, words, rng)
        msgs = [{"role": "system", "content": prefix},
                {"role": "user", "content": "Turn 1. Reply ok only."}]
        v0 = vram_free_mib()
        r1 = chat(msgs)
        time.sleep(2.0)
        v1 = vram_free_mib()
        msgs2 = msgs + [{"role": "assistant", "content": "ok"},
                        {"role": "user", "content": "Turn 2. Reply ok only."}]
        r2 = chat(msgs2)
        delta = round(v0 - v1, 1) if (v0 is not None and v1 is not None) else None
        mib_per_1k = round(delta / (r1["prompt"] / 1000), 2) if (delta is not None and r1["prompt"]) else None
        row = {"label": label, "prompt_tokens": r1["prompt"],
               "cold_wall_s": r1["wall"],
               "prefill_tps": round(r1["prompt"] / r1["wall"]) if r1["wall"] else None,
               "turn2_ratio": r2["ratio"], "turn2_wall_s": r2["wall"],
               "vram_free_mib_before": v0, "vram_free_mib_after": v1,
               "vram_delta_mib": delta, "mib_per_1k_held": mib_per_1k}
        results.append(row)
        print("%s: prompt=%s cold=%.2fs (%s tps) turn2_ratio=%s | vram delta=%s MiB -> %s MiB/1K"
              % (label, r1["prompt"], r1["wall"], row["prefill_tps"], r2["ratio"],
                 delta, mib_per_1k), flush=True)
        time.sleep(3.0)
    return results


def mode_retention(args, rng):
    prefix = make_prefix("ret-scale", args.ret_words, rng)
    msgs = [{"role": "system", "content": prefix},
            {"role": "user", "content": "Turn 1. Reply ok only."}]
    results = []
    r = chat(msgs)
    results.append({"gap_s": 0, **r})
    print("base: ratio=%s wall=%.2f prompt=%s" % (r["ratio"], r["wall"], r["prompt"]), flush=True)
    for gap in args.gaps:
        time.sleep(gap)
        msgs = msgs + [{"role": "assistant", "content": "ok"},
                       {"role": "user", "content": "Turn after %ds. Reply ok only." % gap}]
        r = chat(msgs)
        results.append({"gap_s": gap, **r})
        print("gap %4ds -> ratio=%s wall=%.2f prompt=%s cached=%s"
              % (gap, r["ratio"], r["wall"], r["prompt"], r["cached"]), flush=True)
    return results


def main():
    global MODEL
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=("concurrency", "context", "retention"))
    ap.add_argument("--key-file",
                    default=os.environ.get("MARSHAL_API_KEY_FILE",
                                           os.path.expanduser("~/.openclaw/workspace-marshal/marshal/lab_api_key")))
    ap.add_argument("--ks", type=int, nargs="+", default=[1, 2, 4, 8, 12, 16])
    ap.add_argument("--ctx-words", type=int, default=1400)
    ap.add_argument("--ret-words", type=int, default=2200)
    ap.add_argument("--gaps", type=int, nargs="+", default=[60, 300, 600, 1200])
    ap.add_argument("--out")
    args = ap.parse_args()

    load_key(args.key_file)
    MODEL = resolve_model()
    print("model=%s engine=%s:%d mode=%s key=%s" %
          (MODEL, HOST, PORT, args.mode, "loaded" if API_KEY else "MISSING"), flush=True)
    rng = random.Random(20261218)

    if args.mode == "concurrency":
        results = mode_concurrency(args, rng)
    elif args.mode == "context":
        results = mode_context(args, rng)
    else:
        results = mode_retention(args, rng)

    out = args.out or "/tmp/scale-basalt-%s.json" % args.mode
    with open(out, "w") as f:
        json.dump({"mode": args.mode, "model": MODEL, "results": results}, f, indent=1)
    print("saved " + out, flush=True)


if __name__ == "__main__":
    main()
