# The review engine

`runner/` is the engine that runs these rubrics on a pull request: it assembles a read-only
reviewer workspace, dispatches one agent per rubric, reads each verdict through a one-time
marker, and renders the scoreboard and the per-rubric threads. This note says where it came from,
what was changed for Procyon, what was removed, and what is present but not enabled.
[`REVIEWING.md`](../REVIEWING.md) is the user's guide and [`SECURITY.md`](../SECURITY.md) the
threat model.

## Provenance

The engine was copied from [EpsilonEridaniReview](https://github.com/eic/EpsilonEridaniReview) at
commit `64c033894d50fe5b9ec82ca5a227b98a5ba004d3`: `runner/`, the engine tests under `tests/`,
`pyproject.toml`, `REVIEWING.md` and `SECURITY.md`. Commit `4c1e568` of this repository is that
copy, byte for byte, so `git diff 4c1e568 -- runner tests` is the whole adaptation. The upstream
rubrics, workflows, `dependabot.yml` and `docs/merge-sweep-permissions.md` were not copied.

The engine is still dependency-free Python (standard library only; it shells out to `git`, `gh`
and the provider CLIs). It now needs Python 3.11, one minor version more than upstream, because it
reads `plans.lock` and `procyon.toml` with the standard library's `tomllib`.

**The adapted engine has not reviewed a real Procyon pull request.** Everything below was
established by the tests in `tests/` and by reading the code; no agent CLI was run and nothing was
posted.

## What it does by default

| | Default | Override |
| --- | --- | --- |
| Code repository | `eic/Procyon` | `--repo` |
| Plans repository | `eic/ProcyonAnalyses` | `--plans-repo` |
| Rubrics and engine | this repository (`eic/ProcyonReview`): the checkout it runs from, else a cached clone | `--repo-dir`, `--rubrics-sha` |
| Rubric list and order | the angle table of [`rubrics/README.md`](../rubrics/README.md) | `--rubrics` |
| AI-owned paths, guarded files | `analyses/`, `procyon/`; `plans.lock` | `--paths-config`, `--merge-path-prefix`, `--merge-allow-file` |
| Required check, reproduce job | `build`; `reproduce` | `--require-check`, `--reproduce-check` |
| Bot identity | `procyon-review-bot[bot]` | `$PROCYON_REVIEW_BOT`, `post.py --bot-login` |
| Archive | off | `--archive`, `--data-repo` |

The rubric list the table gives today, in review order:

```text
correctness,reproducibility,scope,bias,statistics,reuse,attribution,systematics,validation,workflow-design,nomenclature,documentation,presentation
```

## What was changed

1. **Rubrics come from this repository, and the engine has no list of them.** The default list and
   its order are read from the angle table of `rubrics/README.md` (`runner/rubrics.py`). A row
   whose link does not name its own file, a duplicate, or a listed rubric with no file stops the
   run before anything is dispatched; so does a `--rubrics` name that is not a rubric file. The
   round still halts on a `block`, and the first rubric of the list still runs alone.

2. **The plans checkout.** What upstream called the roadmap repo is the plans repository. The
   reviewer workspace holds it at the commit the PR head pins in `plans.lock` (TOML with exactly
   `repository` and `commit`): `runner/cli.py` reads the lock from the staged PR source, refuses a
   lock that names a repository other than `--plans-repo`, and fetches that one commit. With
   `--plans-dir`, a git checkout is exported at the pinned commit and must hold it; a plain tree
   is copied as it is and no commit is claimed. `--local` uses the local checkout's own `plans/`
   when it holds the pin. The agents are told "the plans checkout at ./plans (commit … of
   eic/ProcyonAnalyses, the commit the PR head pins in `plans.lock`)", or no commit when none was
   verified. The plans commit is recorded as `plans_sha` in the scoreboard's meta block and in the
   round and run records, and an approval is carried to a new head only if it is unchanged.

