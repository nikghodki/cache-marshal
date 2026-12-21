## What this changes

<!-- One concern per pull request. -->

## Evidence

<!-- Behaviour claims need probe output or a raw JSON in results/.
     Paste the relevant output or link the file. -->

## Checklist

- [ ] `python3 -m py_compile marshal/tools/*.py probes/*.py probes/lab/*.py` passes
- [ ] `sh -n marshal/pull-artifacts.sh` passes
- [ ] Anything that runs inside the sandbox still uses the standard library only
- [ ] No keys, tokens or personal paths in the diff or in added result files
- [ ] The sandbox policy still has exactly one network rule, or the change was discussed first
- [ ] Figures regenerated if plotting code or the underlying results changed
- [ ] Docs updated where behaviour, paths or commands changed
