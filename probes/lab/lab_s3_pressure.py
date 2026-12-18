#!/usr/bin/env python3
"""S3 — retention under prod-like pressure (restart B: --max-running 2).

The prod D1 mystery: an identical-message replay ~15s later got 0c on prod
(173K holder + max_running=2 + MXFP8 + gateway path), while the idle lab
(E11, 8 slots) hit 0.999 at 2s. Which factor drives it?

This script (lab, max_running=2, direct, NVFP4):
  P1  holder conversation ~100K tokens (single big turn)
  P2  E11-style identical one-shot pair: cold -> +2s identical -> +15s identical
      -> +2s identical  (15s = the D1 delay)
  P3  growing conversation, 4 turns (continuation under pressure)
  P4  one-shot pair interleaved with 3 other conversations doing turns

Compare vs E11 baseline (idle lab, 8 slots: identical pair hit 0.999 @2s).

Runs ON dgx-2. Results: stdout + ~/basalt-lab/s3-results.json
"""
import http.client
import json
import random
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


def req(msgs, tag, max_tokens=8, timeout=900):
    conn = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    body = json.dumps({"model": MODEL, "messages": msgs,
                       "max_tokens": max_tokens, "temperature": 0})
    t0 = time.perf_counter()
    conn.request("POST", "/v1/chat/completions", body=body,
                 headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    resp = conn.getresponse()
    data = json.loads(resp.read())
    wall = time.perf_counter() - t0
    conn.close()
    u = data.get("usage") or {}
    p = u.get("prompt_tokens")
    c = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    ratio = (c / p) if (p and c is not None) else -1
    print("%-30s prompt=%s cached=%s ratio=%.3f wall=%.2fs" % (tag, p, c, ratio, wall), flush=True)
    return {"prompt": p, "cached": c, "ratio": round(ratio, 3), "wall": round(wall, 2)}


def main():
    rng = random.Random(20261224)
    results = {}

    print("=== P1: ~100K-token holder (max_running=2 lab) ===", flush=True)
    hog = make_prefix("s3-hog", 65700, rng)
    results["P1_hog"] = req([{"role": "user", "content": hog + "\n\nReply ok only. Holder."}],
                            "P1 holder ~100K", timeout=900)

    print("\n=== P2: identical one-shot pair under holder (D1 delay = 15s) ===", flush=True)
    prefix = make_prefix("s3-pair", 3000, rng)
    m = [{"role": "user", "content": prefix + "\n\nReply ok only. Identical tail."}]
    results["P2_cold"] = req(m, "P2 cold")
    time.sleep(2)
    results["P2_rep2s"] = req(json.loads(json.dumps(m)), "P2 identical +2s")
    time.sleep(13)
    results["P2_rep15s"] = req(json.loads(json.dumps(m)), "P2 identical +15s (D1)")
    time.sleep(2)
    results["P2_rep17s"] = req(json.loads(json.dumps(m)), "P2 identical +17s")

    print("\n=== P3: growing conversation under pressure ===", flush=True)
    sysdoc = "Pressure context.\n\n" + make_prefix("s3-sys", 1500, rng)
    g = [{"role": "system", "content": sysdoc},
         {"role": "user", "content": make_prefix("s3-g-u", 800, rng) + "\n\nReply ok only. Turn 1."}]
    results["P3_t1"] = req(g, "P3 grow t1 cold")
    for t in range(2, 5):
        g.append({"role": "assistant", "content": "ok"})
        g.append({"role": "user", "content": "Reply ok only. Turn %d." % t})
        results["P3_t%d" % t] = req(json.loads(json.dumps(g)), "P3 grow t%d" % t)
        time.sleep(1)

    print("\n=== P4: one-shot pair interleaved with 3 other conversations ===", flush=True)
    others = []
    for i in range(3):
        sysi = "Interleaved context %d.\n\n" % i + make_prefix("s3-int-%d" % i, 1000, rng)
        others.append({"sys": sysi,
                       "msgs": [{"role": "system", "content": sysi},
                                {"role": "user", "content": make_prefix("s3-iu-%d" % i, 500, rng)
                                 + "\n\nReply ok only. Turn 1."}],
                       "results": []})
    for i, o in enumerate(others):
        o["results"].append(req(o["msgs"], "P4 other%d t1" % i))
    results["P2_pair_cold2"] = req(json.loads(json.dumps(m)), "P4 pair cold")
    time.sleep(2)
    for i, o in enumerate(others):
        mm = json.loads(json.dumps(o["msgs"]))
        mm.append({"role": "assistant", "content": "ok"})
        mm.append({"role": "user", "content": "Reply ok only. Turn 2."})
        o["results"].append(req(mm, "P4 other%d t2" % i))
    results["P2_pair_rep"] = req(json.loads(json.dumps(m)), "P4 pair identical after others")
    for i, o in enumerate(others):
        results["other%d" % i] = o["results"]

    print("\n=== S3 VERDICT (compare E11 baseline: identical pair hit 0.999 @2s, idle lab) ===", flush=True)
    print("pair @2s under holder+2slots:  ratio=%.3f" % results["P2_rep2s"]["ratio"], flush=True)
    print("pair @15s (D1 delay):          ratio=%.3f" % results["P2_rep15s"]["ratio"], flush=True)
    print("pair @17s:                     ratio=%.3f" % results["P2_rep17s"]["ratio"], flush=True)
    print("growing conv t2..t4:           %s" % [results["P3_t%d" % t]["ratio"] for t in (2, 3, 4)], flush=True)
    print("pair after interleaving:       ratio=%.3f" % results["P2_pair_rep"]["ratio"], flush=True)
    p2s = results["P2_rep2s"]["ratio"]
    if p2s > 0.9:
        print("VERDICT: identical one-shots STILL hit under holder+2 slots -> prod D1 miss was NOT "
              "slot/holder pressure alone (MXFP8? gateway path? longer delay?).", flush=True)
    else:
        print("VERDICT: pressure (holder + max_running=2) suppresses one-shot reuse -> prod D1 explained.", flush=True)

    with open(LABDIR + "/s3-results.json", "w") as f:
        json.dump(results, f, indent=1)
    print("saved " + LABDIR + "/s3-results.json", flush=True)


if __name__ == "__main__":
    main()