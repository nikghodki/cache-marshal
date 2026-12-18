#!/usr/bin/env python3
"""Marshal tool: quick cache-evidence probes against the lab engine.

Runs the three headline behaviors as live measurements (each prints ratios
from the engine's own cached_tokens counters — no narration, no estimation):

  pair        identical one-shot repeated after 2s   (expect ~0.999)
  continuation growing conversation, turn 2          (expect ~0.99+)
  shared      fresh conversation sharing a system prefix held by a
              prior conversation                     (expect high partial hit)

Usage: python3 probe.py [--quick]   (--quick skips the shared-prefix probe)
Env: MARSHAL_ENGINE. Stdlib only.
"""
import http.client
import json
import os
import random
import time

HERE = os.path.dirname(os.path.abspath(__file__))
HOST, PORT = "10.100.136.2", 8300

WORDS = (
    "time year people world life way thing man woman child program system data network "
    "service server client request response cache memory disk processor kernel thread "
    "process file directory folder path name number value key token model layer weight "
    "vector matrix tensor batch stream queue stack heap table index query result error "
    "log trace metric gauge counter alert policy rule action event state change commit "
    "branch merge release version build test deploy monitor dashboard report summary"
).split()


def api_key():
    with open(os.path.join(HERE, "lab_api_key")) as f:
        return f.read().strip()


def model_name():
    conn = http.client.HTTPConnection(HOST, PORT, timeout=10)
    conn.request("GET", "/health", headers={"Authorization": "Bearer " + api_key()})
    data = json.loads(conn.getresponse().read())
    conn.close()
    return data.get("model", "qwen4-nvfp4-lab")


def make_prefix(tag, n_words, rng):
    parts = ["[doc %s :: begin %06x]" % (tag, rng.getrandbits(24))]
    for j in range(n_words // 20):
        parts.append("%s.%d: %s" % (tag, j, " ".join(rng.choice(WORDS) for _ in range(20))))
    parts.append("[doc %s :: end %06x]" % (tag, rng.getrandbits(24)))
    return "\n".join(parts)


def send(msgs, max_tokens=8, timeout=120):
    conn = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    body = json.dumps({"model": model_name(), "messages": msgs,
                       "max_tokens": max_tokens, "temperature": 0})
    t0 = time.perf_counter()
    conn.request("POST", "/v1/chat/completions", body=body,
                 headers={"Authorization": "Bearer " + api_key(),
                          "Content-Type": "application/json"})
    data = json.loads(conn.getresponse().read())
    wall = time.perf_counter() - t0
    conn.close()
    u = data.get("usage") or {}
    p = u.get("prompt_tokens")
    c = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    return {"prompt": p, "cached": c, "wall": round(wall, 2),
            "ratio": round(c / p, 3) if (p and c is not None) else None}


def main():
    import sys
    quick = "--quick" in sys.argv
    rng = random.Random(int(time.time()) & 0xffffffff)
    out = {}

    print("== probe: identical one-shot pair ==", flush=True)
    prefix = make_prefix("probe-pair", 1500, rng)
    m1 = [{"role": "user", "content": prefix + "\n\nReply ok only. Identical tail."}]
    out["pair_cold"] = send(m1)
    time.sleep(2)
    out["pair_identical_2s"] = send(json.loads(json.dumps(m1)))

    print("== probe: continuation ==", flush=True)
    sysd = "Probe context.\n\n" + make_prefix("probe-sys", 800, rng)
    g = [{"role": "system", "content": sysd},
         {"role": "user", "content": make_prefix("probe-gu", 600, rng) + "\n\nReply ok only. Turn 1."}]
    out["cont_t1"] = send(g)
    g.append({"role": "assistant", "content": "ok"})
    g.append({"role": "user", "content": "Reply ok only. Turn 2."})
    out["cont_t2"] = send(g)

    if not quick:
        print("== probe: shared system prefix (fresh conversation) ==", flush=True)
        shared = "Shared marshal context.\n\n" + make_prefix("probe-shared", 1200, rng)
        holder = [{"role": "system", "content": shared},
                  {"role": "user", "content": "Reply ok only. Holder turn 1."}]
        out["shared_holder"] = send(holder)
        time.sleep(2)
        fresh = [{"role": "system", "content": shared},
                 {"role": "user", "content": "Reply ok only. Fresh turn 1."}]
        out["shared_fresh_t1"] = send(fresh)

    print("\n== SUMMARY ==", flush=True)
    summary = {k: {"ratio": v["ratio"], "prompt": v["prompt"], "cached": v["cached"], "wall_s": v["wall"]}
               for k, v in out.items()}
    print(json.dumps(summary, indent=1), flush=True)
    with open(os.path.join(HERE, "last_probe.json"), "w") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()