#!/usr/bin/env python3
"""dgx-2 Basalt lab — KV cache behavior battery (experiment program for the
'can OpenClaw understand + optimize the cache' exploration).

E2 contention: K interleaved growing-history conversations, distinct prefixes.
E4 retention: one conversation, idle gaps 10s/60s/300s between turns.
E6 shared prefix: two conversations sharing a long system prefix; does the
   second conversation get a partial hit on its first turn?
E7 fork: exact copy of a held conversation's messages + one extra turn; does
   the fork inherit the parent's cached cells?
E8 compaction: replace history with a summary (context-compaction pattern);
   cost of the break, then whether reuse re-establishes.

Ground truth: usage.prompt_tokens_details.cached_tokens from each response,
cross-checked against engine-log pp=<prompt>/<cached>c lines.

Runs ON dgx-2 against 127.0.0.1:8300 (basalt-lab).
Results: stdout (live), /home/nikghodki-dgx-2/basalt-lab/battery-results.json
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


def make_prefix(tag, n_words, rng):
    parts = ["[doc %s :: begin %06x]" % (tag, rng.getrandbits(24))]
    for j in range(n_words // 20):
        parts.append("%s.%d: %s" % (tag, j, " ".join(rng.choice(WORDS) for _ in range(20))))
    parts.append("[doc %s :: end %06x]" % (tag, rng.getrandbits(24)))
    return "\n".join(parts)


with open(LABDIR + "/api_key") as f:
    KEY = f.read().strip()


class Conv:
    """One conversation on its own keep-alive connection, growing history."""

    def __init__(self, name, msgs=None):
        self.name = name
        self.conn = http.client.HTTPConnection(HOST, PORT, timeout=300)
        self.msgs = list(msgs or [])
        self.hist = []

    def send(self, max_tokens=16):
        body = json.dumps({"model": MODEL, "messages": self.msgs,
                           "max_tokens": max_tokens, "temperature": 0})
        t0 = time.perf_counter()
        self.conn.request("POST", "/v1/chat/completions", body=body,
                          headers={"Authorization": "Bearer " + KEY,
                                   "Content-Type": "application/json"})
        resp = self.conn.getresponse()
        data = json.loads(resp.read())
        wall = time.perf_counter() - t0
        usage = data.get("usage") or {}
        prompt = usage.get("prompt_tokens")
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
        content = ""
        try:
            content = data["choices"][0]["message"].get("content") or ""
        except Exception:
            pass
        self.msgs.append({"role": "assistant", "content": content if content else "ok"})
        self.hist.append({"prompt": prompt, "cached": cached, "wall": round(wall, 2)})
        return prompt, cached, wall

    def ask(self, question, max_tokens=16):
        self.msgs.append({"role": "user", "content": question})
        return self.send(max_tokens)

    def ratios(self):
        out = []
        for h in self.hist:
            p, c = h["prompt"], h["cached"]
            out.append(round(c / p, 3) if (p and c is not None) else None)
        return out

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass


def engine_last(lo=3000, hi=60000, since="8s"):
    out = subprocess.run("docker logs basalt-lab --since %s 2>&1" % since,
                         shell=True, capture_output=True, text=True).stdout
    hits = []
    for line in out.splitlines():
        m = PP_RE.search(line)
        if m and lo <= int(m.group(1)) <= hi:
            hits.append(line.strip())
    return hits[-1] if hits else None


def seed_msgs(rng, tag, words=3000, system=None):
    prefix = make_prefix(tag, words, rng)
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user",
                 "content": prefix + "\n\nReply ok only. Turn 1."})
    return msgs


def e2_contention(results, rng):
    print("\n=== E2 contention: K interleaved conversations, distinct prefixes ===", flush=True)
    for k in (2, 4, 8):
        convs = []
        for i in range(k):
            msgs = seed_msgs(rng, "e2k%d-c%d" % (k, i))
            convs.append(Conv("k%d-c%d" % (k, i), msgs))
        for c in convs:
            c.send()
        for t in range(2, 5):
            for c in convs:
                c.ask("Reply ok only. Turn %d." % t)
            time.sleep(0.3)
        summary = {c.name: c.ratios() for c in convs}
        results["e2_k%d" % k] = summary
        worst = min(min(r) for r in summary.values() if r)
        print("k=%d ratios: %s" % (k, json.dumps(summary)), flush=True)
        print("k=%d WORST ratio across all convs/turns: %.3f" % (k, worst), flush=True)
        for c in convs:
            c.close()
        time.sleep(2)


def e4_retention(results, rng):
    print("\n=== E4 retention: idle gaps between turns ===", flush=True)
    msgs = seed_msgs(rng, "e4-retention")
    c = Conv("retention", msgs)
    c.send()
    for gap in (10, 60, 300):
        time.sleep(gap)
        p, ca, w = c.ask("Reply ok only. After %ds gap." % gap)
        print("gap=%ds -> prompt=%s cached=%s ratio=%.3f wall=%.2fs"
              % (gap, p, ca, (ca / p if p and ca is not None else -1), w), flush=True)
    results["e4_retention"] = {"gaps": [10, 60, 300], "hist": c.hist}
    c.close()


def e6_shared_prefix(results, rng):
    print("\n=== E6 shared system prefix across two conversations ===", flush=True)
    sys_text = "You are a lab assistant. Shared context document follows.\n\n" + \
        make_prefix("e6-shared-sys", 3000, rng)
    a = Conv("A", seed_msgs(rng, "e6-a", words=200, system=sys_text))
    a.send()
    a.ask("Reply ok only. Turn 2.")
    time.sleep(1)
    b = Conv("B", seed_msgs(rng, "e6-b", words=200, system=sys_text))
    p, ca, w = b.send()
    print("A hist: %s" % json.dumps(a.hist), flush=True)
    print("B turn1: prompt=%s cached=%s ratio=%.3f" % (p, ca, (ca / p if p and ca is not None else -1)), flush=True)
    print("engine cross-check: %s" % engine_last(), flush=True)
    results["e6_shared_prefix"] = {"a_hist": a.hist, "b_turn1": {"prompt": p, "cached": ca}}
    a.close(); b.close()


def e7_fork(results, rng):
    print("\n=== E7 fork inheritance: copy of held conversation + extra turn ===", flush=True)
    msgs = seed_msgs(rng, "e7-parent")
    parent = Conv("parent", msgs)
    parent.send()
    parent.ask("Reply ok only. Turn 2.")
    parent.ask("Reply ok only. Turn 3.")
    time.sleep(1)
    fork = Conv("fork", msgs=list(parent.msgs))
    p, ca, w = fork.ask("This is a forked branch. Reply ok only.")
    print("parent hist: %s" % json.dumps(parent.hist), flush=True)
    print("fork turn (parent msgs + 1): prompt=%s cached=%s ratio=%.3f"
          % (p, ca, (ca / p if p and ca is not None else -1)), flush=True)
    results["e7_fork"] = {"parent_hist": parent.hist,
                          "fork": {"prompt": p, "cached": ca}}
    parent.close(); fork.close()


def e8_compaction(results, rng):
    print("\n=== E8 compaction: history replaced by summary ===", flush=True)
    msgs = seed_msgs(rng, "e8-compaction")
    a = Conv("pre-compact", msgs)
    a.send()
    a.ask("Reply ok only. Turn 2.")
    a.ask("Reply ok only. Turn 3.")
    time.sleep(1)
    summary_text = ("You are a lab assistant. The earlier conversation was compacted "
                    "into this summary. It covered routine acknowledgments across three "
                    "turns with no substantive content. Continue helping the user.")
    compacted = Conv("post-compact", msgs=[
        {"role": "system", "content": summary_text},
        {"role": "user", "content": "Reply ok only. Post-compaction turn 1."},
    ])
    p1, c1, w1 = compacted.send()
    p2, c2, w2 = compacted.ask("Reply ok only. Post-compaction turn 2.")
    print("compacted turn1: prompt=%s cached=%s ratio=%.3f" % (p1, c1, (c1 / p1 if p1 and c1 is not None else -1)), flush=True)
    print("compacted turn2: prompt=%s cached=%s ratio=%.3f (re-establishment)" % (p2, c2, (c2 / p2 if p2 and c2 is not None else -1)), flush=True)
    results["e8_compaction"] = {"pre_hist": a.hist,
                                "post": [{"prompt": p1, "cached": c1}, {"prompt": p2, "cached": c2}]}
    a.close(); compacted.close()


def main():
    rng = random.Random(20261218)
    results = {}
    t_start = time.time()
    print("=== battery start %s against %s:%d/%s ===" % (time.strftime("%H:%M:%S"), HOST, PORT, MODEL), flush=True)
    e2_contention(results, rng)
    e6_shared_prefix(results, rng)
    e7_fork(results, rng)
    e8_compaction(results, rng)
    e4_retention(results, rng)  # longest last (370s of sleeps)
    results["meta"] = {"started": t_start, "elapsed_s": round(time.time() - t_start, 1)}
    out = LABDIR + "/battery-results.json"
    with open(out, "w") as f:
        json.dump(results, f, indent=1)
    print("\n=== battery done in %.0fs; results at %s ===" % (time.time() - t_start, out), flush=True)


if __name__ == "__main__":
    main()