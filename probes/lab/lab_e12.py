#!/usr/bin/env python3
"""E12 — KV memory footprint + warming-keeper economics on the dgx-2 lab.

E12a: MemAvailable delta while a ~50K-token conversation is held
      -> MiB per 1K prompt tokens (unified-memory ground truth, host /proc/meminfo).
E12b: retention/release timing after completion (samples at +0/+30/+90/+150s).
E12c: minimal warming keeper (system message only): does a NEW conversation
      still hit it at +30s and +150s idle? Keeper memory cost vs the savings.

Runs ON dgx-2 against 127.0.0.1:8300 (basalt-lab).
Results: stdout + /home/nikghodki-dgx-2/basalt-lab/e12-results.json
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


def memavail_gib():
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1048576.0
    raise RuntimeError("MemAvailable not found")


def make_prefix(tag, n_words, rng):
    parts = ["[doc %s :: begin %06x]" % (tag, rng.getrandbits(24))]
    for j in range(n_words // 20):
        parts.append("%s.%d: %s" % (tag, j, " ".join(rng.choice(WORDS) for _ in range(20))))
    parts.append("[doc %s :: end %06x]" % (tag, rng.getrandbits(24)))
    return "\n".join(parts)


def send_msgs(msgs, max_tokens=8, timeout=600):
    conn = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    body = json.dumps({"model": MODEL, "messages": msgs,
                       "max_tokens": max_tokens, "temperature": 0})
    t0 = time.perf_counter()
    conn.request("POST", "/v1/chat/completions", body=body,
                 headers={"Authorization": "Bearer " + KEY,
                          "Content-Type": "application/json"})
    resp = conn.getresponse()
    data = json.loads(resp.read())
    wall = time.perf_counter() - t0
    conn.close()
    u = data.get("usage") or {}
    p = u.get("prompt_tokens")
    c = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    return {"prompt": p, "cached": c, "wall": round(wall, 2)}


def elastic_tail(n=8, since="600s"):
    out = subprocess.run("docker logs basalt-lab --since %s 2>&1" % since,
                         shell=True, capture_output=True, text=True).stdout
    return [l.strip()[:140] for l in out.splitlines() if "elastic KV" in l][-n:]


def main():
    rng = random.Random(20261221)
    results = {}

    print("=== E12a/b: ~50K-token conversation footprint + release timing ===", flush=True)
    base = memavail_gib()
    print("baseline MemAvailable: %.3f GiB" % base, flush=True)
    print("elastic KV before:", elastic_tail(3), flush=True)
    big = make_prefix("e12-big", 28500, rng)
    msgs = [{"role": "user", "content": big + "\n\nReply ok only. E12 big."}]
    r = send_msgs(msgs)
    held = memavail_gib()
    print("big conv: prompt=%s cached=%s wall=%.1fs" % (r["prompt"], r["cached"], r["wall"]), flush=True)
    print("held right after: %.3f GiB (delta %.0f MiB)" % (held, (base - held) * 1024), flush=True)
    samples = {"t0": held}
    for wait in (30, 60, 60, 60):
        time.sleep(wait)
        samples["t+%ds" % wait] = round(memavail_gib(), 3)
        print("MemAvailable %s: %.3f GiB" % (list(samples)[-1], samples["t+%ds" % wait]), flush=True)
    pt = r["prompt"] or 1
    results["e12ab"] = {
        "base_gib": round(base, 3),
        "samples": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in samples.items()},
        "prompt_tokens": pt,
        "mib_per_1k_tok_held": round((base - held) * 1024 / (pt / 1000), 2),
        "elastic_tail": elastic_tail(12),
    }
    print("=> held KV approx %.0f MiB for %d tokens = %.2f MiB per 1K tokens"
          % ((base - held) * 1024, pt, (base - held) * 1024 / (pt / 1000)), flush=True)

    print("\n=== E12c: minimal warming-keeper economics ===", flush=True)
    sys_text = "Shared lab assistant context.\n\n" + make_prefix("e12-sys", 3000, rng)
    keeper = [{"role": "system", "content": sys_text},
              {"role": "user", "content": "Say warm. Keeper."}]
    kb = memavail_gib()
    rk = send_msgs(keeper)
    ka = memavail_gib()
    print("keeper: prompt=%s wall=%.1fs mem-delta=%.0f MiB"
          % (rk["prompt"], rk["wall"], (kb - ka) * 1024), flush=True)

    def probe_new(tag, wait_s):
        time.sleep(wait_s)
        m = [{"role": "system", "content": sys_text},
             {"role": "user", "content": "Reply ok only. New conv " + tag + "."}]
        rn = send_msgs(m)
        p, c = rn["prompt"], rn["cached"]
        ratio = (c / p) if (p and c is not None) else -1
        print("new conv %-4s after +%3ds idle: prompt=%s cached=%s ratio=%.3f wall=%.2fs"
              % (tag, wait_s, p, c, ratio, rn["wall"]), flush=True)
        return rn

    n30 = probe_new("t30", 30)
    n150 = probe_new("t150", 120)
    results["e12c"] = {
        "keeper": rk,
        "keeper_mem_mib": round((kb - ka) * 1024, 1),
        "new_t30": n30,
        "new_t150": n150,
    }

    print("\n=== VERDICT INPUTS ===", flush=True)
    print("KV footprint: %.2f MiB per 1K prompt tokens (held)"
          % results["e12ab"]["mib_per_1k_tok_held"], flush=True)
    print("Keeper (~%d tok) costs ~%.0f MiB; new-conv turn-1 hits: t30=%s t150=%s"
          % (rk["prompt"] or 0, results["e12c"]["keeper_mem_mib"],
             n30["cached"], n150["cached"]), flush=True)
    out = LABDIR + "/e12-results.json"
    with open(out, "w") as f:
        json.dump(results, f, indent=1)
    print("saved " + out, flush=True)


if __name__ == "__main__":
    main()