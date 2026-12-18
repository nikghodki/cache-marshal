#!/usr/bin/env python3
"""Marshal tool: warming-keeper lifecycle.

The keeper holds a shared system prefix resident in the engine cache for a
few MiB, so every NEW conversation sharing that prefix starts ~99% warm
(measured: 99.6% at +30s and +150s idle, zero touch; 0.83s -> 0.16s).

Commands:
  start   create the keeper conversation (system prefix + one warm turn)
  refresh send a continuation turn (re-establishes retention after long idles)
  status  probe with a FRESH conversation sharing the prefix; report turn-1 hit
  stop    retire the keeper (state cleared; engine releases cells per retention)

State: marshal/keeper_state.json. Env: MARSHAL_ENGINE. Stdlib only.
"""
import http.client
import json
import os
import random
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("MARSHAL_ENGINE", "http://10.100.136.2:8300")
HOST, PORT = "10.100.136.2", 8300
STATE = os.path.join(HERE, "keeper_state.json")

KEEPER_WORDS = (
    "time year people world life way thing man woman child program system data network "
    "service server client request response cache memory disk processor kernel thread "
    "process file directory folder path name number value key token model layer weight "
    "vector matrix tensor batch stream queue stack heap table index query result error "
    "log trace metric gauge counter alert policy rule action event state change commit "
    "branch merge release version build test deploy monitor dashboard report summary"
).split()


def _shared_context_doc():
    """Deterministic ~3.3K-token shared context document.

    Size matters: cross-conversation matching needs enough tokens to form
    cacheable blocks — a ~75-token system probed cold (0.0), while 2.9K-4.6K
    token systems matched 93-99%+ (E6/E11-R3/E12c). Real agent system prompts
    (identity + tool schemas) are thousands of tokens, so this is realistic.
    Seed 42 + fixed tag => byte-identical across processes/invocations.
    """
    rng = random.Random(42)
    parts = ["[marshal-shared-context :: begin]"]
    for j in range(110):
        parts.append("sec.%03d: %s" % (j, " ".join(rng.choice(KEEPER_WORDS) for _ in range(20))))
    parts.append("[marshal-shared-context :: end]")
    return "\n".join(parts)


KEEPER_SYSTEM = (
    "You are the shared lab assistant context for the dgx-2 Basalt lab engine. "
    "This system prefix is held resident by the Cache Marshal warming keeper so "
    "that new conversations starting with the same prefix hit the KV prefix cache "
    "on their first turn. Keep responses minimal.\n\n" + _shared_context_doc()
)


def api_key():
    with open(os.path.join(HERE, "lab_api_key")) as f:
        return f.read().strip()


def model_name():
    conn = http.client.HTTPConnection(HOST, PORT, timeout=10)
    conn.request("GET", "/health", headers={"Authorization": "Bearer " + api_key()})
    resp = conn.getresponse()
    data = json.loads(resp.read())
    conn.close()
    return data.get("model", "qwen4-nvfp4-lab")


def send(msgs, max_tokens=8, timeout=120):
    conn = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    body = json.dumps({"model": model_name(), "messages": msgs,
                       "max_tokens": max_tokens, "temperature": 0})
    t0 = time.perf_counter()
    conn.request("POST", "/v1/chat/completions", body=body,
                 headers={"Authorization": "Bearer " + api_key(),
                          "Content-Type": "application/json"})
    resp = conn.getresponse()
    data = json.loads(resp.read())
    wall = time.perf_counter() - t0
    conn.close()
    u = data.get("usage") or {}
    p = u.get("prompt_tokens")
    c = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    content = ""
    try:
        content = data["choices"][0]["message"].get("content") or ""
    except Exception:
        pass
    return {"prompt": p, "cached": c, "wall": round(wall, 2),
            "ratio": round(c / p, 3) if (p and c is not None) else None,
            "content": content}


def load_state():
    if not os.path.exists(STATE):
        return None
    with open(STATE) as f:
        return json.load(f)


def save_state(st):
    with open(STATE, "w") as f:
        json.dump(st, f, indent=1)


def main():
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "start":
        msgs = [{"role": "system", "content": KEEPER_SYSTEM},
                {"role": "user", "content": "Warm-up turn. Reply ok only."}]
        r = send(msgs)
        msgs.append({"role": "assistant", "content": r["content"] or "ok"})
        save_state({"system": KEEPER_SYSTEM, "msgs": msgs,
                    "started": time.strftime("%Y-%m-%dT%H:%M:%S")})
        print(json.dumps({"action": "start", "result": {k: r[k] for k in ("prompt", "cached", "ratio", "wall")}}))
    elif cmd == "refresh":
        st = load_state()
        if not st:
            print(json.dumps({"action": "refresh", "error": "no keeper state; run start first"}))
            return
        st["msgs"].append({"role": "user",
                           "content": "Refresh %s. Reply ok only." % time.strftime("%H:%M:%S")})
        r = send(st["msgs"])
        st["msgs"].append({"role": "assistant", "content": r["content"] or "ok"})
        st["last_refresh"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        save_state(st)
        print(json.dumps({"action": "refresh", "result": {k: r[k] for k in ("prompt", "cached", "ratio", "wall")}}))
    elif cmd == "status":
        st = load_state()
        if not st:
            print(json.dumps({"action": "status", "keeper": "none"}))
            return
        probe = [{"role": "system", "content": KEEPER_SYSTEM},
                 {"role": "user", "content": "Probe %08x. Reply ok only." % random.getrandbits(32)}]
        r = send(probe)
        warm = (r["ratio"] or 0) > 0.9
        print(json.dumps({"action": "status", "keeper": "alive",
                          "started": st.get("started"), "last_refresh": st.get("last_refresh"),
                          "probe": {k: r[k] for k in ("prompt", "cached", "ratio", "wall")},
                          "new_conversation_starts_warm": warm}))
    elif cmd == "stop":
        if os.path.exists(STATE):
            os.remove(STATE)
        print(json.dumps({"action": "stop", "note": "keeper state cleared; cells release per engine retention"}))
    else:
        print("usage: keeper.py [start|refresh|status|stop]")


if __name__ == "__main__":
    main()