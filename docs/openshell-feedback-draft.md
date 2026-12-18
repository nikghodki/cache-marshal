# OpenShell feedback survey — drafted answers

Survey: https://dev.to/survey/openshell-feedback-survey-9c7dbf60
(Required to WIN the North Pole Security prize / DGX Spark; submit before
Dec 23. Paste-ready answers below, from first-hand experience building the
Cache Marshal on OpenShell 0.1.12, aarch64 DGX Spark.)

---

## Q1. What worked particularly well in your experience with OpenShell?

The enforcement is real and honest. Denials happen at the kernel layer,
instantly, with zero cooperation required from the agent — when I had the
agent try to reach an external host, the connection died with exit 7 and
never left the sandbox, and the agent couldn't talk its way around it because
there was nothing to talk to. Default-deny networking with binary-path
binding is exactly the right primitive: my whole policy is one network rule
(one host:port, four real binary paths) plus two writable filesystem roots,
and that bounded attack surface is provable, not aspirational.

Smaller things that added up: `openshell policy lint` before applying;
network rules updating live on running sandboxes via `policy update`; the
installer's checksummed artifacts and the user-systemd + mTLS gateway that
worked first try on aarch64; and the network-rules documentation, whose
examples were copy-pasteable and matched observed behavior.

## Q2. Where did you encounter friction, and what would you like to see improved?

Three real frictions from building an agent that lives permanently inside a
sandbox:

1. **Platform coverage vs release cadence.** The 0.1.13 release dropped
   arm64 .deb packages. The installer error correctly points to
   `OPENSHELL_VERSION` pinning, but discovering which release last shipped
   packages for my platform took manual GitHub-release archaeology. An error
   hint like "last version with aarch64 packages: 0.1.12" would close the gap.

2. **Workspace-root contract is implicit.** Ordinary container images don't
   pre-create `/sandbox` and `/agent`, so sandboxed agents die on
   `mkdir ... Permission denied` until you build a derived image with those
   roots pre-created and correctly owned. The contract is documented, but a
   reference image (or a documented "your image must provide X, Y, Z"
   checklist with a working example) would turn a debugging session into a
   two-line docker build.

3. **"Effective" policy status is misleading for running workloads.** After
   `openshell policy set` on a live sandbox, status read "Effective" while
   the running process still held its old Landlock domain — filesystem
   changes only bind at process start (recreate), while network rules do
   update live. The docs are consistent about this asymmetry, but the status
   display invites the wrong assumption; a "loaded, pending workload restart"
   state would prevent the confusion.

Nice-to-have: an in-sandbox "why was I denied" event stream (a local log of
policy decisions) would shorten diagnosis loops without weakening the cage.

## Q3. How likely are you to keep building with OpenShell after the hackathon?

**9** — it's already load-bearing: the Cache Marshal runs 24/7 inside an
OpenShell sandbox as its security boundary, and the enforcement model is the
reason I'm comfortable giving an agent infrastructure access at all. The
deduction is for the frictions above, not the core. (Adjust to your honest
number before submitting.)

## Q4. Virtual discussion with the NVIDIA team?

Your call — two honest framings:

- **Yes** if you want to give feedback in person (the three frictions above
  are concrete, reproducible, and come from a real 24/7 deployment — useful
  material), and you're comfortable with NVIDIA contacting you.
- **No thanks** is equally fine; the survey answers above carry the feedback
  regardless.

Note: Q4 has no required/optional marker on the form — answer deliberately
either way.

---

*Reminder: the same two questions appear in the submission's "### OpenShell
feedback" section — SUBMISSION.md carries condensed versions of these
answers. Keep them consistent.*