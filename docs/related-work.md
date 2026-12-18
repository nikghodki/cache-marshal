# Related work — literature & landscape survey

*Conducted 2026-12-18 via arXiv API (8 queries) and live web search (5 queries,
DuckDuckGo index). Method: abstract-level review of every hit plus targeted
follow-up searches for the closest conceptual neighbors. Caveat: abstracts, not
full texts — a paper could contain a closer claim internally; the top-3 closest
papers are named at the end for a deeper read if desired.*

## Verdict in one paragraph

The **problem** Cache Marshal attacks — agent workloads re-reading context, KV
pressure, prefix-cache underuse — is well recognized and being actively
researched; 2026 alone produced a wave of systems papers on it. The
**solutions** in that wave are all *systems*: schedulers, eviction policies,
learned predictors, storage tiers. Nothing found claims what we claim: an
**autonomous, always-on agent that tends the prefix cache** — warming,
retiring, budgeting, and logging with evidence — **from inside a kernel-enforced
sandbox**, validated across **six engines** with per-engine ground truth. The
nearest neighbors each cover one slice (a KV layer, a learned eviction policy,
a setup-time agent skill) and none combines the slices.

## A. Engine built-ins and KV-cache layers (the "system" answer)

| Work | What it claims | Overlap with us | Difference |
| --- | --- | --- | --- |
| vLLM APC, SGLang RadixAttention, llama.cpp slot reuse | Built-in content-hash / radix prefix caching | The mechanism we *tend* | Engine-internal policy; no cross-conversation tending, no keeper, no observability discipline — our six-engine matrix is exactly the map of how differently these behave |
| **LMCache / Tensormesh** (github.com/LMCache/LMCache) | "KV cache from temporary state into reusable AI-native knowledge" — persistent, cross-engine, tiered, with an observability stack; marketing claims ~96.9% of agent context is reusable | Closest in *goal* (agent-context reuse, cross-engine) | It's a library/layer you integrate; nothing runs autonomously, no agent, no evidence log, no security boundary. Also single-vendor ecosystem vs our six-engine field study |
| **Mooncake** (arXiv 2407.00079) | KVCache-centric disaggregated serving for Kimi; scheduler treats KV as a first-class object | Treats KV as something to *manage*, not an afterthought | Cluster-scale serving architecture; management is the scheduler's job, deterministic policy — not an agent, not single-node |
| **llm-d** KV management | K8s-native KV-aware routing/preservation across a serving pool | Same "manage the KV" framing | Infra-layer routing; no agent, no engine-semantic modeling |
| AWS **ElastiCache distributed KV caching** + Agent Toolkit "KV caching agent skill" (aws.amazon.com/blogs, 2026) | Up to 40% cost cut / 80% TTFT cut on self-hosted LLMs; **a coding agent evaluates and sets up the cache** | **Closest to "an agent does cache infra work"** | Setup-time skill (install/configure once), not an always-on custodian; tied to ElastiCache; no keeper/retirement/evidence loop; no sandbox story |
| VAST Data, etc. | KV offload to storage tier | — | Storage-tier play, orthogonal |

## B. Academic: agentic KV-cache management (the 2026 wave)

All of these are *systems* — schedulers, predictors, learned policies. None is
an autonomous agent with tool access operating on a live engine.

- **KVFlow** (arXiv 2507.07400) — workflow-aware KV management for multi-agent
  workflows: abstracts execution as a Step Graph, computes steps-to-execution,
  evicts accordingly. *Closest policy paper*: anticipates future KV usage the
  way our keeper anticipates it — but via offline workflow analysis, not a
  running agent.
- **Continuum** (UC Berkeley EECS-2026-234) — multi-turn agent scheduling that
  preserves KV across tool-call pauses instead of evicting finished requests.
  Same observation as our S2/S3 findings (eviction breaks agentic reuse);
  fix is a scheduler, not a custodian agent.
- **Rethinking KV Cache Eviction for Agentic LLM Serving** (arXiv 2611.00391) —
  evict from the beginning of remaining history, keep the suffix; directly
  relevant to our "cache holds the wrong things" problem.
- **Learning Agent Execution for KV-Cache Management in Agentic Serving**
  (arXiv 2608.14624) — learns eviction/prefetch from agent-level information
  instead of recency. Name is closest to ours; content is a learned policy
  inside the serving system — no agent runtime, no evidence, no sandbox.
- **TripleKV** (arXiv 2611.25112) — predict/prefetch/protect with a tool-aware
  latency predictor across three storage tiers.
- **SideQuest** (arXiv 2602.22603) — the model reasons about its own token
  usefulness to compress its KV. (An LLM managing KV — but inside one request,
  compression not residency.)
- **PolyKV / TokenDance / ForkKV** (2604.24971 / 2604.03143 / 2604.06370) —
  shared/compressed/COW KV pools for multi-agent serving. Same problem space
  (agent KV redundancy), system solutions.
- **Marconi** (arXiv 2411.19379) — prefix caching for hybrid models; identifies
  "a deluge of cache entries yielding minimal reuse" — published version of our
  problem #3 (squatting), for a different cache design.
