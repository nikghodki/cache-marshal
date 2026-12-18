#!/usr/bin/env python3
"""E11 — message-granularity test for prefix-cache matching.

Hypothesis from E6/E7/E9: the engine matches COMPLETE messages
(boundary-aligned), not mid-message token prefixes.

  R1: [system S, user U+tailA]                -> cold baseline
  R2: [system S, user U+tailA] BYTE-IDENTICAL -> if cells retained and
      matching crosses conversations, R2 hits ~100%
  R3: [system S, user U+tailB] (same S, diff user tail,
      sent 2s after R2)                       -> if S-matching is
      cross-conversation against held cells, R3 hits ~size(S)

Runs ON dgx-2 against 127.0.0.1:8300 (basalt-lab).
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


def send(msgs, tag):
    conn = http.client.HTTPConnection(HOST, PORT, timeout=300)
    body = json.dumps({"model": MODEL, "messages": msgs, "max_tokens": 8, "temperature": 0})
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
    print("%-28s prompt=%s cached=%s ratio=%.3f wall=%.2fs" % (tag, p, c, r, wall), flush=True)
    return {"prompt": p, "cached": c, "ratio": round(r, 3), "wall": round(wall, 2)}


def main():
    rng = random.Random(20261220)
    sys_text = "Shared lab context document.\n\n" + make_prefix("e11-sys", 2000, rng)
    u_base = make_prefix("e11-u1", 800, rng)

    msgs_r1 = [
        {"role": "system", "content": sys_text},
        {"role": "user", "content": u_base + "\n\nReply ok only. tail-A."},
    ]
    msgs_r2 = json.loads(json.dumps(msgs_r1))  # byte-identical copy
    msgs_r3 = [
        {"role": "system", "content": sys_text},
        {"role": "user", "content": u_base + "\n\nReply ok only. tail-B-different."},
    ]

    print("=== E11: message-granularity matching ===", flush=True)
    r1 = send(msgs_r1, "R1 cold [S, U+tailA]")
    time.sleep(2)
    r2 = send(msgs_r2, "R2 IDENTICAL [S, U+tailA]")
    time.sleep(2)
    r3 = send(msgs_r3, "R3 same-S diff-tail")

    print("\n=== VERDICT ===", flush=True)
    if r2["ratio"] > 0.9:
        print("R2 identical one-shot HIT (%.3f) -> completed conversations retained;" % r2["ratio"], flush=True)
        print("mid-message sharing in E9 was the only gap -> matching is message-granular AND cross-conversation.", flush=True)
    elif r3["ratio"] > 0.4:
        print("R2 identical MISSED but R3 system-hit (%.3f) -> S retained across conversations;" % r3["ratio"], flush=True)
        print("one-shot full-prompt match failed -> retention or exact-message rule subtlety.", flush=True)
    else:
        print("Both missed -> completed one-shot conversations release cells quickly;", flush=True)
        print("E6 hit required an actively-continued holder (multi-turn).", flush=True)

    out = LABDIR + "/e11-results.json"
    with open(out, "w") as f:
        json.dump({"r1": r1, "r2": r2, "r3": r3}, f, indent=1)
    print("saved " + out, flush=True)


if __name__ == "__main__":
    main()