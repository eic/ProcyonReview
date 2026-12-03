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

Reviewers run only after a PR's CI is green. Each PR is then judged by several independent
agents, one per angle, which post `approve` / `request_changes` / `block` verdicts with evidence.
Only the integrity angles may block, and a `block` halts the round: blocked work gets reworked or
abandoned, so the remaining rubrics wait until the block clears.

The agents are read-only. They cannot run the workflow, so everything they judge they judge from
the code, the plan, and the committed text tables of the CI sample; see
[`docs/mechanical-layer.md`](docs/mechanical-layer.md) for what they may take as given.

## Rubrics

Each agent's prompt is [`rubrics/_common.md`](rubrics/_common.md) followed by its angle file.
[`rubrics/README.md`](rubrics/README.md) lists the thirteen angles in review order, says which can
block, and draws the boundaries between them.

## The engine

This repository contains no review engine. The rubrics are written to the prompt and output
contract of the engine in [EpsilonEridaniReview](https://github.com/eic/EpsilonEridaniReview);
[`docs/engine-integration.md`](docs/engine-integration.md) lists the options that already point
that engine at Procyon and the changes it still needs before it can review a Procyon PR.

## Changing a rubric

A rubric is a prompt that many reviews will run against, so a change is judged by its effect on
reviews, not by how it reads. Say in the pull request which reviews motivated the change: a
fault that was missed, a finding that was wrong, two angles that contradicted each other. Keep
the two tables of `rubrics/README.md` current; the `tests` check fails when the angle table and
the rubric files disagree.

```bash
python3 -m pytest -q tests
```

## Status

- `rubrics/` — the per-angle prompts. Written; not yet exercised on a real pull request, because
  no Procyon analysis exists yet. Expect them to change once they are.
- `docs/mechanical-layer.md` — what CI is designed to establish before review. The checks
  themselves live in the code repo, whose README records which are live.
- `docs/engine-integration.md` — the open work on the engine side.
