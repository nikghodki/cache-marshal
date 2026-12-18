#!/usr/bin/env python3
"""S1 — --session-headers semantics on the dgx-2 lab.

Requires the lab running WITH --session-headers X-Session (restart A).
Matrix (gaps <= 2s, under the idle-unload 30s setting):
  H1  X-Session: alpha, [user P+tailA]        -> cold baseline
  H2  X-Session: alpha, byte-identical repeat -> expect ~99% (E11 persists?)
  H3  X-Session: beta,  byte-identical content-> isolation test:
      miss => headers isolate sessions; hit => matching stays global
  H5  no header, identical content            -> headerless still matches held cells?
  H4  headered growing conversation (gamma)   -> sanity: continuation hits
Also samples /metrics to see whether requests record session identity.

Runs ON dgx-2. Results: stdout + ~/basalt-lab/s1-results.json
"""
import http.client
import json
import random
import subprocess
import time

HOST, PORT = "127.0.0.1", 8300
MODEL = "qwen4-nvfp4-lab"
LABDIR = "/home/nikghodki-dgx-2/basalt-lab"

WORDS = (
    "time year people world life way thing man woman child program system data network "
    "service server client request response cache memory disk processor kernel thread "
    "process file directory folder path name number value key token model layer weight "
    "vector matrix tensor batch stream queue stack heap table index query result error "
    "log trace metric gauge counter alert policy rule action event state change commit "
    "branch merge release version build test deploy monitor dashboard report summary "
    "morning evening winter summer spring autumn holiday gift present family friend "
    "street road city river mountain ocean forest field garden house room door window "
    "book page word sentence question answer story poem song music art color light "
    "sound voice silence motion stillness energy force power balance order chaos"
).split()

with open(LABDIR + "/api_key") as f:
    KEY = f.read().strip()


def make_prefix(tag, n_words, rng):
    parts = ["[doc %s :: begin %06x]" % (tag, rng.getrandbits(24))]
    for j in range(n_words // 20):
        parts.append("%s.%d: %s" % (tag, j, " ".join(rng.choice(WORDS) for _ in range(20))))
    parts.append("[doc %s :: end %06x]" % (tag, rng.getrandbits(24)))
    return "\n".join(parts)


def req(msgs, tag, headers=None, max_tokens=8):
    conn = http.client.HTTPConnection(HOST, PORT, timeout=300)
    body = json.dumps({"model": MODEL, "messages": msgs,
                       "max_tokens": max_tokens, "temperature": 0})
    h = {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"}
    if headers:
        h.update(headers)
    t0 = time.perf_counter()
    conn.request("POST", "/v1/chat/completions", body=body, headers=h)
    resp = conn.getresponse()
    data = json.loads(resp.read())
    wall = time.perf_counter() - t0
    conn.close()
    u = data.get("usage") or {}
    p = u.get("prompt_tokens")
    c = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    ratio = (c / p) if (p and c is not None) else -1
    print("%-34s prompt=%s cached=%s ratio=%.3f wall=%.2fs" % (tag, p, c, ratio, wall), flush=True)
    return {"prompt": p, "cached": c, "ratio": round(ratio, 3), "wall": round(wall, 2)}


def main():
    rng = random.Random(20261222)
    prefix = make_prefix("s1-main", 3000, rng)
    results = {}
    ha = {"X-Session": "alpha"}
    hb = {"X-Session": "beta"}

    m1 = [{"role": "user", "content": prefix + "\n\nReply ok only. tail-A."}]
    results["H1"] = req(m1, "H1 alpha cold", ha)
    time.sleep(2)
    results["H2"] = req(json.loads(json.dumps(m1)), "H2 alpha identical", ha)
    time.sleep(2)
    results["H3"] = req(json.loads(json.dumps(m1)), "H3 beta identical-content", hb)
    time.sleep(2)
    results["H5"] = req(json.loads(json.dumps(m1)), "H5 no-header identical", None)

    print("--- H4: headered growing conversation (gamma) ---", flush=True)
    sysg = "Shared gamma context.\n\n" + make_prefix("s1-gamma-sys", 1500, rng)
    g = [{"role": "system", "content": sysg},
         {"role": "user", "content": make_prefix("s1-g-u", 800, rng) + "\n\nReply ok only. Turn 1."}]
    results["H4a"] = req(g, "H4a gamma t1 cold", ha)
    g2 = json.loads(json.dumps(g))
    g2.append({"role": "assistant", "content": "ok"})
    g2.append({"role": "user", "content": "Reply ok only. Turn 2."})
    results["H4b"] = req(g2, "H4b gamma t2 cont", ha)

    out = subprocess.run(
        "curl -s -m 5 -H \"Authorization: Bearer %s\" http://127.0.0.1:8300/metrics" % KEY,
        shell=True, capture_output=True, text=True).stdout
    try:
        d = json.loads(out)
        sample = [{k: r.get(k) for k in ("id", "path", "slot", "prompt_tokens", "reused")}
                  for r in d.get("requests", [])[:3]]
        results["metrics_sample"] = sample
        print("metrics request sample:", json.dumps(sample), flush=True)
        engine = d.get("engine", {})
        results["engine_session_keys"] = {k: v for k, v in engine.items()
                                          if "session" in k.lower() or "header" in k.lower()}
        print("engine session-related keys:", results["engine_session_keys"], flush=True)
    except Exception as e:
        print("metrics parse failed:", e, flush=True)

    print("\n=== S1 VERDICT ===", flush=True)
    h2, h3, h5 = results["H2"]["ratio"], results["H3"]["ratio"], results["H5"]["ratio"]
    if h2 > 0.9 and h3 < 0.5:
        print("Headers ISOLATE: identical content misses across X-Session values.", flush=True)
    elif h2 > 0.9 and h3 > 0.9:
        print("Headers do NOT isolate: matching stays global across sessions.", flush=True)
    else:
        print("Unexpected H2/H3 pattern — inspect raw numbers.", flush=True)
    if h5 > 0.9:
        print("Headerless requests still match held cells (headers annotate, not gate).", flush=True)
    elif h5 >= 0:
        print("Headerless identical request MISSED -> headers may gate matching.", flush=True)
    if results["H4b"]["ratio"] > 0.9:
        print("Headered continuation works (sanity OK).", flush=True)

    with open(LABDIR + "/s1-results.json", "w") as f:
        json.dump(results, f, indent=1)
    print("saved " + LABDIR + "/s1-results.json", flush=True)


if __name__ == "__main__":
    main()