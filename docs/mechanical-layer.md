# The mechanical layer

In EpsilonEridani the Lean kernel and CI establish, before any review agent runs, that every
proof is valid; the agents judge only what a machine cannot. Procyon has no kernel. This note
states what its mechanical layer is, so that the rubrics and the humans who maintain them agree
on what the agents may take as given.

## What CI is designed to establish for a PR

| Check | Establishes | Does not establish |
| --- | --- | --- |
| Layout and pin | Every analysis directory corresponds to a plan that is `active` at the commit `plans.lock` pins; that commit lies on the plans repository's `main` and the pin has not moved backward; no binary or generated file is committed; the PR changes nothing under `reference/full/`. | That the analysis implements the plan. |
| Reference regeneration | The workflow's CI entry point runs in the plan's pinned container on the pinned CI sample, and the tables it writes equal the committed `reference/ci/` tables within the declared tolerance. | That the tables are right; that the full run behaves the same; that no undeclared input was read. |
| Tests | The unit tests of the shared library and of each analysis pass. | That the tests test anything. |
| Lint | Static checks of the Python code. | — |

After a merge, the project's trusted pipeline runs the full workflow on the complete datasets,
writes `reference/full/`, and evaluates each target's acceptance criteria from the plan's
`analysis.yaml` against the acceptance quantities the workflow emitted. Authors never write
under `reference/full/`.

## What the agents are told

The rubrics do not hard-code the list above. `_common.md` tells each agent to rely on exactly
what the runner's CI-status block reports and to treat anything the block does not state as not
established. The block is therefore generated from the checks that actually ran on the reviewed
head (`runner/checks.py`; [`engine-integration.md`](engine-integration.md)): it lists the name
and conclusion of every check GitHub reports on that commit, and nothing a check did not
conclude. This matters while the layer is being built: which checks are live is recorded in the
code repo's README, and an agent must not be told that a check ran when it did not.

In the code repository's CI the rows above are two kinds of check. `build` runs the lint, the
tests and the layout-and-pin check; `reproduce (<Area>/<Name>)`, one per analysis, is the
reference regeneration. The block names `build` and its conclusion without saying what it runs:
an agent that needs to know reads the workflow file in the code checkout. For the tables it is
explicit, because `_common.md` gives the `reference/ci/` tables of an analysis the standing of
CI-verified output only when the block states that CI regenerated them and found them equal, and
of an author's claim otherwise. The block states that for an analysis only when its `reproduce`
check passed on the reviewed head, and not at all for a pull request that changes files outside
the AI-owned paths, since such a pull request can change what the checks run.

## Why the rubrics differ from EpsilonEridani's

A proof that compiles is correct; only its statement can be wrong. A workflow that runs is not
thereby correct in any respect. Three consequences shape the rubrics:

- `correctness` has more to do. It reads the computation itself, not only its specification.
- `reproducibility`, `bias`, `statistics` and `validation` exist because the failures they look
  for have no counterpart in a proof: a hidden input, a choice tuned on the outcome, an invalid
  uncertainty, a check that cannot fail.
- The agents are read-only and cannot execute the workflow. Everything they judge, they judge
  from the code, the plan and the CI-regenerated text tables. A rubric must never ask an agent
  for something it could only know by running code.
