#!/usr/bin/env python3
"""NInfer deep-dive: idle retention gaps + interleave eviction behavior.

Part 1 (retention): hold a conversation with a shared system prefix, then
probe with FRESH conversations sharing that prefix after idle gaps of
30s / 120s / 300s. Answers: does NInfer's checkpoint cache survive idleness?
(Compare Basalt E4: 0.994 at all gaps <= 300s.)

Part 2 (interleave): six distinct system-prefix conversations, one turn each
(round-robin), then re-hit conversation 1 two ways:
  a) continuation (its own history + new turn)
  b) fresh conversation sharing its system prefix
Answers: does interleaving evict earlier conversations' checkpoints?
(Compare Basalt S3: retention capacity == slot count, thrash past it.)

Runs anywhere that can reach the engine; here: dgx-1. ~10 min (gaps dominate).
Ground truth: usage.prompt_tokens_details.cached_tokens (NInfer reports it).
"""
import http.client
import json
import random
import time

HOST, PORT = "10.100.136.2", 8600
MODEL = "qwen4-35b-a3b"

WORDS = (
    "time year people world life way thing man woman child program system data network "
    "service server client request response cache memory disk processor kernel thread "
    "process file directory folder path name number value key token model layer weight "
    "vector matrix tensor batch stream queue stack heap table index query result error "
    "log trace metric gauge counter alert policy rule action event state change commit "
    "branch merge release version build test deploy monitor dashboard report summary"
).split()


def make_prefix(tag, n_words, rng):
    parts = ["[doc %s :: begin %06x]" % (tag, rng.getrandbits(24))]
    for j in range(n_words // 20):
        parts.append("%s.%d: %s" % (tag, j, " ".join(rng.choice(WORDS) for _ in range(20))))
    parts.append("[doc %s :: end %06x]" % (tag, rng.getrandbits(24)))
    return "\n".join(parts)


def chat(msgs):
    body = json.dumps({"model": MODEL, "messages": msgs,
                       "max_tokens": 4, "temperature": 0})
    conn = http.client.HTTPConnection(HOST, PORT, timeout=120)
    t0 = time.perf_counter()
    conn.request("POST", "/v1/chat/completions", body=body,
                 headers={"Content-Type": "application/json"})
    d = json.loads(conn.getresponse().read())
    conn.close()
    u = d.get("usage") or {}
    p = u.get("prompt_tokens")
    c = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    ratio = round(c / p, 3) if (p and c is not None) else None
    return p, c, ratio, round(time.perf_counter() - t0, 2)


def show(tag, r):
    print("%-22s prompt=%s cached=%s ratio=%s wall=%.2fs"
          % (tag, r[0], r[1], r[2], r[3]), flush=True)


def main():
    rng = random.Random(20261218)
    out = {"retention": [], "interleave": []}

    print("== part 1: idle retention (fresh convos sharing one prefix) ==", flush=True)
    prefix = make_prefix("ret-test", 1500, rng)
    base = [{"role": "system", "content": prefix},
            {"role": "user", "content": "Reply ok only. Base turn."}]
    base_r = chat(base)
    show("base", base_r)
    out["retention"].append({"gap_s": 0, "prompt": base_r[0], "cached": base_r[1],
                             "ratio": base_r[2], "wall": base_r[3]})
    for gap in (30, 120, 300):
        time.sleep(gap)
        fresh = [{"role": "system", "content": prefix},
                 {"role": "user", "content": "Reply ok only. After %ds idle." % gap}]
        r = chat(fresh)
        show("gap %ds" % gap, r)
        out["retention"].append({"gap_s": gap, "prompt": r[0], "cached": r[1],
                                 "ratio": r[2], "wall": r[3]})

    print("== part 2: interleave 6 prefixes, then re-hit #1 ==", flush=True)
    prefixes = [make_prefix("il-%d" % i, 1200, rng) for i in range(6)]
    h1 = [{"role": "system", "content": prefixes[0]},
          {"role": "user", "content": "Reply ok only. IL-1 base."}]
    show("il-1 base", chat(h1))
    for i in range(1, 6):
        m = [{"role": "system", "content": prefixes[i]},
             {"role": "user", "content": "Reply ok only. IL-%d." % (i + 1)}]
        show("il-%d" % (i + 1), chat(m))
    cont = h1 + [{"role": "assistant", "content": "ok"},
                 {"role": "user", "content": "Reply ok only. IL-1 continuation."}]
    r = chat(cont)
    show("rehit il-1 cont", r)
    out["interleave"].append({"kind": "continuation", "prompt": r[0],
                              "cached": r[1], "ratio": r[2], "wall": r[3]})
    fresh = [{"role": "system", "content": prefixes[0]},
             {"role": "user", "content": "Reply ok only. IL-1 fresh after interleave."}]
    r = chat(fresh)
    show("rehit il-1 fresh", r)
    out["interleave"].append({"kind": "fresh-shared-prefix", "prompt": r[0],
                              "cached": r[1], "ratio": r[2], "wall": r[3]})

    with open("/home/nikghodki-dgx/ninfer-retention-results.json", "w") as f:
        json.dump(out, f, indent=1)
    print("saved /home/nikghodki-dgx/ninfer-retention-results.json", flush=True)
    print("DEEPDIVE-DONE", flush=True)


if __name__ == "__main__":
    main()