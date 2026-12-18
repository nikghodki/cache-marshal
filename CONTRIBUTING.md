# Contributing

Thanks for considering a contribution. The highest-value contributions are
**new engine validations** — the Marshal's tools are engine-portable but its
knowledge is not, so every engine someone maps makes the project better for
the next person.

## Ground rules

1. **Stdlib-only Python** for anything that runs inside the sandbox. No
   dependencies, no pip, no surprises at 3 a.m.
2. **Fail loud.** A broken run must be loud, never quiet data. Tools raise on
   non-200, exit non-zero on budget violations, and print what they measured.
3. **Never fabricate a metric.** If an engine doesn't report cache reuse, the
   tooling says so explicitly (latency proxy, flagged as a proxy) instead of
   inventing a ratio. Every claimed number traces to a probe output or a raw
   JSON in `results/`.
4. **Point at lab engines, not production.** The runbook (§9) has a safe
   lab-engine recipe. Probe batteries are load tests by design.

## Dev setup

- Python 3.11+ (anything in `marshal/` and `probes/` runs on stdlib only).
- For live runs: OpenClaw (Node ≥ 26.12) and OpenShell v0.1.12 — see
  [docs/runbook.md](docs/runbook.md) for the install sequence, including the
  version pin that matters and the 25-item pitfall catalog.
- Docker, for the lab engines.

## Run the probe battery against your engine

```bash
export MARSHAL_ENGINE=http://your-engine:8000
# optional: export MARSHAL_API_KEY_FILE=/path/to/key   (omit = no auth header)

python3 marshal/probe.py --quick        # pair + continuation ratios
python3 probes/lab/lab_battery.py       # full battery (identical/continuation/shared)
python3 marshal/metrics.py              # engine-family metrics, auto-detected
python3 marshal/keeper.py start && python3 marshal/keeper.py status
```

Ground truth differs per engine: usage `cached_tokens` (4 of the 6 validated),
Prometheus counters (vLLM, NInfer), or server-log lines only (SGLang). The
battery reports which surface your engine has and never guesses.

## Add an engine family

1. **Metrics**: add a family branch in `marshal/tools/metrics.py` (~40 lines —
   parse the engine's Prometheus dialect or usage fields; degrade to `raw`
   with health passthrough when unknown).
2. **Budget**: add floors for the family in `marshal/tools/budget.py`
   (headroom, slot pressure, reuse).
3. **Keeper**: note any unload-timer caveat (e.g., Ollama's `keep_alive` must
   be ≥ the refresh interval) in `docs/portability.md`.
4. **Validate**: run the full battery; paste the raw JSON into `results/`
   (name it `results_<engine>.json`) and add a row + per-engine notes to
   `docs/portability.md`.
5. **Figures** (optional): `probes/make_figures.py` renders the matrix and
   comparison plots from `results/`.

## Pull requests

- One concern per PR.
- Behavior claims need probe output or a raw JSON — the review bar is
  "show me the numbers," not "trust me."
- Keep the sandbox policy minimal: filesystem roots + one network rule. If a
  change wants a second egress, that's a design conversation, not a PR.
- Regenerate figures if you change plotting code (`python3 probes/make_figures.py`).

## License

By contributing, you agree that your contributions will be licensed under
the [MIT License](LICENSE).