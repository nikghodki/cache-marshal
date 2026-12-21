#!/usr/bin/env python3
"""Sustained slot-pressure load: K concurrent multi-turn conversations for a
fixed duration, one line per turn with the engine's own cached/prompt counts.

Complements scale_basalt.py (two turns per conversation): this keeps K
conversations going for minutes, so it shows what interleaving costs once the
engine is past its slot count, and gives budget.py a live pressure signal to
detect. Run it at K = slots and at K > slots and compare.

Usage:
  pressure_load.py K SECONDS OUT.jsonl      run the load, then print a summary
  pressure_load.py --summarize FILE...      summarize earlier runs

Env: MARSHAL_ENGINE (default http://10.100.136.2:8300), MARSHAL_API_KEY_FILE
(omit for engines without auth). Stdlib only. Lab engines only — this is real
load, and it evicts whatever else the engine was holding.
"""
import json
import os
import random
import statistics
import sys
import threading
import time
import urllib.request

ENGINE = os.environ.get("MARSHAL_ENGINE", "http://10.100.136.2:8300").rstrip("/")
WORDS = ("cache memory slot prefix token engine request latency queue thread kernel disk "
         "network service client server window budget keeper round policy sandbox log").split()


def api_key():
    p = os.environ.get("MARSHAL_API_KEY_FILE")
    if not p:
        return None
    with open(os.path.expanduser(p)) as f:
        return f.read().strip() or None


def req(path, body=None):
    headers = {"Content-Type": "application/json"}
    k = api_key()
    if k:
        headers["Authorization"] = "Bearer " + k
    r = urllib.request.Request(ENGINE + path, data=json.dumps(body).encode() if body else None,
                               headers=headers)
    with urllib.request.urlopen(r, timeout=300) as f:
        return json.loads(f.read())


def summarize(path):
    with open(path) as f:
        rows = [json.loads(line) for line in f]
    ok = [r for r in rows if r.get("prompt")]
    later = [r for r in ok if r["turn"] >= 2]
    first = [r for r in ok if r["turn"] == 1]
    ratios = [(r["cached"] or 0) / r["prompt"] for r in later]
    hits = sum(x > 0.9 for x in ratios)
    return {
        "file": os.path.basename(path),
        "conversations": len({r["conv"] for r in rows}),
        "turns": len(ok),
        "errors": len(rows) - len(ok),
        "later_turns": len(later),
        "later_turn_hits_gt_90pct": hits,
        "later_turn_hit_pct": round(100.0 * hits / len(ratios), 1) if ratios else None,
        "later_turn_median_reuse": round(statistics.median(ratios), 3) if ratios else None,
        "later_turn_median_wall_s": round(statistics.median(r["wall_s"] for r in later), 2) if later else None,
        "turn1_median_wall_s": round(statistics.median(r["wall_s"] for r in first), 2) if first else None,
    }


def run(k, dur, out):
    lock = threading.Lock()
    t_end = time.time() + dur
    model = req("/health").get("model") or req("/v1/models")["data"][0]["id"]

    def log(row):
        with lock:
            with open(out, "a") as f:
                f.write(json.dumps(row) + "\n")

    def worker(i):
        rng = random.Random(1000 + i)
        sys_txt = "Conversation %d notes. " % i + " ".join(rng.choice(WORDS) for _ in range(1500))
        msgs = [{"role": "system", "content": sys_txt}]
        turn = 0
        while time.time() < t_end:
            turn += 1
            msgs.append({"role": "user",
                         "content": "Turn %d: list six of the words above, one per line, then stop." % turn})
            t0 = time.time()
            try:
                d = req("/v1/chat/completions",
                        {"model": model, "messages": msgs, "max_tokens": 160, "temperature": 0})
            except Exception as e:  # record the failure, keep the load going
                log({"conv": i, "turn": turn, "error": repr(e)[:200]})
                time.sleep(1)
                msgs.pop()
                turn -= 1
                continue
            u = d.get("usage", {})
            cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
            msgs.append({"role": "assistant", "content": d["choices"][0]["message"].get("content") or ""})
            log({"t": round(time.time(), 2), "conv": i, "turn": turn, "prompt": u.get("prompt_tokens"),
                 "cached": cached, "wall_s": round(time.time() - t0, 2)})

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(k)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--summarize":
        print(json.dumps([summarize(p) for p in sys.argv[2:]], indent=1))
        return
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    k, dur, out = int(sys.argv[1]), float(sys.argv[2]), sys.argv[3]
    run(k, dur, out)
    print(json.dumps(summarize(out), indent=1))


if __name__ == "__main__":
    main()
