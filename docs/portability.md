# Engine portability — validated behavior matrix

The Cache Marshal's *tools* are engine-portable; its *knowledge* is not. This
document is the result of running the same probe battery and tool suite
against six serving engines on identical hardware (two DGX Spark GB10 nodes,
Ubuntu 24.04, driver 580.178.04, kernel 7.0.0-1025-nvidia) on 2026-12-18.

## Validated matrix (measured, not inferred)

| Behavior | Basalt v0.7.2 | vLLM v0.35.0 | NInfer (spark build) | llama.cpp server-cuda | Ollama (llamacpp runner) | SGLang latest |
| --- | --- | --- | --- | --- | --- | --- |
| Model | Qwen4-35B-A3B NVFP4 | Qwen3-8B | Qwen4-35B-A3B (.ninfer, fp8 KV) | Inkling-2-Mini IQ4_NL GGUF | same GGUF via Ollama | Qwen3-8B |
| Identical one-shot repeat | **0.999** while retained (E11-R2); 0c once evicted past `max_running` (S3) | hit (Prom counters; no usage field) | **0.997** | **0.998** | **0.998** | **0.9995** (log-verified) |
| Continuation (growing history) | 0.996 | hit | 0.987 | 0.990 | 0.990 | **0.991** |
| Cross-conversation shared prefix | 93–99% (retention-dependent) | hit | 0.989 | 0.992 | 0.992 | **0.994** |
| `cached_tokens` in usage | yes | **no** | yes | yes | yes | **no** |
| Engine-side ground truth | engine.log `pp=/c=` + `/metrics` JSON | Prometheus `/metrics` | serve log + `ninfer:*` metrics | usage + server log (`/metrics` → 501) | usage + `ollama ps` | **server log `#cached-token:`** (`/metrics` → 404) |
| Cold start | ~1–2 s | ~1.4 s | ~0.35 s | 23.5 s first / ~1.8 s after | 70.7 s (model load) | ~1.0 s (2K prompt); **140 s to healthy at boot** |
| Warm wall | 0.16–0.36 s | 0.59 s | 0.08–0.13 s | 0.27–0.38 s | 0.29–0.38 s | 0.60–0.62 s |
| Warming keeper | ✓ 0.993 | n/a (APC native) | ✓ 0.993 | n/a (APC-like native) | keep_alive caveat | n/a (radix native) |

## Versions and flags

The engines ran from these builds with these launch flags. Model paths are
shortened.

| Engine | Build | Launch |
| --- | --- | --- |
| llama.cpp | image `ghcr.io/ggml-org/llama.cpp:server-cuda`, digest `sha256:45e07dae423c…`, version 1.2.0-dev (build 13449, commit `0e66caddc`) | `--model Inkling-2-Mini-IQ4_NL.gguf --host 0.0.0.0 --port 8080 -c 16384 --parallel 2 -ngl 99 --jinja` |
| Ollama | image `ollama/ollama:latest`, digest `sha256:238b37f28d40…`, version 0.40.24 | `ollama serve` with `OLLAMA_HOST=0.0.0.0:11434` and nothing else set, so parallelism and `keep_alive` are the defaults |
| SGLang | image `lmsysorg/sglang:latest`, digest `sha256:14fec65b…`, version 1.0.0 | `python3 -m sglang.launch_server --model-path Qwen3-8B --served-model-name qwen3-8b-lab --port 8800 --context-length 8192 --mem-fraction-static 0.25 --trust-remote-code` |
| vLLM | image `vllm/vllm-openai:v0.35.0` | `vllm serve Qwen/Qwen3-8B --served-model-name qwen3-8b-lab --max-model-len 16384 --gpu-memory-utilization 0.30 --port 8000` |
| Basalt | v0.7.2 | JSON config written by [`probes/lab/labprep.sh`](../probes/lab/labprep.sh): `max-context` 131072, `kv` int8, `max_running` 8, `spec` 6 |
| NInfer | Spark build | [`probes/lab/qwen4-lab.toml`](../probes/lab/qwen4-lab.toml): `max_context` 16384, `max_concurrency` 4, `kv_dtype` fp8, `context_capacity` 8GiB |