- **PrefixShield** (arXiv 2608.01657) — multi-tenant prefix-cache admission
  fairness; the "cache held by the wrong tenant" problem, solved by metering.
- **Prompt Cache** (arXiv 2311.04934, GIM et al.) — the origin point:
  precompute/reuse attention states for shared prompt segments. Our keeper is
  a runtime, engine-agnostic descendant of this idea.
- **FrontierReplay / Tail-Replay / CrossReplay** (2611.26020 / 2608.30310 /
  2612.10955) — prefix caching for hybrid (SSM+attention) models; note their
  observation that reuse "almost always ends at structural boundaries
  predictable in advance" — same insight our granularity-floor finding leans on.

## C. Commercial prompt/context caching (the product answer)

- Anthropic prompt caching (beta 2024-08, manual breakpoints + TTL refresh),
  OpenAI automatic prompt caching (2024-10), Google/Gemini context caching,
  DeepSeek disk-based context caching. All providers converged on the idea;
  interfaces and pricing diverge (aiwiki.ai/wiki/context_caching).
- **"Don't Break the Cache: An Evaluation of Prompt Caching"** (arXiv
  2601.06007) — evaluates caching strategies across OpenAI/Anthropic/Google
  APIs (full-context vs system-only vs tool-result-excluded). Closest published
  *evaluation* of caching strategies — but API-level black boxes, not
  self-hosted engines, and no agent.
- **CacheProbe** (2605.30613) and **KeyPooling** (2608.17485) — prompt-cache
  isolation as a security/side-channel surface. Interesting adjacency: the
  cache is a shared-state security problem, which supports our security framing
  — but from the leakage side, not the containment side.
- Key difference: every commercial option is a **provider-managed black box**
  (TTL, admission, and eviction are theirs, not yours; self-hosted engines get
  none of it). That's precisely the gap a self-hosted custodian fills.

## D. Agent sandboxing (the security answer)

- OpenShell itself: NVIDIA's published materials (docs.nvidia.com/openshell,
  perspectives.nvidia.com, GTC-DC 2026 coverage) make the general case for
  kernel-level agent containment — Landlock, seccomp, default-deny egress,
  per-binary network scoping; Perplexity/ServiceNow adoption reported. Our use
  is consistent with their thesis; **no found work applies a sandbox to an
  inference-infrastructure-tending agent specifically.**
- No hit anywhere for combining agent sandboxing with cache/inference
  management. The combination appears to be unclaimed territory.

## Claim-by-claim novelty check

| # | Our claim | Verdict |
| --- | --- | --- |
| P | "Agent workloads re-read context; prefix caching is underused; KV pressure is real" | **Anticipated** — Mooncake, KVFlow, Continuum, LMCache all stake this. Cite them; it strengthens the problem statement, doesn't weaken us |
| C1 | Always-on autonomous agent as cache *custodian* (warming/retirement/budgeting on a live engine) | **Not found.** Nearest: AWS agent skill (setup-time only), 2608.14624 (learned in-engine policy), LMCache (automated layer, no agent) |
| C2 | Keeper — a managed warming conversation holding shared prefixes resident | **Not found** as a managed artifact. Provider-side analog is manual TTL refresh (Anthropic); content-hash engines (vLLM/SGLang) make it unnecessary — our keeper is the engine-agnostic technique for conversation-scoped engines |
| C3 | Six-engine behavior matrix with per-engine ground-truth surfaces | **Not found.** "Don't Break the Cache" is the nearest evaluation, but API-level and 3 vendors |
| C4 | Retention capacity ≈ `max_running` slots; cliff at k=8→12 (lab), thrash at 2 slots (prod) | **Not found** as a published empirical claim. Engine-specific (Basalt), small but real |
| C5 | Kernel-caged infra agent (single egress, demonstrated denial, agent continues) | **Pattern is NVIDIA's thesis; the application is not found** |
| C6 | Evidence-backed decision log ({ts, action, evidence, reason}) for cache actions | **Not found** in this space |

## What this means for the submission

1. The problem wave is an **asset, not a threat**: "this is a recognized,
   actively researched problem" is a stronger problem statement than "I
   noticed something weird." Worth one sentence + citations in the post.
2. The differentiation to lead with is the **architecture** (custodian agent +
   cage + receipts), not the problem or the caching idea itself.
3. Optional paste-ready differentiator paragraph:

> None of this is a new idea in isolation — Mooncake, KVFlow, LMCache, and a
> 2026 wave of agentic-serving papers all attack the same waste, and every one
> of them solves it *inside the serving system*: a scheduler, a learned
> eviction policy, a storage tier. The Cache Marshal takes the opposite tack:
> the cache is tended from *outside*, by an autonomous agent, on engines that
> know nothing about it — and because that agent has infrastructure access, it
> lives in a kernel cage with exactly one network exit. The engines don't need
> to know an agent exists. That's the difference between a feature and a
> coworker.

## Deeper-read shortlist (if time allows before Dec 23)

1. **KVFlow** (2507.07400) — closest policy paper; confirm no agent-runtime claim.
2. **Learning Agent Execution for KV-Cache Management** (2608.14624) — closest title.
3. **AWS Agent Toolkit KV-caching skill** — confirm it's setup-time only, so the "always-on custodian" distinction is airtight.