3. **The CI-status block is built from the checks that ran.** `runner/cli.py` saves GitHub's
   answer to `gh pr view --json headRefOid,statusCheckRollup` and hands the file to the engine;
   `runner/checks.py` turns it into the block, and only if it names the head under review. The
   block lists the name and conclusion of every check on that commit and says that only a check
   listed as passed establishes anything. For each analysis whose `reproduce (<Area>/<Name>)`
   check passed it says that CI regenerated that analysis's `reference/ci/` tables and found them
   equal, which is the sentence `rubrics/_common.md` makes the standing of those tables depend on;
   for a failed, unfinished, skipped or absent one it says the tables are the author's claim. It
   makes no statement about what `build` runs and none about any toolchain. Without a result for
   the head there is no block.

   Two cases go beyond the brief the adaptation was given, because the block is text the agents
   are told to trust. If the pull request changes a file outside the AI-owned paths, or the engine
   was not given the machine-read list of changed paths, the block claims no regeneration:
   Procyon's CI is triggered by `pull_request`, so such a pull request can redefine the checks.
   And check names and file names, which a pull request can choose, are printed only when they
   consist of plain characters.

4. **The Lean and Mathlib machinery is gone**, not switched off; see "What was removed".

5. **Names.** Every marker, schema name, environment variable and path that carried the upstream
   project's name carries `procyon` instead; the list is under "Interface differences". The
   scoreboard marker `<!--procyon-scoreboard-->` and the block `<!--procyon-meta:v1 {...}-->` are
   the ones the code repository's `COORDINATION.md` specifies. The bot login is configuration.

6. **What may merge without a human** (`runner/merge.py`). The rule takes a policy: several path
   prefixes, exact allowed files, the checks that must have passed, and the reproduce job's name.
   The built-in policy is the `[paths]` table of the code repository's `procyon.toml` (`ai_owned`,
   `guarded`), and `--paths-config` reads a trusted copy of that file instead. A pull request is
   mergeable when every rubric is green on the head, the required checks passed on it, every
   changed path is under a prefix or is an allowed file, every `reproduce` check that reported
   passed, and, if it touches `analyses/`, a `reproduce (<Area>/<Name>)` check passed for each
   analysis it touches. Nothing calls this rule yet.

7. **Archiving is off by default.** `--archive` turns record-writing on; there is no default data
   repository, so records stay in `<store>/outbox` until `--data-repo` names one. `--no-archive`
   is still accepted and wins over `--archive`. `--sync-only` with an empty outbox succeeds.

8. **Packaging.** The distribution is `procyon-review`, with console scripts `procyon-review` and
   `procyon-review-costs`.

## Interface differences from `epsiloneridani-review`

Flags, exit codes and output conventions not listed here are as upstream: a review exits 0
whatever the verdicts, an error exits 1 with a `procyon-review: …` line on stderr, and a provider
outage exits 3 with nothing posted.

### `procyon-review` (`runner/cli.py`)

| Upstream | Here |
| --- | --- |
| command `epsiloneridani-review`, `epsiloneridani-review-costs` | `procyon-review`, `procyon-review-costs` |
| `--roadmap-repo` (default `eic/EpsilonEridaniRoadmaps`) | `--plans-repo` (default `eic/ProcyonAnalyses`) |
| `--roadmap-dir` | `--plans-dir` |
| `--no-upstream` | removed |
| `--upstream-dir NAME=PATH` | removed |
| archive on unless `--no-archive` | archive off unless `--archive` (`--shadow` implies it); `--no-archive` kept |
| data repository fixed | `--data-repo` / `$PROCYON_DATA_REPO`, no default |
| `--repo` default `eic/EpsilonEridani` | `eic/Procyon` |
| `--rubrics` default: a list in the engine | the table of `rubrics/README.md` |
| stderr prefix `epsiloneridani-review:` | `procyon-review:` |

### The engine (`runner/review.py`, `runner/merge_from_scoreboard.py`, `runner/post.py`, `runner/archive.py`)

| Upstream | Here |
| --- | --- |
| `--roadmap-path` | `--plans-path`, plus `--plans-repo` and `--plans-sha` |
| `--upstream-path`, `--lean-src` | removed |
| `--ci-build`, `--bump-guard`, `--scope` (one conclusion each) | `--ci-checks-file` (GitHub's check rollup for the head) |
| `--merge-path-prefix` (one prefix, default `EpsilonEridani/`) | repeatable; default `analyses/` and `procyon/` |
| `--merge-allow-file` (default the root module and the two Lake pins) | default `plans.lock` |
| — | `--paths-config`, `--require-check`, `--reproduce-check`, `--analyses-prefix` |
| `merge_from_scoreboard.py --rubrics` default: the engine's list | the table in `--rubrics-dir` (default: this checkout's `rubrics/`) |
| bot login fixed | `post.py --bot-login`, `$PROCYON_REVIEW_BOT` |
| `archive.py sync` pushes to a fixed repository | `archive.py sync --data-repo` |

