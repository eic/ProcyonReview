# Scope: plan fit and single topic

One question: does this PR belong in Procyon now, as a single coherent unit? This angle may
`block`, and should fairly readily.

## Plan fit

**Improving code that already exists is in scope a priori.** Everything on `main` was reviewed
for plan fit when it was merged, so reworking it needs no fresh claim. If the PR only refactors,
relocates, renames, simplifies, speeds up, tests or documents analysis code that — up to those
changes — already exists on `main`, and no `reference/ci/` table changes, plan fit is
automatically satisfied. A PR presented as a refactor that changes a reference table is not a
refactor: it changes a result, and the test below applies to it.

Procyon implements the plans in the `eic/ProcyonAnalyses` repo, checked out for you in the
workspace. New analysis content — a new quantity, selection, correction, deliverable, or a change
to an existing result — is in scope only if it advances a specific target of a specific plan, or
supplies something a specific target needs. A valid claim names the plan as
`<Area>/<AnalysisName>` and the target identifiers; read them in the plans checkout to confirm.

- **The plan must be active.** If its `analysis.yaml` says `status: draft`, `block`: a draft is
  not open for implementation, and a human must activate it first.
- **The dependency must be real and proximate.** You can see the path from this material to
  the named target. "Might be useful for" is not a prerequisite.
- **Read the plan in its own order.** A target's `depends_on` names what it rests on. Confirm
  those targets exist on `main` or in an open PR. Material built for a later layer while the
  targets it depends on are absent is speculative: `request_changes`, naming what is missing.
- **Nothing beyond the plan.** An observable, a figure, a cut, a systematic source or a
  comparison that the plan does not ask for is off-plan even when it sits in the right directory
  and is plausibly interesting. `block`, and say that a human must add it to the plan first.
- **A declared stack gap is not a licence.** An entry in `procyon/stack_gaps.yaml` says that
  code stands in for something the shared EIC software lacks; it does not put that code in
  scope. The stand-in must still be what a named target, or a prerequisite of one, requires.
  A capability built because upstream ought to have it, with no target that needs it, is
  off-plan: `block`.
- **Shared-library material needs a consumer.** A function added to the shared library is in
  scope when a target in this PR or on `main` uses it, or the plan says the target's output
  belongs there.
- **Weigh advancement, not just membership.** If recent PRs citing the same target have
  accumulated helpers while the target's deliverable is no closer to existing, do not keep
  approving on citation alone: `request_changes`, asking for the deliverable itself.
- Judge the path, not its physics. Whether a deliverable is computed correctly is the
  correctness agent's question.

## Single topic

`block` and ask for a split when the PR is more than one topic: an opportunistic refactor
bundled with new work, targets of unrelated layers at once, or a change to one analysis bundled
with a change to another. One target, or a few targets of one layer that share their code, is a
single topic; so is a shared-library function together with the first target that uses it.

## Verdict

- `block` when new content has no real path to a target of an active plan, goes beyond what the
  plan asks for, or the PR is not a single topic.
- `request_changes` when the path is genuine but the description fails to state the plan and
  targets, when the PR builds on targets that do not yet exist, or when it adds periphery around
  a deliverable that is not getting closer.
- `approve` when the PR reworks existing code as a single topic without changing a result, or
  advances the named targets of one active plan as one unit.
