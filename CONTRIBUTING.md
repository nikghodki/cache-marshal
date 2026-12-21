# Contributing

Thanks for considering a contribution. The highest-value contributions are
**new engine validations** — the Marshal's tools are engine-portable but its
knowledge is not, so every engine someone maps makes the project better for
the next person.

By participating you agree to follow the
[Code of Conduct](CODE_OF_CONDUCT.md). Security problems go through
[SECURITY.md](SECURITY.md), not public issues.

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
5. **No secrets in the repository.** Engine keys are read from a file at run
   time (`MARSHAL_API_KEY_FILE`); key files, `.env` files and runtime state
   are gitignored. Scrub tokens, hostnames you do not want published, and
   personal paths from anything you add to `results/`.

## Dev setup

- Python 3.11+. The tools in `marshal/tools/` and the probe scripts use the
  standard library only. The one exception is `probes/make_figures.py`, which
  needs matplotlib and never runs in the sandbox.
- For live runs: OpenClaw (Node ≥ 26.12) and OpenShell v0.1.12 — see
  [docs/runbook.md](docs/runbook.md) for the install sequence, including the
  version pin that matters and the 25-item pitfall catalog.
- Docker, for the lab engines.

## Run the probes against your engine

```bash
export MARSHAL_ENGINE=http://your-engine:8000
# optional: export MARSHAL_API_KEY_FILE=/path/to/key   (omit = no auth header)

python3 marshal/tools/probe.py --quick   # pair + continuation ratios
python3 marshal/tools/probe.py           # full battery: adds the shared-prefix probe
python3 marshal/tools/metrics.py         # engine-family metrics, auto-detected
python3 marshal/tools/keeper.py start && python3 marshal/tools/keeper.py status
```

`probe.py` saves its results to `marshal/tools/last_probe.json`.

Ground truth differs per engine: usage `cached_tokens` (4 of the 6 validated),
Prometheus counters (vLLM, NInfer), or server-log lines only (SGLang). The
battery reports which surface your engine has and never guesses.

The scripts in `probes/lab/` are the deeper Basalt experiments (the E-series
and S-series in [docs/cache-behavior-model.md](docs/cache-behavior-model.md))
and the scale ladders. They are wired to the authors' lab: engine address,
model name and key path are constants at the top of each file. Read the
header and adjust them before running one anywhere else.

## Add an engine family

1. **Metrics**: add a family branch in `marshal/tools/metrics.py` (~40 lines —
   parse the engine's Prometheus dialect or usage fields; degrade to `raw`
   with health passthrough when unknown).
2. **Budget**: add floors for the family in `marshal/tools/budget.py`
   (headroom, slot pressure, reuse).
3. **Keeper**: note any unload-timer caveat (e.g., Ollama's `keep_alive` must
   be ≥ the refresh interval) in `docs/portability.md`.
4. **Validate**: run the full `probe.py` battery, copy
   `marshal/tools/last_probe.json` to `results/results_<engine>.json`, and
   add the engine to the matrix and the per-engine notes in
   `docs/portability.md`.
5. **Figures** (optional): `probes/make_figures.py` renders the matrix and
   comparison plots from `results/`.

## Pull requests

- One concern per PR.
- Behavior claims need probe output or a raw JSON — the review bar is
  "show me the numbers," not "trust me."
- Keep the sandbox policy minimal: filesystem roots + one network rule with
  explicit method and path rules. If a change wants a second egress or a new
  route, that's a design conversation, not a PR.
- Regenerate figures if you change plotting code (`python3 probes/make_figures.py`).
- Run the basic checks before you push:

  ```bash
  python3 -m py_compile marshal/tools/*.py probes/*.py probes/lab/*.py
  sh -n marshal/pull-artifacts.sh
  ```

## Reporting bugs and asking questions

Open an issue using one of the templates. For a bug, include the engine and
its version, the command you ran, and the full output — the tools print what
they measured, and that output is usually the whole diagnosis.

## License

By contributing, you agree that your contributions will be licensed under
the [MIT License](LICENSE).
