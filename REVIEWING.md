# Reviewing a PR yourself

`procyon-review` runs the Procyon review on one pull request of
[Procyon](https://github.com/eic/Procyon) from a command line, on your **own Claude / Codex / Kiro
subscription**: the inference runs through the locally logged-in provider CLI, so there is no
per-token bill. It judges the pull request against every rubric of
[`rubrics/`](rubrics/README.md) and prints, or with `--post` publishes, a scoreboard comment and
one review thread per rubric that asked for changes.

This is today the only way a Procyon pull request gets an engine review: no workflow in this
repository or in the code repository runs it, and there is no review bot
([`docs/engine-integration.md`](docs/engine-integration.md) lists what is not enabled). The engine
was copied from [EpsilonEridaniReview](https://github.com/eic/EpsilonEridaniReview) and adapted; it
is covered by tests, and had not been run on a real Procyon pull request when this was written.

This is for people the project already trusts (maintainers, regular contributors). The tool is
read-only and posts under *your* GitHub identity, but nothing stops a reviewer from rubber-stamping
— the safeguard is social, not technical. See [SECURITY.md](SECURITY.md) for what the engine
defends against and what it leaves to you.

## Prerequisites

On your `PATH`, all logged in:

- `git`
- [`gh`](https://cli.github.com/) — run `gh auth login` (this identity posts the review and reads
  the PR).
- `claude` ([Claude Code](https://www.npmjs.com/package/@anthropic-ai/claude-code)) signed into a
  Claude subscription, and/or `codex` ([Codex](https://www.npmjs.com/package/@openai/codex)) signed
  into a ChatGPT subscription. You need **at least one**; each rubric is judged by whichever you
  have. With both, the reviewer is drawn per rubric.
- For explicit Kiro reviews, `kiro-cli` signed in with `kiro-cli login` (or a
  headless `KIRO_API_KEY`). Kiro is never auto-drawn.
- Python ≥ 3.11. The engine has no Python dependencies.

## Install

With [uv](https://docs.astral.sh/uv/):

```bash
# one-off, no install:
uvx --from git+https://github.com/eic/ProcyonReview procyon-review 42

# or install the command:
uv tool install git+https://github.com/eic/ProcyonReview
procyon-review 42
```

Or from a checkout (also how to hack on it):

```bash
git clone https://github.com/eic/ProcyonReview
cd ProcyonReview
uv run procyon-review 42          # or: pipx install . / pip install .
```

The package is not published on PyPI. The rubrics and the review engine always come from a
ProcyonReview checkout — the one you ran from if it is one, otherwise a cached shallow clone under
`~/.cache/procyon-review` that refreshes each run — so the rubrics never drift from the engine.

## Use

```bash
procyon-review 42                       # review PR #42, PRINT the verdicts — posts nothing
procyon-review 42 --post                # also post the scoreboard + threads, as you
procyon-review 42 --rubrics scope,correctness,reuse
procyon-review 42 --reviewer claude     # use only Claude even if both are installed
procyon-review 42 --reviewer claude --claude-model claude-fable-5-1
procyon-review 42 --reviewer kiro --kiro-model gpt-5.6-sol
procyon-review 42 --reviewer deepseek   # use DeepSeek via OpenRouter + the `pi` agent
procyon-review 42 --local ~/src/Procyon # review an unpushed commit of that checkout
```

It **defaults to a dry run**: it prints the scoreboard and each rubric's thread and posts nothing.
Add `--post` to publish. Useful flags:

| flag | effect |
|---|---|
| `--post` | post the scoreboard comment + per-rubric review threads to the PR, under your GitHub login |
| `--local DIR` | review the **committed HEAD of the local checkout DIR** (on the PR's branch) against its merge base with the PR's base, instead of the PR head on GitHub: a pre-push check, e.g. for an agent fixing the PR (`--rubrics` picks the ones to clear). Scratch store and manual mode; never posts, archives, syncs or marks the PR in progress; claims no CI result; takes the plans from DIR's own `plans/` checkout when it holds the commit `plans.lock` pins (otherwise that commit is fetched); ends with `LOCAL-REVIEW: PASS (...)` or `LOCAL-REVIEW: FAIL (rubric: state, ...)` (also FAIL when no verdict was recorded). Trusted operator use: the diff comes from DIR's own git |
| `--rubrics a,b,c` | review only these rubrics, in this order (default: every rubric of the table in `rubrics/README.md`, in the table's order) |
| `--reviewer claude\|codex\|kiro\|sonnet\|deepseek\|minimax\|grok` | restrict to these reviewers (default: every auto-drawn one you have — `claude` and `codex`). Direct `claude` defaults to exact `claude-opus-5`; override with `--claude-model`. `kiro` is explicit-only and always uses the exact `--kiro-model`. `sonnet` is the `claude` CLI pinned to Sonnet. `deepseek`/`minimax`/`grok` run an OpenRouter model through the [`pi`](https://github.com/badlogic/pi-mono) agent and need `pi` on PATH + `OPENROUTER_API_KEY`. All but `claude`/`codex` are explicit-only (never auto-drawn) |
| `--claude-model MODEL` | exact direct-Claude model ID, also configurable through `PROCYON_CLAUDE_MODEL` for managed workers. The flag takes precedence. Unset: use the selected engine's default. The model must have an entry in `runner/prices.json`; its exact ID is recorded in review provenance |
| `--kiro-model MODEL` | exact Kiro model ID; defaults to `gpt-5.6-sol`. Use `claude-opus-5` for Kiro's current Opus |
| `--mode commit\|manual` | `commit` (the default) re-runs only the rubrics not already passing in the store and carries earlier approvals; `manual` re-runs every rubric |
| `--plans-repo owner/name` | the plans repository (default `eic/ProcyonAnalyses`). The pull request's `plans.lock` must name it, or the run stops |
| `--plans-dir PATH` | use a pre-staged plans tree instead of fetching. A git checkout is exported at the commit `plans.lock` pins and must hold it; a plain tree is copied as it is, and the reviewers are then told no commit |
| `--repo owner/name` | review a different repo (default `eic/Procyon`) |
| `--auth api` | use the matching `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, or `KIRO_API_KEY` instead of a browser login |
| `--archive` | also write archive records of the run to `<store>/outbox` (off by default; see below) |
| `--keep` | keep the temporary workspace for inspection |

`procyon-review --help` lists the rest. The command exits 0 after a review whatever the verdicts
are, 1 on an error, and 3 when it stopped because the provider itself is unusable (an expired
login, an exhausted subscription window); in that case it posts nothing, since an outage is not a
verdict.

## What it does

1. Reads the PR head SHA and description via `gh`, and builds the diff with git from the merge
   base of the PR's base and head.
2. Builds a read-only reviewer workspace: the PR source at its head (`./code`) and the plans
   repository (`./plans`) at the commit the PR head pins in `plans.lock`, both without `.git`.
   The engine takes the commit from the PR's `plans.lock` and fetches it from `--plans-repo`; it
   does not check that the commit lies on the plans repository's `main` branch. The code
   repository's `build` check does that.
3. Asks GitHub which checks reported on the PR head and how each concluded, and tells the
   reviewers exactly that in a CI-status block: the name and conclusion of every check, and, for
   each analysis whose `reproduce (<Area>/<Name>)` check passed, that CI regenerated its
   `reference/ci/` tables and found them equal. It says nothing else about what CI established.
   If the checks cannot be read, or the pull request has moved, the block is left out.
4. Runs each rubric through `claude -p`, `codex exec`, exact-model `kiro-cli chat`, or the `pi`
   agent against OpenRouter, **read-only** (`Read`/`Grep`/`Glob`, or pi's `read`/`grep`/`ls` —
   no shell, no writes). The agents cannot run the workflow. In `--auth subscription` mode Claude,
   Codex, and Kiro use the logged-in subscription; the OpenRouter reviewers are pay-per-token and
   use `OPENROUTER_API_KEY`. Each reviewer runs in a **clean room**: a throwaway HOME seeded with
   only its own credential, so it ignores your personal `CLAUDE.md` / `AGENTS.md`, skills, plugins,
   and settings (and those are disabled outright). The review depends on the rubrics and the PR,
   not on who runs it.
5. Reads each verdict from a fresh one-time marker token, so nothing in the PR text can forge an
   `approve` (this anti-forgery channel is kept even though you are trusted).
6. Prints the scoreboard + threads, and with `--post`, publishes them via `gh` as you.

The posted scoreboard is what a cooperating worker reads to learn a pull request's review state
(`COORDINATION.md` in the code repository): a comment starting `<!--procyon-scoreboard-->` whose
last line is a `<!--procyon-meta:v1 {...}-->` block naming the reviewed `head_sha` and the state
of every rubric. The engine also contains the rule that would decide an automatic merge from that
comment; nothing runs it yet.

## Notes

- **Cost line.** For Claude/Codex, the scoreboard's `Review spend: $X` is a *notional*
  API-equivalent estimate from token usage. Kiro 2.x exposes no per-turn token telemetry, so Kiro
  subscription runs are recorded at $0 rather than assigned a fictional API price.
- **Who it posts as.** With `--post`, comments are created under your `gh` identity and the
  scoreboard is kept as one comment that later runs from the same store edit in place. The
  authenticated login is also recorded as `submitted_by` in the scoreboard's hidden provenance so
  cooperating workers can give that reviewer first refusal on the next head.
- **Subscription terms.** Driving a personal Claude/ChatGPT/Kiro subscription as an automated reviewer
  is fine for occasional, interactive, human-initiated runs like this. Standing it up as a 24/7
  self-hosted auto-reviewer is closer to API-tier usage and likely outside subscription terms; use
  `--auth api` with API keys for that.
- **Reproducibility.** The clean room means your personal `~/.claude/CLAUDE.md`, `~/.codex/`
  config/`AGENTS.md`, skills, and MCP servers do **not** influence the review — two people running
  the same rubrics on the same PR get reviews that differ only by the model, not by their local
  setup. (The repo's own in-tree `AGENTS.md` is still visible, as part of the code under review.)
  On macOS, where the login lives in the keychain rather than a credential file, it falls back to
  your real HOME without saying so; pass `--auth api` with a key for a guaranteed clean room there.
- **Determinism.** With both CLIs installed the reviewer is random per rubric, so two runs can
  differ on borderline rubrics.
- **Carried approvals.** In `--mode commit` an approval made on an earlier head is carried to a new
  one only when the patch, the rubric text and the pinned plans commit are all unchanged; the
  scoreboard marks it as carried. Otherwise it is shown as stale and re-run before the review can
  be all-green.
- **Concurrent reviewers.** Before spending inference, a contributing run (one that posts or
  archives) posts a short-lived `review in progress` comment scoped to the `head` alone and checks
  for one already there. If another reviewer already holds the commit, this run skips it entirely —
  so a commit is reviewed once regardless of model, and a fleet never pays twice. A *different* model
  is not a distinct unit (the first claimer wins); only a new push, being a fresh head, is a fresh
  unit. Simultaneous claimers wait five seconds for GitHub's comment replicas to settle, then the
  lowest comment id wins. The marker self-expires (a crashed reviewer never blocks anyone) and is
  deleted when done.
  It needs only the ability to comment, so an independent reviewer with no repo write still
  coordinates. Pass `--no-coordinate` for a private read-only pass that touches the PR not at all
  (at the cost of possible duplicate spend); a `--shadow` arm opts out automatically.

## Archive records and shadow reviews

The engine can write a durable record of every rubric run and round (`--archive`) to
`<store>/outbox`, and sync the outbox to a data repository. Procyon has no data repository, so
archiving is off by default and nothing is synced unless you name one with `--data-repo` (or
`$PROCYON_DATA_REPO`); without it the records stay in the outbox. Archive publication is not part
of any merge decision.

A shadow review runs the same PR through alternative rubrics and/or models, archives the results
and posts **nothing** — the PR thread and the production review state are untouched. It is how the
upstream project compares review variants before adopting one.

    procyon-review 139 --shadow --label deepseek-arm --reviewer deepseek
    procyon-review 139 --shadow --label rubrics-v2 --rubrics-sha <ProcyonReview commit>

`--rubrics-sha` pins the rubrics *and* the engine to that commit (a cached per-SHA checkout),
so an arm reruns exactly the code that existed then. Arms always run every requested rubric
fresh (`--mode manual` semantics, scratch store, no carried-forward case files) so that two
arms over the same `(PR, head, rubric)` are comparable; records carry `arm: shadow:<label>`.
Without a data repository the records of a shadow arm stay in the outbox under
`~/.cache/procyon-review`, and nothing here pairs or analyses them.