The slot-count cliff in this repository is measured on Basalt only. llama.cpp
and Ollama are slot-based too (`--parallel 2` here; Ollama's default), and
users report the same shape there — for example
[ollama#19767](https://github.com/ollama/ollama/issues/19767), where two
agent sessions sharing the default single slot re-read every prompt from
token 0 — but the sustained-load test has not been run on them yet.

## Per-engine notes (what the battery actually showed)

### Basalt — the outlier
Message-granular, retention-based matching: a byte-identical one-shot
re-hits 0.999 while its cells are retained (E11-R2; 0.999–1.000 at
2/15/17 s in S3), text shared mid-message never matches (E9: 0c), held
conversations reuse ~99%, retention capacity ≈ `max_running` slots
(interleave past it → LRU thrash, and the one-shot misses too — S3 P4),
~1K-token granularity floor for shared prefixes, `--idle-unload` unloads
the *model*. Full map:
[cache-behavior-model.md](cache-behavior-model.md) (E1–E12, S1–S3).

### vLLM — global block-hash APC
Automatic prefix caching hashes token *blocks* globally: identical one-shots
hit, shared prefixes hit cross-conversation. The OpenAI
layer does **not** emit `prompt_tokens_details` — ground truth is Prometheus:
`vllm:prefix_cache_{queries,hits}_total`,
`vllm:prompt_tokens_by_source_total{source=local_cache_hit|local_compute}`,
`vllm:kv_cache_usage_perc`. Battery counters matched the latency proxy
exactly (4096 hit tokens ≈ pair + continuation hits).

### NInfer — checkpoint reuse, richest observability
`context | history on | checkpoint interval 8192`; per-request log lines
`cache N (X%, checkpoint)`. Its `/metrics` (1030 lines, `ninfer:` namespace)
gives **exact** accounting: `ninfer_prompt_tokens_cached_total` = 5838,
matching the battery's hits to the token (2145+2034+1659). Also
`ninfer_context_pool_live_bytes{domain,kind}`, `ninfer_engine_ready`.
Fastest warm TTFT of the fleet (25–61 ms). Native `cached_tokens` in usage.
Scale probes (same battery shape as Basalt's): retention **0.99 flat at
30/120/300 s idle** — time does not evict — and a 6-way interleave rehit at
**0.984 (continuation) / 0.988 (fresh shared prefix)**: unlike Basalt, NInfer
does not thrash when conversations compete for capacity. Raw:
`results/ninfer-retention-results.json`.
Portability note: the binary ported across identical Spark nodes only after
resolving a 33-library FFmpeg dependency tree (`fix-ninfer-libs.sh` —
iterative ldd resolution; dgx-2 had no egress to apt-install).

### llama.cpp — slot-scoped KV reuse, reports everything
`cached_tokens` present in usage (0.998/0.990/0.992 — identical/continuation/
shared). First request pays ~23.5 s warm-up (CUDA graphs); subsequent colds
~1.7–1.9 s. `/metrics` returns **501 Not Implemented** in this build —
ground truth = usage field + server logs. `--parallel 2` slot semantics:
one continuation showed a high ratio with an odd wall time (slot-rotation
artifact — re-run for stability before trusting per-request latencies).

### Ollama — llama.cpp in a cardigan
`ollama ps` shows `RUNNER=llamacpp` — the GGUF runs on the llama.cpp runner,
so cache semantics match the llama.cpp lab (ratios identical to 3 decimal
places). Ollama-specific: model **unloads after `keep_alive` (default 5 m)**
— *shorter* than the Marshal's 10-minute refresh cycle → set
`OLLAMA_KEEP_ALIVE` ≥ refresh interval or every round pays the ~70 s reload.
Residency: 21 GB @ 100% GPU, 256K ctx configured. Import path: Modelfile
`FROM` a local GGUF mount (no registry needed — dgx-2 egress is unreliable).

### SGLang — radix attention, log-only observability
Booted on GB10 from the arm64 image (NVIDIA entrypoint image; ~140 s to
healthy — weights + graph capture). Radix cache hits everything: identical
one-shot **99.95%** (`#new-token: 1, #cached-token: 2133`), continuation
99.1%, cross-conversation shared prefix 99.4%. But the OpenAI layer emits no
`cached_tokens` and `/metrics` is **404** — the only ground truth is the
server log's per-batch `#cached-token:` lines. Wall-time proxies *understate*
it here: a cold 2K-token prefill is already ~1 s on Qwen3-8B, so the
1.02 s → 0.62 s delta hides a 99%+ hit. Porting lesson: some engines expose
truth only through logs — the battery must degrade gracefully (it does:
explicit NOTE, never a fabricated ratio), and the operator must know which
surface to trust per engine.

## Porting checklist (new engine)

1. **Endpoint**: engine must expose `/v1/chat/completions`. Set
   `MARSHAL_ENGINE=http://host:port`.
2. **Model resolution**: tools try `/health` `.model` → `/v1/models`
   `data[0].id` → `MARSHAL_MODEL` env override.
3. **Auth**: no `MARSHAL_API_KEY_FILE` (or empty) = no Authorization header.
4. **Battery**: run `probe.py`. With `cached_tokens` you get ratios; without
   it you get the latency proxy — the tool says so explicitly and never
   fabricates a ratio.
5. **Metrics**: `metrics.py` auto-detects basalt / vllm / ninfer; unknown
   Prometheus dialects and 404/501 degrade to `raw`/`error` with health
   passthrough. Adding a family = ~40 lines in `metrics.py`.
6. **Keeper**: `keeper.py` state is now **per-engine**
   (`keeper_state_<host>_<port>.json`) — engines never clobber each other.
   Start → verify with `status`. If the engine has an unload timer
   (Ollama), set it ≥ the refresh interval.
7. **Budget**: `budget.py` has basalt/vllm/ninfer branches; unknown families
   report raw — inspect `metrics.py` output, then set engine-specific floors.
   The Basalt branch watches `/metrics` for 20 s and warns when active +
   queued requests exceed the slot count; a slot-based engine without a
   queue-depth metric needs its own signal.
8. **Map the semantics before trusting the keeper**: retention window,
   eviction under load, granularity floor, cross-conversation sharing. The
   Basalt E-series is the template; each engine needs its own battery run.

## What transfers vs. what doesn't

**Transfers:** the OpenShell cage, the four tools, the probe protocol, the
decision-log discipline, the always-on architecture (gateway + automations +
puller).

**Doesn't transfer:** the behavior model (every engine has its own rules —
five distinct cache designs showed up in one afternoon: message-granular
retention, block-hash APC, checkpoint reuse, slot-KV, radix tree), tuning
constants
(granularity floors, refresh intervals, budget floors), and the ground-truth
surface (engine logs vs Prometheus vs usage fields — the Marshal must know
which to trust per engine).

That split is the point: **the method ports; the knowledge is per-engine —
and the battery rebuilds the knowledge in minutes, not weeks.**
