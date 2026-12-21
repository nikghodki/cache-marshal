---
name: Engine validation
about: Results from running the probe battery against an engine, new or already listed
title: "Engine validation: <engine> <version>"
labels: engine
assignees: ""
---

## Engine

- Engine and version:
- Model and quantisation:
- Hardware:
- How the engine was launched (flags that affect caching, slots, context):

## Probe output

```text
<!-- Output of: python3 marshal/tools/probe.py
     Remove API keys and any hostnames you do not want published. -->
```

## Ground-truth surface

<!-- Where does this engine report cache reuse? Tick all that apply. -->

- [ ] `cached_tokens` in the usage field
- [ ] Prometheus metrics (which counters?)
- [ ] Server log lines only (what do they look like?)
- [ ] None found

## What you observed

<!-- Identical one-shot, continuation, shared prefix, retention over idle
     time, behaviour under interleaving. Anything that differs from the
     engines in docs/portability.md is the interesting part. -->

## Will you send a pull request?

- [ ] Yes — raw JSON in `results/results_<engine>.json` and an entry in `docs/portability.md`
- [ ] No — sharing the data for someone else to pick up
