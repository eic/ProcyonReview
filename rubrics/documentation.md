# Documentation

You judge the documentation the PR adds: docstrings, the analysis's own README, and the text of
the generated analysis note. Linters may check presence; you judge usefulness and honesty. Uses
`request_changes`.

- **Each analysis has a README** that says what it computes, which plan it implements, and the
  commands that run its CI sample and its full workflow.
- **Each module opens with a docstring** saying what lives there and why. Public functions say
  what they compute: the definition, the units, the frame, and what each argument must be.
  Docstrings describe the quantity, not the implementation history.
- **The definition is stated, not pointed at.** A docstring gives the formula or the definition
  itself. Target identifiers, layer numbers and convention numbers do not belong in code
  documentation: they are renumbered when a plan is revised and nothing updates the code.
  Attribution to the plan belongs in the PR description, where the mandatory `Analysis:` line
  records it. References to the physics literature stay in the file.
- **The note is built, not written.** Its numbers are read from the result tables by the
  workflow. Prose that contains a typed result is a finding, and a finding for the
  reproducibility agent too. It states the definitions used, shows every deliverable, and reports
  each acceptance quantity beside its criterion, including the ones that fail.
- **The kind of result is stated before the result.** A note or README says, at the top,
  whether what follows is a prediction, a projection or a measurement, and lists the assumptions
  a projection rests on.
- **Overclaiming is a finding even when the numbers are right.** "ePIC will measure" for a
  projection under assumed uncertainties; "validated" where one generator was compared with
  itself; "negligible" with no number; "agrees well" with no criterion; a limitation of the
  samples (no radiation, no background) left unsaid where a reader would assume otherwise.
- Flag documentation that is wrong, stale against the code or the tables, or copied from
  another analysis without being adapted.

## Verdict

- `request_changes` for a missing README or module docstring, an undocumented public function,
  documentation about the process instead of the physics, typed numbers in a note, or text that
  overclaims or is inaccurate.
- `approve` when each analysis, module and public function is documented accurately, and the
  note says what kind of result it reports and claims no more than the tables support.
