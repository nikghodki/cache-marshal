#!/usr/bin/env python3
"""E9/E10 — one-shot cross-conversation matching on the dgx-2 lab engine.

E9: identical ~8K-token prefix sent as two separate single-message
    conversations (2 s apart, fresh connections each). Does the second hit
    the first one's cells? (p1b on production said NO — 0c. E6 on the idle
    lab said cross-conversation matching works for system+user shapes.)
E10: same pair while a ~100K-token hog conversation holds cells — simulates
     production pool pressure (large holder + limited slots).

Ground truth: usage.prompt_tokens_details.cached_tokens + engine log pp=/c=.
Runs ON dgx-2 against 127.0.0.1:8300 (basalt-lab).
"""
import http.client
import json
import random
import re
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

PP_RE = re.compile(r"pp=(\d+)/(\d+)c")

with open(LABDIR + "/api_key") as f:
    KEY = f.read().strip()


def make_prefix(tag, n_words, rng):
    parts = ["[doc %s :: begin %06x]" % (tag, rng.getrandbits(24))]
    for j in range(n_words // 20):
        parts.append("%s.%d: %s" % (tag, j, " ".join(rng.choice(WORDS) for _ in range(20))))
    parts.append("[doc %s :: end %06x]" % (tag, rng.getrandbits(24)))
    return "\n".join(parts)


def one_shot(prefix, q, tag):
    conn = http.client.HTTPConnection(HOST, PORT, timeout=600)
    body = json.dumps({"model": MODEL,
                       "messages": [{"role": "user", "content": prefix + "\n\nReply ok only. " + q}],
                       "max_tokens": 8, "temperature": 0})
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
    r = (c / p) if (p and c is not None) else -1
    print("%-24s prompt=%s cached=%s ratio=%.3f wall=%.2fs" % (tag, p, c, r, wall), flush=True)
    return {"prompt": p, "cached": c, "ratio": round(r, 3), "wall": round(wall, 2)}


def engine_tail(n=6):
    out = subprocess.run("docker logs basalt-lab --since 60s 2>&1 | tail -30",
                         shell=True, capture_output=True, text=True).stdout
    lines = [l.strip() for l in out.splitlines() if "pp=" in l]
    return lines[-n:]


def pair(rng, tag, words=4500):
    prefix = make_prefix(tag, words, rng)
    time.sleep(1)
    r1 = one_shot(prefix, "Ref " + tag + "-A first.", tag + " R1-cold")
    time.sleep(2)
    r2 = one_shot(prefix, "Ref " + tag + "-B second.", tag + " R2-same-prefix")
    time.sleep(1)
    prefix2 = make_prefix(tag + "-alt", words, rng)
    r3 = one_shot(prefix2, "Ref " + tag + "-C control.", tag + " R3-different")
    time.sleep(8)
    r4 = one_shot(prefix, "Ref " + tag + "-B second again.", tag + " R4-retry-8s")
    print("engine lines:", flush=True)
    for l in engine_tail():
        print("  " + l[:115], flush=True)
    return {"R1": r1, "R2": r2, "R3": r3, "R4": r4}


def main():
    rng = random.Random(20261219)
    results = {}
    print("=== E9: one-shot pair on idle lab ===", flush=True)
    results["e9"] = pair(rng, "e9")

    print("\n=== E10: ~100K-token hog held, then repeat pair ===", flush=True)
    hog_prefix = make_prefix("e10-hog", 50000, rng)
    conn = http.client.HTTPConnection(HOST, PORT, timeout=900)
    body = json.dumps({"model": MODEL,
                       "messages": [{"role": "user",
                                     "content": hog_prefix + "\n\nReply ok only. Hog turn 1."}],
                       "max_tokens": 8, "temperature": 0})
    t0 = time.perf_counter()
    conn.request("POST", "/v1/chat/completions", body=body,
                 headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    resp = conn.getresponse()
    data = json.loads(resp.read())
    u = data.get("usage") or {}
    print("hog turn1: prompt=%s cached=%s wall=%.1fs"
          % (u.get("prompt_tokens"), (u.get("prompt_tokens_details") or {}).get("cached_tokens"),
             time.perf_counter() - t0), flush=True)
    conn.close()
    time.sleep(1)
    results["e10"] = pair(rng, "e10")

    print("\n=== VERDICT ===", flush=True)
    e9, e10 = results["e9"], results["e10"]
    print("E9  R2 same-prefix 2s later (idle lab):      ratio=%.3f" % e9["R2"]["ratio"], flush=True)
    print("E9  R3 different-prefix control:             ratio=%.3f" % e9["R3"]["ratio"], flush=True)
    print("E9  R4 retry after 8s:                       ratio=%.3f" % e9["R4"]["ratio"], flush=True)
    print("E10 R2 same-prefix with 100K hog held:       ratio=%.3f" % e10["R2"]["ratio"], flush=True)
    print("E10 R4 retry after 8s (with hog):            ratio=%.3f" % e10["R4"]["ratio"], flush=True)
    if e9["R2"]["ratio"] > 0.5 and e10["R2"]["ratio"] > 0.5:
        print("VERDICT: one-shots DO cross-match on lab even under hog pressure -> "
              "production 0c is prod-specific (slots/pool state), not shape.", flush=True)
    elif e9["R2"]["ratio"] > 0.5 and e10["R2"]["ratio"] < 0.5:
        print("VERDICT: large-holder pressure kills one-shot reuse -> production 0c "
              "explained by pool contention (173K holder + max_running=2).", flush=True)
    elif e9["R2"]["ratio"] < 0.5:
        print("VERDICT: one-shots do NOT cross-match even on idle lab -> shape/contention "
              "not the driver; E6 system+user shape matters (deeper dig needed).", flush=True)

    out = LABDIR + "/e9-e10-results.json"
    with open(out, "w") as f:
        json.dump(results, f, indent=1)
    print("saved " + out, flush=True)


if __name__ == "__main__":
    main()