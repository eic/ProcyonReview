# Procyon Review

The review rubrics for [Procyon](https://github.com/eic/Procyon), an AIs-welcome collection of
EIC physics analyses that run in a pinned, reproducible environment. Humans own these rubrics;
AIs author the analysis code; the human analysis plans live in
[ProcyonAnalyses](https://github.com/eic/ProcyonAnalyses).

Procyon applies the method of [EpsilonEridani](https://github.com/eic/EpsilonEridani) — human
direction, AI implementation, adversarial AI review against human rubrics — to physics analysis.
These rubrics are to an analysis what an internal review committee is to an analysis note, except
that they run on every pull request.

## How review works

Reviewers are meant to run only after a PR's CI is green. The engine does not enforce that; it
tells the agents which checks ran on the reviewed commit and how each concluded. Each PR is judged
by several independent agents, one per angle, which post `approve` / `request_changes` / `block`
verdicts with evidence. Only the integrity angles may block, and a `block` halts the round:
blocked work gets reworked or abandoned, so the remaining rubrics wait until the block clears.

The agents are read-only. They cannot run the workflow, so everything they judge they judge from
the code, the plan, and the committed text tables of the CI sample; see
[`docs/mechanical-layer.md`](docs/mechanical-layer.md) for what they may take as given.

## Rubrics

Each agent's prompt is [`rubrics/_common.md`](rubrics/_common.md), the pull request's context, and
then its angle file.
[`rubrics/README.md`](rubrics/README.md) lists the thirteen angles in review order, says which can
block, and draws the boundaries between them.

## The engine

`runner/` is the review engine: it builds the read-only workspace (the code at the PR head and the
plans at the commit that head pins), tells the agents which CI checks ran and how each concluded,
dispatches one agent per rubric, and renders the scoreboard. It was copied from
[EpsilonEridaniReview](https://github.com/eic/EpsilonEridaniReview) and adapted to Procyon;
[`docs/engine-integration.md`](docs/engine-integration.md) records what changed, what was removed
and what is not enabled. It runs from a command line ([`REVIEWING.md`](REVIEWING.md)):

```bash
procyon-review 42            # review pull request 42 of eic/Procyon and print the verdicts
procyon-review 42 --post     # also post them, under your own GitHub login
```

No workflow runs it, there is no review bot, and nothing merges automatically.
[`SECURITY.md`](SECURITY.md) is the threat model.

## Changing a rubric

A rubric is a prompt that many reviews will run against, so a change is judged by its effect on
reviews, not by how it reads. Say in the pull request which reviews motivated the change: a
fault that was missed, a finding that was wrong, two angles that contradicted each other. Keep
the two tables of `rubrics/README.md` current; the `tests` check fails when the angle table and
the rubric files disagree.

```bash
python3 -m pytest -q tests/test_rubrics.py
```

The engine's own tests are the other files of `tests/`, each a script:

```bash
for t in tests/test_*.py; do [ "$t" = tests/test_rubrics.py ] || python3 "$t" || echo "FAILED $t"; done
```

## Status

- `rubrics/` — the per-angle prompts. Written; not yet exercised on a real pull request, because
  no Procyon analysis exists yet. Expect them to change once they are.
- `docs/mechanical-layer.md` — what CI is designed to establish before review. The checks
  themselves live in the code repo, whose README records which are live.
- `runner/` — the engine, adapted and covered by tests that stub the model and GitHub. It has
  not yet reviewed a real Procyon pull request.
- `docs/engine-integration.md` — what the engine is, and what is not enabled: the review bot,
  review and merge workflows, the archive.
