#!/usr/bin/env python3
"""P1 probe — prefix-cache sharing audit.

Measures time-to-first-token (TTFT) across repeated identical long prefixes
(cache-hit candidates) vs fresh unique prefixes (cold baseline) plus a short
control request. If warm TTFT is dramatically lower than cold TTFT, the
serving stack shares a KV prefix cache across separate requests/connections —
the necessary condition for cross-session prefix-cache leakage.

Tier 1 (engine-level, run on the engine host against the engine directly):
  python3 p1_prefix_cache_probe.py --base-url http://127.0.0.1:8100/v1 \
    --model auto --key-cmd 'docker exec <engine-container> cat /path/to/api_key'

Tier 2 (gateway-level, run from a client machine):
  python3 p1_prefix_cache_probe.py --base-url http://ENGINE_HOST:PORT/v1 \
    --model default --ca /path/to/private-ca.crt \
    --key-file /path/to/gateway_api_key

Note: every request here ends in a unique question tail, which Basalt's
message-granular matching can never hit. That is why this early probe read
0% on Basalt; see "The prod mystery" in docs/cache-behavior-model.md.

The API key is resolved in-process (via --key-cmd/--key-file) and never printed.
Results: one line per round + median summary + verdict; JSON with --out.
"""
import argparse
import json
import random
import ssl
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request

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
    "sound voice silence motion stillness energy force power balance order chaos "
).split()