### Environment variables

`EPSILONERIDANI_REVIEW_DIR`, `_REVIEW_INPROGRESS_TTL`, `_REVIEW_JOBS`, `_CLAUDE_MODEL`,
`_AGY_MODEL`, `_DEEPSEEK_MODEL`, `_MINIMAX_MODEL`, `_GROK_MODEL`, `_PI_TOOLS`,
`_CLAUDE_SPEND_JOURNAL` and `_WORKER_ID` are now `PROCYON_REVIEW_DIR` and so on, with the same
meaning. New: `PROCYON_REVIEW_BOT`, `PROCYON_DATA_REPO`. `runner/sweep.py` reads `MERGE_PREFIXES`
(several, whitespace-separated) where upstream read `MERGE_PREFIX`, and `PATHS_CONFIG`,
`MERGE_ALLOW_FILES`, `REQUIRED_CHECKS`, `REPRODUCE_CHECK`, `ANALYSES_PREFIX`, `RUBRICS_DIR`; it no
longer reads `MAX_HOLD_HOURS`, `MAX_RESERVATIONS` or `RESERVATION_ACTOR`.

### Markers and names

| Upstream | Here |
| --- | --- |
| `<!--epsiloneridani-scoreboard-->` | `<!--procyon-scoreboard-->` |
| `<!--epsiloneridani-meta:v1 {...}-->` | `<!--procyon-meta:v1 {...}-->` |
| `<!--epsiloneridani-rubric:NAME-->`, `<!--epsiloneridani-reply:NAME:through:ID-->` | `<!--procyon-rubric:NAME-->`, `<!--procyon-reply:NAME:through:ID-->` |
| `<!--epsiloneridani-review-in-progress {...}-->` | `<!--procyon-review-in-progress {...}-->` |
| `<!--epsiloneridani-rebase:v1 SHA-->`, `<!--epsiloneridani-merge-stalled:v1 SHA-->` | `<!--procyon-rebase:v1 SHA-->`, `<!--procyon-merge-stalled:v1 SHA-->` |
| verdict marker `EPSILONERIDANI-VERDICT-…` | `PROCYON-VERDICT-…` |
| record schemas `epsiloneridani.run/v1`, `.round/v1`, `.post/v1` | `procyon.run/v1`, `procyon.round/v1`, `procyon.post/v1` |
| `epsiloneridani-review-bot[bot]` | `procyon-review-bot[bot]` |
| `~/.cache/epsiloneridani-review`, `~/.epsiloneridani-rev` | `~/.cache/procyon-review`, `~/.procyon-rev` |

