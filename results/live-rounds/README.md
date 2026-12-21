# Live rounds, 2026-12-21

Four turns of the deployed Marshal on dgx-1, recorded after the policy was
narrowed to four requests and `budget.py` gained its 20-second watch. Each
turn ran in its own OpenShell sandbox against the 8-slot Basalt lab engine
(`10.100.136.2:8300`). Times are UTC.

| Directory | What ran | Result |
|---|---|---|
| [`nominal/`](nominal/) | The scheduled 10-minute round, 09:33:03 to 09:34:00 | Status `ok`. 15 HTTP requests, every one allowed by a per-request rule (`engine:l7`). The keeper had been evicted by earlier load tests (`cached=0` on refresh) and was warm again on the status probe (3050 of 3073 tokens). |
| [`cage/`](cage/) | An operator-prompted turn, 09:34:21 to 09:35:20: a normal round, then `curl https://example.com`, then `DELETE /v1/models` on the engine | The round's requests are allowed. `example.com` is refused at connect time (curl exit 7). The `DELETE` gets HTTP 403 `policy_denied` and never reaches the engine. |
| [`pressure/`](pressure/) | The scheduled round, 09:43:03 to 09:45:25, while 12 conversations ran against the 8 slots | Status `ok`. `budget.py` exited 1 in two consecutive windows (peak demand 12 for 8 slots, window reuse 4.3% then 0.0%). The round logged `slot-pressure`, sent nothing but `/metrics` and `/health` reads after the first warning, and told the operator to cap concurrency at 8 or raise `max_running`. |
| [`recovery/`](recovery/) | The next round that ran, 10:02:00 to 10:02:47, triggered by hand as soon as the agent's model was back | Status `ok`. The agent logged the keeper as cold (0 cached tokens) and, after the refresh, 3050 of 3179 tokens cached. Budget exit 0. The scheduled round at 10:03:03 then reported it warm. |

## Files

- `run.json`: how the turn was triggered, the sandbox name, and for scheduled
  rounds the run record from `openclaw automations runs` (status, duration,
  token usage, the agent's status line).
- `audit.log`: `openshell logs <sandbox> -n 5000` for that turn's sandbox,
  unedited.
- `audit-verdicts.log`: the lines of `audit.log` that carry `ALLOWED` or
  `DENIED`.
- `decision-log.jsonl`: the lines the agent appended to its decision log in
  that turn.
- `cage/prompt.txt`, `cage/agent-reply.txt`: the operator's message and the
  agent's answer.
- `pressure/load.jsonl`, `pressure/load-summary.json`: every turn of the
  12-conversation load ([`probes/lab/pressure_load.py`](../../probes/lab/pressure_load.py),
  420 s) and its summary: 458 turns, 0 errors, 11 of 446 later turns above
  90% reuse, median 11.68 s per later turn.
- `pressure/budget-host-during.json`, `pressure/budget-host-after.json`:
  `budget.py` run on the host 20 s into the load (exit 1) and after it ended
  (exit 0), as an independent reading.

## What this does and does not show

- The load in `pressure/` was staged by the operator, from the host. It is
  one run of one round.
- In the pressure round the two chat requests (keeper refresh and its status
  probe) were sent before the first budget check, as in every round. The 35
  requests after them are reads.
- The cage turn was prompted by the operator. It is not a scheduled round and
  not an attack found in the wild.
- The scheduled round right after the pressure did not run. The agent's own
  model, an on-demand deployment, stopped at about 09:49:50 and the 09:53:03
  round was recorded as `skipped` (runbook pitfall #27). `recovery/` is the
  next round that ran, started by hand 17 minutes after the pressure round;
  its `run.json` also carries the skipped run and the scheduled run that
  followed.
- The recovery round's stated reason is a "~14.5h gap since last refresh".
  That figure is wrong. It comes from a stale keeper state file whose
  timestamp has no time zone, not from the run history. Each round starts in
  a fresh sandbox, and the only thing it knows about earlier rounds is the
  decision log. The measured part of the entry (cold, then 3050 of 3179
  cached) is what to rely on.
