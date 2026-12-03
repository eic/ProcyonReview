# Review rubrics

Each file here is the prompt for one review agent. A PR is reviewed by several independent
agents, each judging a single angle. An agent's full prompt is `_common.md` (the shared
protocol) followed by its angle file.

Agents run only after CI is green, so the mechanical layer is already satisfied and no agent
re-checks it. What that layer establishes is stated to the agents by the runner, not assumed by
the rubrics; see [`../docs/mechanical-layer.md`](../docs/mechanical-layer.md).

## The angles

The table is in review order: a `block` halts the round, so the block-capable integrity angles
run first, the likeliest to block earliest.

| Rubric | Question | Can block? |
| --- | --- | --- |
| [`correctness`](correctness.md) | Is each number the quantity the plan defines? | yes |
| [`reproducibility`](reproducibility.md) | Does every result regenerate from the pinned inputs alone? | yes |
| [`scope`](scope.md) | Is this on an active plan, and a single topic? | yes |
| [`bias`](bias.md) | Was any choice made with the result in view? | yes |
| [`statistics`](statistics.md) | Is every uncertainty and statistical test valid? | yes (invalid by construction) |
| [`reuse`](reuse.md) | Does it use the stack and the shared library instead of rebuilding them? | yes (outright duplication) |
| [`attribution`](attribution.md) | Does it credit its methods, inputs, data and code, checkably? | yes (clear missing or fabricated credit) |
| [`systematics`](systematics.md) | Are the plan's systematic sources complete and evaluated as specified? | no |
| [`validation`](validation.md) | Would the PR's tests and checks catch a fault? | no |
| [`workflow-design`](workflow-design.md) | Declared rules, testable code, numbers from the plan, right home? | no |
| [`nomenclature`](nomenclature.md) | Conventional names; plan identifiers verbatim; units? | no |
| [`documentation`](documentation.md) | Accurate, and claiming no more than the tables support? | no |
| [`presentation`](presentation.md) | Do tables and figures stand alone and label what they are? | no |

Blocking angles are integrity checks: a fault there means the result cannot be trusted or does
not belong. The rest use `request_changes` for fixable issues.

## How the angles divide the work

Several angles look at the same code and ask different questions of it. The boundaries:

| Subject | Whose question |
| --- | --- |
| Is the central value the plan's quantity? | `correctness` |
| Is its uncertainty computed validly? | `statistics` |
| Are the right systematic sources varied, by the right amount, through the right chain? | `systematics` |
| Could the choice of cut, bin or method have been tuned on the result? | `bias` |
| Does a check exist that would have caught the error? | `validation` |
| Can the check fail at all? | `correctness` (vacuity) and `validation` (evidence) |
| Would another person get the same number? | `reproducibility` |
| Is a typed-in number a hidden input? | `reproducibility`; in a note's prose, also `documentation` |
| Does the plan ask for this? | `scope` |
| Is a name or a unit wrong? | `nomenclature`; a wrong unit *conversion* is `correctness` |
| Does the text claim more than the table shows? | `documentation` |
| Does the table or figure label what it is? | `presentation` |

## Relation to the EpsilonEridani rubrics

These rubrics follow the design of
[EpsilonEridaniReview](https://github.com/eic/EpsilonEridaniReview): independent single-angle
agents, an adversarial stance towards the author, evidence for every finding, and blocking
reserved for integrity. The angles differ because the object differs.

| EpsilonEridani | Procyon | What changed |
| --- | --- | --- |
| `correctness` | `correctness` | From "does the statement say the right mathematics" to "is the number the plan's quantity". |
| — | `reproducibility` | New. There is no proof kernel; regeneration from pins is the mechanical truth, and hidden inputs are how it is defeated. |
| — | `bias` | New. A proof cannot be tuned to its conclusion; an analysis can. |
| — | `statistics`, `systematics` | New. The uncertainty is part of the result. |
| — | `validation` | New. Stands where the kernel stood: what would have caught an error. |
| `scope` | `scope` | Roadmap targets become plan targets; a plan must be active. |
| `reuse` | `reuse` | The upstream libraries become the software stack and the shared library. |
| `attribution` | `attribution` | Adds data and generator citation, and checking that citations exist. |
| `api-design`, `generality`, `placement` | `workflow-design` | Merged: the interface of an analysis is its workflow. |
| `naming` | `nomenclature` | Physics notation and plan identifiers instead of theorem names. |
| `documentation` | `documentation` | Adds the analysis note and the kind-of-result statement. |
| `proof-quality` | — | No counterpart. |
| — | `presentation` | New. Tables and figures are the published surface. |
