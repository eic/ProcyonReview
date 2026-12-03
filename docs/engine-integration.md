# Running these rubrics with the EpsilonEridaniReview engine

This repository holds rubrics only. The review engine — the runner that assembles a reviewer
workspace, dispatches one agent per rubric, reads verdicts through a one-time marker, and posts
the scoreboard — is the one in
[EpsilonEridaniReview](https://github.com/eic/EpsilonEridaniReview). The rubrics keep the
engine's contract: an agent prompt is `rubrics/_common.md` followed by `rubrics/<name>.md`, and
the output is the engine's JSON verdict object.

The engine is not yet project-neutral. The list below is what stands between it and Procyon,
found by reading the engine at commit `64c033894d50fe5b9ec82ca5a227b98a5ba004d3`. None of these
changes has been made; they are for the engine's maintainers.

## Already parametrised

| What | Where | Value for Procyon |
| --- | --- | --- |
| Code repository | `runner/cli.py` `--repo` | `eic/Procyon` |
| Specification repository | `runner/cli.py` `--roadmap-repo` / `--roadmap-dir` | `eic/ProcyonAnalyses` |
| Rubric subset and order | `runner/cli.py` `--rubrics` | the list below |
| Upstream source staging | `runner/cli.py` `--no-upstream` | set; Procyon has no upstream dependency manifest to stage from |
| Archive | `runner/cli.py` `--no-archive` | set until a Procyon data repository exists |
| Auto-merge path prefix | `runner/review.py` `--merge-path-prefix`, `--merge-allow-file` | see item 6 |

The rubric list, in review order:

```text
correctness,reproducibility,scope,bias,statistics,reuse,attribution,systematics,validation,workflow-design,nomenclature,documentation,presentation
```

## Changes the engine needs

1. **Rubrics from a separate repository.** `resolve_repo_dir` (`runner/cli.py`, lines 125–148)
   requires one checkout that contains both `rubrics/` and `runner/review.py`, and
   `REVIEW_REPO` (line 45) is fixed to `eic/EpsilonEridaniReview`. `runner/review.py` already
   accepts `--rubrics-dir` and `--rubrics-repo`; the CLI needs to expose them, and
   `engine_at` (shadow arms pinned by `--rubrics-sha`) needs to pin the two repositories
   separately. Until then a run needs a directory assembled from this repository's `rubrics/`
   and the engine's `runner/`, passed as `--repo-dir`.

2. **The default rubric list.** `DEFAULT_RUBRICS` (`runner/review.py`, line 34) is the
   EpsilonEridani list. It should be read from the rubrics directory (the table in
   `rubrics/README.md` is in review order and is checked by this repository's tests), so that a
   run without `--rubrics` cannot dispatch rubrics that do not exist here.

3. **The CI-status block.** `ci_status_block` (`runner/reviewers.py`, lines 214–226) tells
   every agent that the commit passed the Lean build and the axiom audit, and that "every proof
   in this diff elaborates". For Procyon that text is false and would mislead the agents;
   `_common.md` here instructs them to rely on exactly what the block reports. The block must be
   built from the names and conclusions of the checks that ran on the reviewed head
   (see [`mechanical-layer.md`](mechanical-layer.md)). **This is the one change without which
   the engine must not be run with `--ci-build success` on Procyon.**

4. **Per-rubric reference documents.** `RUBRIC_REFERENCES` (`runner/reviewers.py`, line 240)
   maps the rubric named `naming` to `references/naming-conventions.md` and fails if the file is
   absent. The corresponding rubric here is named `nomenclature`, which avoids the collision; it
   reads `CONVENTIONS.md` from the plans checkout instead of a vendored copy. The mapping should
   move into the rubrics directory.

5. **Markers and identities.** The scoreboard, rubric-thread, reply, meta and in-progress
   markers (`runner/render.py`, `runner/post.py` lines 26–28 and 208–209, `runner/cli.py`
   lines 60–62) and the bot identity `epsiloneridani-review-bot[bot]` are fixed strings.
   Procyon's coordination contract specifies `procyon-` markers, so the prefix and the bot login
   need to be configuration.

6. **What may auto-merge.** `--merge-path-prefix` takes one prefix (default `EpsilonEridani/`),
   and `--merge-allow-file` and `--bump-guard` encode EpsilonEridani's dependency pins. Procyon's
   AI-owned paths are two directories (`analyses/` and `procyon/`; see `[paths]` in the code
   repo's `procyon.toml`), so the option must accept several prefixes. Its one guarded file is
   `plans.lock`, whose forward-only rule is enforced by the code repo's own `build` check, so the
   EpsilonEridani-specific bump-guard logic must be optional. `runner/sweep.py` (`MERGE_PREFIX`,
   line 58) and `runner/merge_from_scoreboard.py` (line 159) carry the same default.

7. **The build check's name.** `ci_build_status` (`runner/cli.py`, lines 173–193) looks for a
   check or status named `build`. Procyon's CI job is named `build` to match; the name should
   nevertheless be configuration.

8. **Workspace wording.** The base context (`runner/review.py`, lines 1102–1104) calls the
   specification checkout "the roadmap repo". The rubrics here say "the plans checkout"; the
   agents will cope, but the wording should come from configuration.

## What the engine provides that these rubrics rely on

- A read-only workspace with the code at the PR head and the plans repository.
- The PR description, marked as untrusted.
- A CI-status block that is trusted and accurate (item 3).
- The one-time verdict marker and the JSON output contract.
- Halting the round on a `block`, with the first rubric of the list run alone.
