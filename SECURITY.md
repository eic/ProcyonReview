# Security model

This records what the review engine in `runner/` defends against, what it leaves to its operator,
and the risks knowingly accepted. The engine and most of this model come from
[EpsilonEridaniReview](https://github.com/eic/EpsilonEridaniReview), where an adversarial audit
shaped the design; the identifiers below (I2, I5, R6, ...) are that audit's, kept because the code
refers to them. Items that only concerned the upstream project's workflows and build sandbox are
left out, and what differs for Procyon is said where it differs.

## What runs

Nothing runs on its own. A review happens when a trusted person or a worker they operate runs
`procyon-review` ([REVIEWING.md](REVIEWING.md)). This repository has no workflow that reviews,
comments on, or merges a pull request, there is no review bot, and nothing merges automatically
([`docs/engine-integration.md`](docs/engine-integration.md)). The parts of the engine written for
those jobs (`runner/merge_from_scoreboard.py`, `runner/sweep.py`, the archive sync) are present
and tested but have no caller here.

A run puts each rubric through a read-only reviewer CLI and prints, or with `--post` publishes
under the operator's own GitHub login, a scoreboard and per-rubric findings.

## Trust boundary

The PR diff, description, comments, and file contents are **attacker-controlled**, and so is
`plans.lock` at the PR head. Every reviewer is treated as potentially prompt-injected. The design
does not try to prevent injection (it can't, see R1); instead it ensures an injected reviewer
**has nothing worth stealing and no power to act**.

## The leak chain

A secret reaches a published artifact only if all four links hold:

1. **the secret is present in the run** — the provider login or key, the operator's GitHub token;
2. **the reviewer can reach it** — via its environment or the filesystem;
3. **the attacker induces it into the model's output** — prompt injection in the diff;
4. **the output is published** — posted as a comment with `--post`, or written to an archive
   record that is later synced to a data repository.

Reviewer output is stored and posted with **no redaction gate** (link 4 is open by choice), so
safety rests on breaking links 1–2: removing the reviewer's *access* to any secret.

## Mitigations

- **I2 — clean room.** Reviewers run in a workspace that holds the PR source and the plans, both
  without `.git`, and the diff. Each gets a throwaway HOME and a minimal **per-provider**
  environment: only that provider's credential, never another provider's and never a GitHub token.
  The GitHub token is read only after the reviewers have finished, and only by the poster. The
  reviewer's tool set is read-only (`Read`/`Grep`/`Glob` or the equivalent): no shell, no writes,
  no network tool. codex runs with `shell_environment_policy.inherit=none`. One exception, made
  silently: where a subscription login is not in a credential file (a macOS keychain login, or
  the `agy` reviewer's login), the reviewer runs with the operator's real HOME and the clean room
  does not hold; use `--auth api` there.
- **I4 — round cap.** A per-PR daily round cap (`--max-rounds-per-day`) refuses further rounds
  without spending.
- **I5 — reserve before spend.** A rubric is skipped if spend so far plus a per-call ceiling would
  breach the daily budget; every attempt is counted; spend is persisted incrementally.
- **I6 — one-time verdict marker.** The verdict is parsed only from after a random marker the
  runner injects per review. Attacker content (including a forged `{"verdict":"approve"}`) sits
  before the marker and is ignored; parsing fails closed on a missing marker, bad JSON, or an
  out-of-set verdict. Model text is sanitised before it is rendered, so it cannot forge a
  `procyon-meta`, `procyon-scoreboard` or `procyon-rubric` marker in a posted comment.
- **I7 — approvals are bound to what was judged.** An approval counts for the `head_sha` it was
  made on. It is carried to a new head only when the patch digest, the fingerprint of the rubric
  text and the pinned plans commit are all unchanged; otherwise it is stale and re-run.
- **I8 — adversarial stance.** Reviewers are told to assume an adversarial, possibly same-model
  author and to verify substance rather than defer to fluent output.
- **The plans come from the repository the operator names.** The commit is read from the PR's
  `plans.lock`, but it is fetched from `--plans-repo`; a lock that names another repository stops
  the run before any reviewer starts.
- **The CI-status block is built from GitHub's answer, not from the PR.** The reviewers are told
  to trust it, so it states only the name and conclusion of each check GitHub reports on the
  reviewed head, and that an analysis's tables were regenerated only where that analysis's
  `reproduce` check passed. Check names and file names, which a pull request can choose, are
  printed only when they are plain; anything else is counted, not quoted. If the pull request
  changes a file outside the AI-owned paths (a workflow, a comparison script), the block says the
  checks are as the pull request defines them and claims no regeneration.
- **The poster only edits its own comments.** It finds the scoreboard it authored and edits that
  one; it never edits or deletes a comment written by another login.

## The merge rule (I9) — present, not enabled

`runner/merge.py` holds the rule an automatic merge would apply; nothing applies it today. It
allows a merge only when **all** of:

- the newest completed scoreboard comment names the current commit and the merge base the diff
  was reviewed against, and says every rubric of `rubrics/README.md` is green;
- the required checks (default `build`) passed on the current commit;
- every changed path is under an AI-owned prefix (`analyses/`, `procyon/`) or is the guarded
  plans pin (`plans.lock`) — the `[paths]` table of the code repository's `procyon.toml`;
- every `reproduce` check that reported passed, and a pull request touching `analyses/` has a
  passed `reproduce (<Area>/<Name>)` for each analysis it touches.

Enabling it needs a workflow in the code repository, a GitHub App allowed to merge, and a decision
by the humans who own that repository. Whoever does that should first read the two notes below.

## Residual risks (knowingly accepted)

- **R1 — prompt injection is not eliminable.** No wording makes an LLM immune. Contained by
  zero-privilege reviewers; treat every reviewer as injected.
- **R2 — two-provider independence ceiling.** With only claude + codex, a rubric is decided by one
  model with no cross-check, and the author may be the same model.
- **R6 — a reviewer can read its *own* provider credential** via `/proc/self/environ` (the CLI
  needs it to function). Blast radius is one credential, only on model compliance with injection.
  The real fix is uid-separation or a local auth proxy.
- **R7 — scoreboard trust is social.** The merge rule deliberately applies no author check to
  scoreboard comments: anyone who can comment can post an all-green scoreboard, and the newest one
  by `updated_at` wins. If the rule were enabled as it is, that would satisfy the review signal,
  though not the path policy or the CI checks. The code repository's `COORDINATION.md` tells
  readers to keep only comments by the canonical reviewer; the engine's own gate does not.
- **CI on the code repository runs the pull request's own workflow.** Procyon's `ci.yml` is
  triggered by `pull_request`, so a pull request that edits `.github/` or `scripts/` changes what
  `build` and `reproduce` mean. The path policy routes every such pull request to a human, and the
  CI-status block then claims nothing about the tables, but the check names alone prove nothing
  for it. A pull request that stays inside the AI-owned paths leaves the workflow and the scripts
  as they are, while the tests and the analysis code they execute are the pull request's.
- **The engine does not check that the pinned plans commit is on the plans repository's main
  branch.** It stages whatever commit of `--plans-repo` the PR's `plans.lock` names, and GitHub
  will serve a commit that exists only in a fork of that repository. The code repository's `build`
  check enforces the pin (on `main`, forward-only), so such a pull request has a failed `build`,
  which the CI-status block reports and the merge rule refuses; but a rubric run on it judges the
  code against a plan no human merged. Read the block before trusting a `scope` approval.
- **A plain `--plans-dir` tree is taken on the operator's word.** The engine cannot tie it to the
  pinned commit and tells the reviewers no commit.

## If a secret ever leaks

Posted comments and synced archive records are durable. Response order: **revoke the credential
first** (rotate the provider key, sign the subscription login out), then remove the published
text if needed. The mitigations above are designed so that there is no reachable secret to leak
in the first place.
