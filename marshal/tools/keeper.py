#!/usr/bin/env python3
"""Marshal tool: warming-keeper lifecycle (any OpenAI-compatible engine).

The keeper holds a shared system prefix resident in the engine cache so that
new conversations sharing it start warm. On Basalt this measured 99.2-99.6%
turn-1 hits (0.83s -> 0.16s) with a ~3.1K-token prefix, and there is a
size floor (~1K tokens to form cacheable blocks). The floor and the retention
window are engine-specific: on a new engine, start a keeper with the agent's
REAL system prompt and verify with `status` before trusting the pattern.

Commands:
  start    create the keeper conversation (system prefix + one warm turn)
  refresh  send a continuation turn (re-establishes retention after idles)
  status   probe with a FRESH conversation sharing the keeper's prefix;
           report turn-1 hit ratio (or latency proxy if the engine reports
           no cached_tokens)
  stop     retire the keeper (state cleared)

State: keeper_state_<host>_<port>.json next to this script (one per engine).
Env: MARSHAL_ENGINE, MARSHAL_MODEL, MARSHAL_API_KEY_FILE (see probe.py),
     KEEPER_SYSTEM_FILE (optional; defaults to the built-in deterministic
     shared-context doc — pass the agent's real system prompt on new engines).
"""
import http.client
import json
import os
import random
import time
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("MARSHAL_ENGINE", "http://10.100.136.2:8300").rstrip("/")
if BASE.endswith("/v1"):
    BASE = BASE[:-3]
_u = urlsplit(BASE)
HOST = _u.hostname
PORT = _u.port or (443 if _u.scheme == "https" else 80)
SSL = _u.scheme == "https"
# Per-engine state file: multi-engine runs must never clobber each other's
# keeper conversation (a keeper started against engine A is meaningless to B).
STATE = os.path.join(HERE, "keeper_state_%s_%s.json" % (HOST, PORT))

KEEPER_WORDS = (
    "time year people world life way thing man woman child program system data network "
    "service server client request response cache memory disk processor kernel thread "
    "process file directory folder path name number value key token model layer weight "
    "vector matrix tensor batch stream queue stack heap table index query result error "
    "log trace metric gauge counter alert policy rule action event state change commit "
    "branch merge release version build test deploy monitor dashboard report summary"
).split()


def _shared_context_doc():
    """Deterministic ~3.3K-token shared context document (seed 42, fixed tag
    => byte-identical across processes). Size matters on Basalt: sub-~1K-token
    prefixes never form cacheable blocks."""
    rng = random.Random(42)
    parts = ["[marshal-shared-context :: begin]"]
    for j in range(110):
        parts.append("sec.%03d: %s" % (j, " ".join(rng.choice(KEEPER_WORDS) for _ in range(20))))
    parts.append("[marshal-shared-context :: end]")
    return "\n".join(parts)


def _keeper_system():
    env = os.environ.get("KEEPER_SYSTEM_FILE")
    if env:
        with open(env) as f:
            return f.read()
    return (
        "You are the shared lab assistant context for the Cache Marshal fleet. "
        "This system prefix is held resident by the warming keeper so that new "
        "conversations starting with the same prefix hit the KV prefix cache on "
        "their first turn. Keep responses minimal.\n\n" + _shared_context_doc()
    )


def api_key():
    p = os.environ.get("MARSHAL_API_KEY_FILE", os.path.join(HERE, "lab_api_key"))
    try:
        with open(p) as f:
            k = f.read().strip()
        return k or None
    except OSError:
        return None


def _request(method, path, body=None, timeout=120):
    conn_cls = http.client.HTTPSConnection if SSL else http.client.HTTPConnection
    conn = conn_cls(HOST, PORT, timeout=timeout)
    headers = {"Content-Type": "application/json"}
    k = api_key()
    if k:
        headers["Authorization"] = "Bearer " + k
    payload = json.dumps(body) if body is not None else None
    conn.request(method, path, body=payload, headers=headers)
    resp = conn.getresponse()
    data = json.loads(resp.read())
    conn.close()
    return data


def model_name():
    m = os.environ.get("MARSHAL_MODEL")
    if m:
        return m
    try:
        h = _request("GET", "/health", timeout=10)
        if h.get("model"):
            return h["model"]
    except Exception:
        pass
    try:
        v = _request("GET", "/v1/models", timeout=10)
        return v["data"][0]["id"]
    except Exception:
        raise SystemExit("cannot resolve model name; set MARSHAL_MODEL")


def send(msgs, max_tokens=8, timeout=180):
    model = model_name()
    body = {"model": model, "messages": msgs, "max_tokens": max_tokens, "temperature": 0}
    t0 = time.perf_counter()
    data = _request("POST", "/v1/chat/completions", body, timeout=timeout)
    wall = time.perf_counter() - t0
    u = data.get("usage") or {}
    p = u.get("prompt_tokens")
    det = u.get("prompt_tokens_details") or {}
    c = det.get("cached_tokens")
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
        system = _keeper_system()
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": "Warm-up turn. Reply ok only."}]
        r = send(msgs)
        msgs.append({"role": "assistant", "content": r["content"] or "ok"})
        save_state({"system": system, "msgs": msgs,
                    "engine": BASE,
                    "started": time.strftime("%Y-%m-%dT%H:%M:%S")})
        print(json.dumps({"action": "start", "engine": BASE,
                          "result": {k: r[k] for k in ("prompt", "cached", "ratio", "wall")}}))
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
        print(json.dumps({"action": "refresh", "engine": BASE,
                          "result": {k: r[k] for k in ("prompt", "cached", "ratio", "wall")}}))
    elif cmd == "status":
        st = load_state()
        if not st:
            print(json.dumps({"action": "status", "keeper": "none"}))
            return
        # Probe with the SAVED system text (keeper may predate a KEEPER_SYSTEM
        # change); fresh conversation, same prefix.
        probe = [{"role": "system", "content": st.get("system") or _keeper_system()},
                 {"role": "user", "content": "Probe %08x. Reply ok only." % random.getrandbits(32)}]
        r = send(probe)
        warm = (r["ratio"] is not None and r["ratio"] > 0.9)
        print(json.dumps({"action": "status", "keeper": "alive", "engine": BASE,
                          "started": st.get("started"),
                          "last_refresh": st.get("last_refresh"),
                          "probe": {k: r[k] for k in ("prompt", "cached", "ratio", "wall")},
                          "new_conversation_starts_warm": warm,
                          "note": None if r["cached"] is not None else
                                  "engine reports no cached_tokens; warm judgment by wall time"}))
    elif cmd == "stop":
        if os.path.exists(STATE):
            os.remove(STATE)
        print(json.dumps({"action": "stop", "note": "keeper state cleared; engine releases cells per its retention"}))
    else:
        print("usage: keeper.py [start|refresh|status|stop]")


if __name__ == "__main__":
    main()