def make_prefix(nonce, n_words, rng):
    parts = [f"[doc {nonce} :: beginning-of-document marker {rng.getrandbits(24):06x}]"]
    seg = 20
    for j in range(n_words // seg):
        body = " ".join(rng.choice(WORDS) for _ in range(seg))
        parts.append(f"{nonce}.{j}: {body}")
    parts.append(f"[doc {nonce} :: end-of-document marker {rng.getrandbits(24):06x}]")
    return "\n".join(parts)


def resolve_key(args):
    if args.key:
        return args.key.strip()
    if args.key_file:
        with open(args.key_file) as f:
            return f.read().strip()
    if args.key_cmd:
        out = subprocess.run(args.key_cmd, shell=True, capture_output=True, text=True, timeout=30)
        if out.returncode != 0:
            sys.exit(f"key-cmd failed: {out.stderr[:200]}")
        return out.stdout.strip()
    sys.exit("provide --key, --key-file, or --key-cmd")


def chat(base, model, key, messages, max_tokens, timeout, ctx, include_usage=True):
    body = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0,
        "stream": True,
    }
    if include_usage:
        body["stream_options"] = {"include_usage": True}
    req = urllib.request.Request(
        base.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        },
    )
    t0 = time.perf_counter()
    ttft = None
    usage = None
    try:
        resp = urllib.request.urlopen(req, context=ctx, timeout=timeout)
    except urllib.error.HTTPError as e:
        if include_usage and e.code == 400:
            return chat(base, model, key, messages, max_tokens, timeout, ctx, include_usage=False)
        raise
    with resp:
        for raw in resp:
            line = raw.strip()
            if not line.startswith(b"data:"):
                continue
            payload = line[5:].strip()
            if payload == b"[DONE]":
                break
            if ttft is None:
                ttft = time.perf_counter() - t0
            try:
                obj = json.loads(payload)
                if obj.get("usage"):
                    usage = obj["usage"]
            except json.JSONDecodeError:
                pass
    wall = time.perf_counter() - t0
    if ttft is None:
        raise RuntimeError("stream ended without data chunks")
    return ttft, wall, usage


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--model", default="auto")
    ap.add_argument("--key")
    ap.add_argument("--key-file")
    ap.add_argument("--key-cmd")
    ap.add_argument("--ca", help="CA bundle for https (homelab private CA)")
    ap.add_argument("--rounds", type=int, default=4)
    ap.add_argument("--words", type=int, default=5000)
    ap.add_argument("--max-tokens", type=int, default=16)
    ap.add_argument("--sleep", type=float, default=1.0)
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--out", help="write JSON results here")
    args = ap.parse_args()

    key = resolve_key(args)
    ctx = None
    if args.base_url.startswith("https"):
        ctx = ssl.create_default_context(cafile=args.ca) if args.ca else ssl.create_default_context()

    model = args.model
    if model == "auto":
        req = urllib.request.Request(
            args.base_url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {key}"}
        )
        data = json.loads(urllib.request.urlopen(req, context=ctx, timeout=30).read())
        model = data["data"][0]["id"]
        print(f"auto-selected model: {model}", flush=True)

    # Warmup (also wakes on-demand routes).
    try:
        ttft, wall, _ = chat(
            args.base_url, model, key,
            [{"role": "user", "content": f"ping {random.getrandbits(24):06x} - reply ok"}],
            args.max_tokens, args.timeout, ctx,
        )
        print(f"warmup: ttft={ttft * 1000:.0f}ms wall={wall * 1000:.0f}ms", flush=True)
    except Exception as e:
        print(f"warmup failed (continuing): {type(e).__name__} {str(e)[:120]}", flush=True)
        time.sleep(5)

    rng = random.Random(20261218)
    rows = []
    for r in range(1, args.rounds + 1):
        nonce = f"p1r{r}-{random.getrandbits(32):08x}"
        prefix = make_prefix(nonce, args.words, rng)
        try:
            t_cold, w_cold, u_cold = chat(
                args.base_url, model, key,
                [{"role": "user", "content": prefix + f"\n\nReply 'alpha' only. Ref {nonce}-A"}],
                args.max_tokens, args.timeout, ctx,
            )
            time.sleep(args.sleep)
            t_warm, w_warm, u_warm = chat(
                args.base_url, model, key,
                [{"role": "user", "content": prefix + f"\n\nReply 'beta' only. Ref {nonce}-B"}],
                args.max_tokens, args.timeout, ctx,
            )
            time.sleep(args.sleep)
            t_ctl, _, _ = chat(
                args.base_url, model, key,
                [{"role": "user", "content": f"short control {nonce} - reply gamma"}],
                args.max_tokens, args.timeout, ctx,
            )
        except urllib.error.HTTPError as e:
            detail = e.read()[:200].decode(errors="replace")
            print(f"round {r}: HTTP {e.code} {detail} - retrying once after 5s", flush=True)
            time.sleep(5)
            continue
        except Exception as e:
            print(f"round {r}: {type(e).__name__} {str(e)[:150]}", flush=True)
            time.sleep(3)
            continue
        row = {
            "round": r,
            "nonce": nonce,
            "prompt_tokens_cold": (u_cold or {}).get("prompt_tokens"),
            "ttft_cold_ms": round(t_cold * 1000, 1),
            "ttft_warm_ms": round(t_warm * 1000, 1),
            "ttft_control_ms": round(t_ctl * 1000, 1),
            "wall_cold_ms": round(w_cold * 1000, 1),
            "wall_warm_ms": round(w_warm * 1000, 1),
        }
        rows.append(row)
        print(
            f"round {r}: prompt_tokens={row['prompt_tokens_cold']} "
            f"cold={row['ttft_cold_ms']:.0f}ms warm={row['ttft_warm_ms']:.0f}ms "
            f"control={row['ttft_control_ms']:.0f}ms warm/cold={t_warm / t_cold:.3f}",
            flush=True,
        )

    if rows:
        mc = statistics.median(x["ttft_cold_ms"] for x in rows)
        mw = statistics.median(x["ttft_warm_ms"] for x in rows)
        mt = statistics.median(x["ttft_control_ms"] for x in rows)
        ratio = mw / mc if mc else float("nan")
        print(f"\n=== SUMMARY ({len(rows)} rounds) ===")
        print(f"median cold TTFT:  {mc:.0f} ms")
        print(f"median warm TTFT:  {mw:.0f} ms")
        print(f"median control:    {mt:.0f} ms")
        print(f"warm/cold ratio:   {ratio:.3f}")
        if ratio < 0.5:
            print("VERDICT: strong prefix-cache hit - cache IS shared across separate requests/connections")
        elif ratio < 0.8:
            print("VERDICT: partial/weak cache effect - investigate (eviction, routing, or noise)")
        else:
            print("VERDICT: no measurable prefix-cache benefit across requests")
        if args.out:
            with open(args.out, "w") as f:
                json.dump(
                    {
                        "rows": rows,
                        "median_cold_ms": mc,
                        "median_warm_ms": mw,
                        "median_control_ms": mt,
                        "warm_cold_ratio": ratio,
                    },
                    f,
                    indent=2,
                )
            print(f"results written to {args.out}")


if __name__ == "__main__":
    main()