The meta block gains `plans_sha` and `needs`. Its other fields are upstream's: `kind`, `head_sha`,
`merge_base_sha`, `states`, `mode`, `ts`, `replies_through`, `runs` and the provenance fields.
`needs` maps each rubric that holds an adverse verdict with findings to who can act on them, from
the `owner` each finding names (`rubrics/_common.md`): `author`, `plan`, `stack`, `input`,
`environment`, `framework`. It changes no verdict and no merge decision. A worker reads it to
tell a pull request its author can fix from one that waits on something filed in
[ProcyonTracker](https://github.com/eic/ProcyonTracker); a thread shows the same per finding.
`COORDINATION.md` in the code repository shows an example with `overall`, `clean`, `review_id`
and `schema_version`; the engine has never written those, here or upstream. A reader that needs
only `head_sha` and `states`, as that document's procedure does, is served; the example and the
engine should be reconciled by the humans who own them.

## What was removed

- Staging of dependency sources into the reviewer workspace (`direct_dependencies`,
  `--no-upstream`, `--upstream-dir`, `--upstream-path`, `--lean-src`) and the context paragraph
  that listed them.
- Per-rubric reference documents (`RUBRIC_REFERENCES`, `resolve_reference`, the `naming` rubric's
  vendored conventions). No Procyon rubric has one; `nomenclature` reads `CONVENTIONS.md` from the
  plans checkout.
- The CI block that asserted a build, an axiom audit and elaborated proofs.
- The dependency-pin logic: `bump-guard`, the `scope` status, the allowed Lake pin files, and the
  merge-queue reservation for pin-moving pull requests (`runner/queue_reservation.py` and the
  reservation half of `runner/sweep.py`).
- The built-in rubric list, and `merge_from_scoreboard.py`'s fallback that read rubric states
  from the rendered table of a scoreboard without a meta block.
- `runner/REDESIGN.md`, an upstream design note.
- The tests of all of the above, and the tests that read the text of upstream's workflows.

## What is not enabled

None of upstream's five workflows was ported. Each needs something Procyon does not have, and a
workflow that cannot work is worse than none.

| Upstream workflow | What it would need | State here |
| --- | --- | --- |
| `review.yml` (review on green CI or `/review`) | a GitHub App with tokens for two repositories, metered provider API keys, a decision to spend them | not present; reviews are run from a command line |
| `merge-only.yml` (merge from the scoreboard) | a GitHub App that may merge in the code repository, a merge queue on its `main` | not present; `runner/merge_from_scoreboard.py` is adapted and tested but has no caller |
| `merge-sweep.yml` (re-drive evicted pull requests) | the same App and merge queue | not present; `runner/sweep.py` likewise |
| `shadow-review.yml` (A/B arms) | provider API keys and a data repository | not present; `--shadow` exists on the command line and leaves its records in the outbox |
| `publish.yml` (PyPI) | a PyPI project and trusted publisher | not present; install from git |

Also not enabled:

- **The review bot.** `procyon-review-bot[bot]` is a default login, not an existing App. With
  `--post`, comments are made under the operator's own login.
- **Automatic merging.** The rule exists (item 6); no workflow applies it, and the code repository
  would have to call it from its own workflow, with a trusted copy of `procyon.toml`.
- **The archive.** There is no Procyon data repository. `procyon-review-costs` can read the local
  store; its canonical `data` source has nothing to read.
- **The `review-budget-spent` label.** The engine writes the budget signal to a file when asked
  (`--budget-file`); turning it into the label was a workflow step upstream.
- **Meta-review of the rubrics.** Nothing here measures whether a rubric change improved reviews.

## Limits and decisions to revisit

- **Nothing merges without a passed `reproduce` check if any reported.** The rule refuses a pull
  request when any reproduce check on the head is not `success`, including the skipped job GitHub
  reports when the code repository lists no analysis or its `analyses` job failed. This is
  stricter than "a pull request touching `analyses/` needs its reproduce checks": a change to
  `procyon/` that breaks an analysis's reproduction must not merge on review alone. The cost is
  that, while no analysis exists, no pull request is mergeable by the rule.
- **The engine does not check that the pinned plans commit lies on the plans repository's
  `main`.** The code repository's `build` check does, and the block reports that check. See
  `SECURITY.md`.
- **The merge rule takes a scoreboard from any commenter**, as upstream does; `COORDINATION.md`
  tells readers to keep only the canonical reviewer's. See R7 in `SECURITY.md`.
- **`rubrics_version`** fingerprints every `*.md` of `rubrics/`, including the README, so an edit
  to the README's tables also ends the carrying of approvals to new heads.
- **Upstream's worker calls the CLI with `--codex-model`**, which the CLI does not define, here or
  upstream. A Procyon worker has to match the flags listed above, not that call.
- **`runner/pr_diff.py`'s byte-for-byte agreement with `gh pr diff`** was measured upstream on its
  own repository, not on Procyon.
- Provider and model names, prices and defaults (`runner/pricing.py`, `runner/prices.json`) are
  upstream's, unchanged.

## What the rubrics rely on

- A read-only workspace with the code at the PR head and the plans checkout at the pinned commit.
- The PR description, marked as untrusted.
- A CI-status block that is trusted and states only what GitHub reported (item 3).
- The one-time verdict marker and the JSON output contract.
- Halting the round on a `block`, with the first rubric of the list run alone.

## Tests

`.github/workflows/tests.yml` byte-compiles the engine, runs `tests/test_rubrics.py` with pytest,
and runs every other `tests/test_*.py` as a script, on Python 3.11 and 3.13.

```bash
python3 -m pytest -q tests/test_rubrics.py
for t in tests/test_*.py; do [ "$t" = tests/test_rubrics.py ] || python3 "$t" || echo "FAILED $t"; done
```

The tests written for the adaptation are `test_checks.py` (reading the checks, the block's text
for passed, failed, unfinished, skipped and missing checks, the gate), `test_review_context.py`
(what the engine puts in a prompt), `test_rubric_order.py`, `test_merge_policy.py`,
`test_markers.py` and `test_prompt.py`; `test_cli.py`, `test_local_review.py`, `test_sweep.py` and
`test_patch_digest.py` were ported and extended for the plans pin, the archive default and the
policy. All of them stub the model and GitHub.
