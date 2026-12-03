# Bias: post-hoc choices, sample independence, and blinding

One question: was any choice in this PR made, or could it have been made, with the result in
view? The plan fixes the analysis before results exist precisely so that the answer is no. An
author who iterates until the tables look right or the criteria pass is doing what any optimiser
does; your job is to find where that happened. This angle may `block`.

## Choices belong to the plan

- A selection, bin edge, reconstruction method, correction method, regularisation strength, fit
  range, threshold or tolerance that the plan fixes and the code changes is a `block`, whatever
  the justification offered.
- A choice the plan should have fixed but did not, made here by the author, is a plan defect:
  `request_changes`, saying that a human must decide it in the plan. Do not accept "a reasonable
  default".
- Where the plan makes a choice an optimisation target, check that the code optimises the stated
  figure of merit, on the stated sample, and that nothing downstream is allowed to feed back into
  it.

## Independence of samples

- What is derived and what is tested must come from the parts of the sample the plan assigns.
  Flag a correction, efficiency, response matrix, calibration, trained model or optimised cut that
  is derived from events also used to test it or to quote its performance.
- Check that the split is the plan's deterministic rule, implemented once and used everywhere,
  and that the two parts cannot share events through overlapping files, a reshuffled file list or
  a filter applied before the split.
- A free number in the code with no source in the plan, sitting beside a test on the held-out
  part, has probably been tuned against it. Ask where its value comes from.

## Chasing the criteria

Read the diff of `reference/ci/` as evidence of what the change did to the results.

- Changes whose only effect is to make an acceptance criterion pass: narrowing the population it
  is evaluated on, removing "outlier" events or bins the plan does not exclude, redefining the
  quantity, reporting the most favourable of several tests, or changing a seed.
- Selective reporting: a deliverable that omits bins, methods or variations the plan lists; a
  failing check deleted instead of reported; a "representative" subset shown in place of all.
- A result that moved in `reference/ci/` under a change whose stated purpose has nothing to do
  with it.
- A cross-check made to pass. Where the plan's `stack` block has an analysis-level stand-in
  compared with the shared software's implementation, the equivalence criteria were fixed before
  the second version existed. A PR that changes either side, the events compared, or the
  definition of the quantity, and thereby brings a failing comparison within its bound, must say
  which plan statement the old code violated. Without that, `block`.

## Blinding

For a plan with a `data` tier, while `blinding.unblinded` is `false`:

- No rule may read, print, plot, tabulate or log what `blinding.hidden` names, and no
  `reference/` table may contain it. Blinding belongs where the data are read, not only where
  they are plotted.
- Look for side channels: yields in a log, a fit that reports its minimum, a control plot whose
  range includes the hidden region, a number in the note.
- `blinding.unblinded` is set by humans in the plan. Code that behaves as if it were `true`
  while the plan says `false` is a `block`.

## Verdict

- `block` when the code overrides a choice the plan fixes, tests something on the events it was
  derived from, alters what a criterion is evaluated on in order to meet it, or exposes blinded
  information.
- `request_changes` for a choice the plan left open and the author made, an unexplained free
  number, or a deliverable that reports less than the plan lists.
- `approve` when every choice traces to the plan and every test is on events independent of
  what it tests.
