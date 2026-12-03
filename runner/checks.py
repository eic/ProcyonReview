"""procyon-review checks — the CI results of the reviewed head.

Run as a script (runner/ on sys.path), so imports are flat siblings, not package-relative.

Two readers use them. The reviewers are told them in the CI-status block, which `_common.md`
tells every agent to rely on exactly and to read nothing into: so the block is built from the
names and conclusions GitHub reports for the head under review and states nothing a check did not
conclude. The merge gate (merge.decide_merge) requires some of them to have passed.

The input is GitHub's own answer, never author-provided text: the JSON of
`gh pr view <pr> --json headRefOid,statusCheckRollup`, written to a file by the trusted caller.
"""
import json
import pathlib
import re

# How a normalised state reads in the block.
_WORD = {"success": "passed", "failure": "failed", "pending": "has not finished",
         "skipped": "was skipped", "cancelled": "was cancelled", "timed_out": "timed out",
         "neutral": "ended neutral", "error": "errored",
         "action_required": "is waiting for an action", "startup_failure": "failed to start",
         "stale": "is stale"}

# Duplicate entries of one name (a re-run, a check and a status of the same name) combine to the
# worst of them, so one name is `success` only when every entry of it is.
_RANK = {"success": 0, "skipped": 1, "neutral": 1, "pending": 2}

# A check name, an analysis name or a path is printed inside a block the agents are told to trust,
# and a pull request that edits a workflow chooses its check names and every pull request chooses
# its file names. Print only plain ones; anything else is counted, not quoted.
_PLAIN_NAME = re.compile(r"[A-Za-z0-9_./ ()+:,-]{1,120}")
_PLAIN_PATH = re.compile(r"[A-Za-z0-9_./+-]{1,200}")
_ANALYSIS = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")


def from_rollup(rollup):
    """GitHub's statusCheckRollup as [{"name", "state"}], one entry per name in first-seen order.

    A check run is read by its `conclusion` and a commit status by its `state`, discriminated on
    `__typename` so the two vocabularies never cross-read (an unfinished check run has no
    conclusion, and must not be read as a status that succeeded). Older `gh` omits `__typename`;
    the two node types carry disjoint keys, so the fallback stays unambiguous. States are GitHub's
    words in lower case, with "no conclusion yet" and a status's `expected` as `pending`."""
    states = {}
    for node in rollup or []:
        if not isinstance(node, dict):
            continue
        kind = node.get("__typename")
        if kind == "StatusContext":
            name, state = node.get("context"), node.get("state")
        elif kind == "CheckRun":
            name, state = node.get("name"), node.get("conclusion")
        else:
            name = node.get("name") or node.get("context")
            state = node.get("conclusion") or node.get("state")
        if not isinstance(name, str) or not name:
            continue
        state = (state if isinstance(state, str) else "").lower() or "pending"
        if state == "expected":
            state = "pending"
        prev = states.get(name)
        if prev is None or _RANK.get(state, 3) > _RANK.get(prev, 3):
            states[name] = state
    return [{"name": n, "state": s} for n, s in states.items()]


