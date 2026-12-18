#!/usr/bin/env python3
"""S2 — --idle-unload 30 semantics on the dgx-2 lab.

Requires the lab running WITH --idle-unload 30 (restart A).
A growing conversation with idle gaps 10s / 45s / 2s / 90s:
  t1 cold -> t2 @10s (expect hit, gap < 30) -> t3 @45s (MISS if idle-unload
  releases conversation KV at 30s) -> t4 @2s (expect hit again = re-back) ->
  t5 @90s (MISS again if 30s release is real).
Wall-time spikes would indicate model/slot unload instead of KV release.
Engine-log unload/elastic events are tailed after each gap.

Runs ON dgx-2. Results: stdout + ~/basalt-lab/s2-results.json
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


def req(msgs, tag, max_tokens=8):
    conn = http.client.HTTPConnection(HOST, PORT, timeout=300)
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
    print("%-26s prompt=%s cached=%s ratio=%.3f wall=%.2fs" % (tag, p, c, ratio, wall), flush=True)
    return {"prompt": p, "cached": c, "ratio": round(ratio, 3), "wall": round(wall, 2)}


def engine_events(since_s):
    out = subprocess.run(
        "docker logs basalt-lab --since %ds 2>&1 | grep -iE \"elastic|unload|sleep|evict|idle\" | tail -4" % since_s,
        shell=True, capture_output=True, text=True).stdout
    return [l.strip()[:130] for l in out.splitlines() if l.strip()]


def main():
    rng = random.Random(20261223)
    sysdoc = "Lab retention context.\n\n" + make_prefix("s2-sys", 1500, rng)
    msgs = [{"role": "system", "content": sysdoc},
            {"role": "user", "content": make_prefix("s2-u", 1500, rng) + "\n\nReply ok only. Turn 1."}]
    turns = []

    turns.append({"gap": None, **req(msgs, "t1 cold")})
    for i, gap in enumerate((10, 45, 2, 90)):
        time.sleep(gap)
        ev = engine_events(gap + 5)
        if ev:
            print("engine events during/after %ds gap: %s" % (gap, ev), flush=True)
        msgs.append({"role": "assistant", "content": "ok"})
        msgs.append({"role": "user", "content": "Reply ok only. Turn %d (after %ds)." % (i + 2, gap)})
        r = req(msgs, "t%d after %ds" % (i + 2, gap))
        r["gap"] = gap
        r["engine_events"] = ev
        turns.append(r)

    t2, t3, t4, t5 = turns[1], turns[2], turns[3], turns[4]
    print("\n=== S2 VERDICT ===", flush=True)
    print("t2 @10s gap:  ratio=%.3f (expect hit)" % t2["ratio"], flush=True)
    print("t3 @45s gap:  ratio=%.3f wall=%.2fs" % (t3["ratio"], t3["wall"]), flush=True)
    print("t4 @2s after: ratio=%.3f" % t4["ratio"], flush=True)
    print("t5 @90s gap:  ratio=%.3f" % t5["ratio"], flush=True)
    if t3["ratio"] < 0.3 and t4["ratio"] > 0.9:
        print("idle-unload 30 RELEASES conversation KV after ~30s idle; resume re-prefills then re-caches.", flush=True)
    elif t3["ratio"] > 0.9:
        print("idle-unload 30 did NOT release conversation KV within 45s (semantics differ — model/slot level?).", flush=True)
    if t3["wall"] > 5 or t5["wall"] > 5:
        print("WARNING: wall-time spike — possible model/slot unload, not just KV release.", flush=True)

    with open(LABDIR + "/s2-results.json", "w") as f:
        json.dump({"turns": turns}, f, indent=1)
    print("saved " + LABDIR + "/s2-results.json", flush=True)


if __name__ == "__main__":
    main()