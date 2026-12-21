# Security Policy

Cache Marshal gives an AI agent operational access to an inference engine and
relies on a sandbox policy to bound what that agent can do. Problems in that
boundary are taken seriously.

## Reporting a vulnerability

Please do not open a public issue for a security problem.

1. Use GitHub's private vulnerability reporting: on the repository page, go
   to **Security → Report a vulnerability**.
2. If that option is not available, open an issue that says only that you
   have a security report, with no details, and a private channel will be
   arranged.

Include what you can of: the affected file or component, the versions of
OpenClaw, OpenShell and the engine involved, steps to reproduce, and the
impact you observed. You should get an acknowledgement within a week.

## Scope

In scope:

- The sandbox policy in `policy/openshell-policy.yaml` — anything that lets
  the agent reach a network destination other than the configured engine, or
  write outside `/sandbox`, `/agent`, `/tmp` and `/dev/null`.
- The tools in `marshal/tools/` and the host-side puller
  `marshal/pull-artifacts.sh` — for example command injection, unsafe file
  handling, or a path that leaks the engine API key.
- The operating rules in `marshal/MARSHAL.md`, where a gap lets a prompt
  injection cause an action the cage does not already stop.
- Secrets or private data committed to this repository by mistake.

Out of scope (please report these upstream):

- Vulnerabilities in OpenClaw, OpenShell, the Linux kernel, Docker, or any of
  the inference engines.
- Findings that require the operator to widen the policy first.

## Supported versions

This is a research prototype. Only the `main` branch is maintained; fixes
land there.

## Deployment notes for operators

- Keep the policy to one network rule, and keep its `protocol: rest`,
  `enforcement: enforce` and `rules` lines: without them the endpoint allows
  every method and path on the engine's port. Pointing the Marshal at a
  different engine is an operator change (policy update and sandbox
  recreation), never something the agent does for itself.
- Engine API keys belong in a file outside version control, mode `600`. The
  repository's `.gitignore` covers the default key file names.
- Target a lab engine. The probe batteries are load tests by design.