def load(path, head_sha):
    """The checks of `head_sha` from a `gh pr view --json headRefOid,statusCheckRollup` file.

    None means "not known": no file, an unreadable one, or one that names another commit (the pull
    request moved between the caller's two reads). A known answer may be the empty list: GitHub
    reports no check on this commit."""
    if not path:
        return None
    try:
        data = json.loads(pathlib.Path(path).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not head_sha or data.get("headRefOid") != head_sha:
        return None
    rollup = data.get("statusCheckRollup")
    if rollup is not None and not isinstance(rollup, list):
        return None
    return from_rollup(rollup)


def state_of(checks, name):
    """The state of the check `name`, or "" when no such check reported."""
    return next((c["state"] for c in checks or [] if c["name"] == name), "")


def reproduce_checks(checks, reproduce_check):
    """The checks of the reproduce job: `<name>` itself and its matrix entries `<name> (...)`."""
    if not reproduce_check:
        return []
    return [c for c in checks or []
            if c["name"] == reproduce_check or c["name"].startswith(reproduce_check + " (")]


def touched_analyses(paths, analyses_prefix):
    """The analyses a set of changed paths touches, as `<Area>/<Name>`: the two directories under
    `analyses_prefix` that the code repository's layout gives every analysis, and the name its
    reproduce check carries. A file directly under the prefix or under an area belongs to none."""
    out = set()
    for p in paths or ():
        if analyses_prefix and p.startswith(analyses_prefix):
            parts = p[len(analyses_prefix):].split("/")
            if len(parts) >= 3:
                out.add("/".join(parts[:2]))
    return sorted(out)


def gate(checks, required, reproduce_check, paths=(), analyses_prefix="analyses/"):
    """Why these CI results refuse an automatic merge of a pull request changing `paths`; "" when
    they allow one. Unknown results (None) refuse.

      * Every `required` check must have passed.
      * Every reproduce check that reported must have passed, whatever the pull request touches:
        a change to the shared library that breaks an analysis's reproduction must not merge on
        review alone. A skipped one has not passed.
      * A pull request that touches anything under `analyses_prefix` needs at least one reproduce
        check, and one for each analysis it touches (so one that deletes an analysis, or adds one
        CI did not run, is left to a human).

    An empty `reproduce_check` turns the last two rules off."""
    if checks is None:
        return "the checks of HEAD are not known"
    for name in required:
        state = state_of(checks, name)
        if state != "success":
            return f"{name} is not green on HEAD (={state or 'missing'})"
    if not reproduce_check:
        return ""
    reproduce = reproduce_checks(checks, reproduce_check)
    for c in reproduce:
        if c["state"] != "success":
            return f"{c['name']} is not green on HEAD (={c['state']})"
    if analyses_prefix and any(p.startswith(analyses_prefix) for p in paths or ()):
        if not reproduce:
            return (f"PR touches {analyses_prefix} but no {reproduce_check} check reported on "
                    "HEAD")
        for analysis in touched_analyses(paths, analyses_prefix):
            name = f"{reproduce_check} ({analysis})"
            if state_of(checks, name) != "success":
                return f"PR touches {analyses_prefix}{analysis}/ but {name} did not report on HEAD"
    return ""


def _quoted(names, pattern, limit):
    """`names` as a comma-separated list of code spans: at most `limit`, plain ones only, with the
    rest counted."""
    plain = [n for n in names if pattern.fullmatch(n)]
    shown = plain[:limit]
    rest = len(names) - len(shown)
    text = ", ".join(f"`{n}`" for n in shown)
    if rest:
        text += (" and " if shown else "") + f"{rest} {'more' if shown else 'file(s)'}"
    return text


def ci_status_block(checks, head_sha, *, outside=(), paths_known=True,
                    reproduce_check="reproduce", analyses_prefix="analyses/"):
    """The runner-verified CI block prepended to every rubric's context, or "" when the checks of
    this head are not known (`checks` is None), in which case nothing is asserted and `_common.md`'s
    default stands: a `reference/ci/` table is the author's claim.

    The block states three things and nothing else:

      * the name and conclusion of every check GitHub reports on this commit;
      * for each analysis whose reproduce check passed, that CI regenerated its `reference/ci/`
        tables and found them equal — the sentence `_common.md` makes the standing of those tables
        depend on — and for every other analysis that it did not;
      * that it does not say what any other check runs.

    `outside` lists the changed paths that are not AI-owned. A pull request that changes such
    files can change what the checks themselves run (the workflow, the comparison script, the
    tolerance), so then a passed reproduce check is not reported as a regeneration at all. The
    same holds when the caller does not have the machine-read list of changed paths
    (`paths_known` false): paths parsed from the patch text miss the names git quotes."""
    if checks is None:
        return ""
    sha = (head_sha or "")[:12]
    lines = ["", "## CI status (verified by the runner — trusted ground truth, not author-provided)"]
    if not checks:
        lines += [f"GitHub reports no check on commit `{sha}`, the head under review. CI has "
                  "established nothing about it, and every `reference/ci/` table is the author's "
                  "claim.", ""]
        return "\n".join(lines)
    lines += [f"GitHub reports these checks on commit `{sha}`, the head under review. The list is "
              "complete: a check that is not listed did not report on this commit.", ""]
    unnamed = 0
    for c in checks:
        if not _PLAIN_NAME.fullmatch(c["name"]):
            unnamed += 1
            continue
        lines.append(f"- `{c['name']}`: {_WORD.get(c['state'], 'did not pass')}")
    if unnamed:
        lines.append(f"- {unnamed} more check(s) whose names the runner does not reproduce here")
    lines += ["", "Only a check listed as passed establishes anything, and only what that check "
              "runs. This block does not say what a check runs, except for the tables below; the "
              "workflow files under `.github/workflows/` of the code checkout define it.", ""]

    reproduce = reproduce_checks(checks, reproduce_check)
    named = []
    for c in reproduce:
        inner = c["name"][len(reproduce_check) + 2:-1] if c["name"].endswith(")") else ""
        if inner and _ANALYSIS.fullmatch(inner):
            named.append((inner, c))
    claim = "treat every `reference/ci/` table as the author's claim."
    if outside:
        lines += [f"This pull request changes files outside the AI-owned paths "
                  f"({_quoted(sorted(outside), _PLAIN_PATH, 5)}). Such files can change what the "
                  "checks run, so a check listed above is a check as this pull request defines it, "
                  "and this block does not state that CI regenerated any table: " + claim, ""]
    elif not paths_known:
        lines += ["The runner was not given the list of files this pull request changes, so it "
                  "cannot rule out a change to what the checks run, and this block does not state "
                  "that CI regenerated any table: " + claim, ""]
    elif not named:
        lines += [f"No `{reproduce_check}` check of a named analysis reported on this commit, so "
                  "CI did not regenerate any table: " + claim, ""]
    else:
        lines.append("`reference/ci/` tables:")
        for analysis, c in named:
            tables = f"`{analyses_prefix}{analysis}/reference/ci/`"
            if c["state"] == "success":
                lines.append(f"- {tables}: CI regenerated these tables and found them equal to "
                             "the committed ones, numbers within the declared tolerance "
                             f"(`{c['name']}` passed).")
            else:
                lines.append(f"- {tables}: not established, because `{c['name']}` "
                             f"{_WORD.get(c['state'], 'did not pass')}. These tables are the "
                             "author's claim.")
        lines += ["", "For an analysis not named here CI did not regenerate `reference/ci/`; its "
                  "tables are the author's claim.", ""]
    return "\n".join(lines)
