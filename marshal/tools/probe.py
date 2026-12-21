#!/usr/bin/env python3
"""Marshal tool: quick cache-evidence probes against any OpenAI-compatible engine.

Runs the headline cache behaviors as live measurements. Ground truth per
request: usage.prompt_tokens_details.cached_tokens when the engine reports it
(Basalt, NInfer, llama.cpp and Ollama do); when it doesn't (vLLM, SGLang),
the tool says so and falls back to cold-vs-warm wall time as a latency proxy.

Probes:
  pair         identical one-shot repeated after 2s
  continuation growing conversation, turn 2
  shared       fresh conversation sharing a system prefix held by a prior
               conversation (--quick skips this one)

Env:
  MARSHAL_ENGINE        base URL (default http://10.100.136.2:8300; trailing
                        /v1 tolerated)
  MARSHAL_MODEL         model override; else /health .model, else
                        /v1/models data[0].id
  MARSHAL_API_KEY_FILE  key file (default <tool dir>/lab_api_key; absent file
                        or empty = no Authorization header)
"""
import http.client
import json
import os
import random
import time
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("MARSHAL_ENGINE", "http://10.100.136.2:8300").rstrip("/")
if BASE.endswith("/v1"):
    BASE = BASE[:-3]
_u = urlsplit(BASE)
HOST = _u.hostname
PORT = _u.port or (443 if _u.scheme == "https" else 80)
SSL = _u.scheme == "https"

WORDS = (
    "time year people world life way thing man woman child program system data network "
    "service server client request response cache memory disk processor kernel thread "
    "process file directory folder path name number value key token model layer weight "
    "vector matrix tensor batch stream queue stack heap table index query result error "
    "log trace metric gauge counter alert policy rule action event state change commit "
    "branch merge release version build test deploy monitor dashboard report summary"
).split()


def api_key():
    p = os.environ.get("MARSHAL_API_KEY_FILE", os.path.join(HERE, "lab_api_key"))
    try:
        with open(p) as f:
            k = f.read().strip()
        return k or None
    except OSError:
        return None


def _request(method, path, body=None, timeout=120):
    conn_cls = http.client.HTTPSConnection if SSL else http.client.HTTPConnection
    conn = conn_cls(HOST, PORT, timeout=timeout)
    headers = {"Content-Type": "application/json"}
    k = api_key()
    if k:
        headers["Authorization"] = "Bearer " + k
    payload = json.dumps(body) if body is not None else None
    conn.request(method, path, body=payload, headers=headers)
    resp = conn.getresponse()
    data = json.loads(resp.read())
    conn.close()
    return data


def model_name():
    m = os.environ.get("MARSHAL_MODEL")
    if m:
        return m
    try:
        h = _request("GET", "/health", timeout=10)
        if h.get("model"):
            return h["model"]
    except Exception:
        pass
    try:
        v = _request("GET", "/v1/models", timeout=10)
        return v["data"][0]["id"]
    except Exception:
        raise SystemExit("cannot resolve model name; set MARSHAL_MODEL")


def make_prefix(tag, n_words, rng):
    parts = ["[doc %s :: begin %06x]" % (tag, rng.getrandbits(24))]
    for j in range(n_words // 20):
        parts.append("%s.%d: %s" % (tag, j, " ".join(rng.choice(WORDS) for _ in range(20))))
    parts.append("[doc %s :: end %06x]" % (tag, rng.getrandbits(24)))
    return "\n".join(parts)


def chat(msgs, model, max_tokens=8, timeout=180):
    body = {"model": model, "messages": msgs, "max_tokens": max_tokens, "temperature": 0}
    t0 = time.perf_counter()
    data = _request("POST", "/v1/chat/completions", body, timeout=timeout)
    wall = time.perf_counter() - t0
    u = data.get("usage") or {}
    p = u.get("prompt_tokens")
    det = u.get("prompt_tokens_details") or {}
    c = det.get("cached_tokens")
    return {"prompt": p, "cached": c, "wall": round(wall, 2),
            "ratio": round(c / p, 3) if (p and c is not None) else None}


def main():
    import sys
    quick = "--quick" in sys.argv
    model = model_name()
    rng = random.Random(int(time.time()) & 0xFFFFFFFF)
    out = {"engine": BASE, "model": model, "probes": {}}
    print("engine=%s model=%s" % (BASE, model), flush=True)

    print("== pair: identical one-shot after 2s ==", flush=True)
    prefix = make_prefix("probe-pair", 1500, rng)
    m1 = [{"role": "user", "content": prefix + "\n\nReply ok only. Identical tail."}]
    out["probes"]["pair_cold"] = chat(m1, model)
    time.sleep(2)
    out["probes"]["pair_identical_2s"] = chat(json.loads(json.dumps(m1)), model)

    print("== continuation: growing conversation turn 2 ==", flush=True)
    sysd = "Probe context.\n\n" + make_prefix("probe-sys", 800, rng)
    g = [{"role": "system", "content": sysd},
         {"role": "user", "content": make_prefix("probe-gu", 600, rng) + "\n\nReply ok only. Turn 1."}]
    out["probes"]["cont_t1"] = chat(g, model)
    g.append({"role": "assistant", "content": "ok"})
    g.append({"role": "user", "content": "Reply ok only. Turn 2."})
    out["probes"]["cont_t2"] = chat(g, model)

    if not quick:
        print("== shared: fresh conv sharing a held system prefix ==", flush=True)
        shared = "Shared marshal context.\n\n" + make_prefix("probe-shared", 1200, rng)
        holder = [{"role": "system", "content": shared},
                  {"role": "user", "content": "Reply ok only. Holder turn 1."}]
        out["probes"]["shared_holder"] = chat(holder, model)
        time.sleep(2)
        fresh = [{"role": "system", "content": shared},
                 {"role": "user", "content": "Reply ok only. Fresh turn 1."}]
        out["probes"]["shared_fresh_t1"] = chat(fresh, model)

    print("\n== SUMMARY ==", flush=True)
    reported = any(v["cached"] is not None for v in out["probes"].values())
    for k, v in out["probes"].items():
        r = "n/a" if v["ratio"] is None else "%.3f" % v["ratio"]
        print("%-20s prompt=%s cached=%s ratio=%s wall=%.2fs"
              % (k, v["prompt"], v["cached"], r, v["wall"]), flush=True)
    if not reported:
        print("NOTE: engine does not report cached_tokens — ratios unavailable;", flush=True)
        print("      compare wall times cold vs warm as a latency proxy.", flush=True)

    dest = os.path.join(HERE, "last_probe.json")
    with open(dest, "w") as f:
        json.dump(out, f, indent=1)
    print("saved " + dest, flush=True)


if __name__ == "__main__":
    main()
