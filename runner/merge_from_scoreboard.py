#!/usr/bin/env python3
"""Compute the auto-merge decision from the PR's scoreboard COMMENTS (the live verdict source).

Any reviewer — the worker, or anyone running procyon-review — posts a scoreboard comment on the PR
carrying a `<!--procyon-meta:v1 {...}-->` block with `head_sha` and a full per-rubric `states` map. The
newest completed scoreboard at the current head is the verdict: a later completed review supersedes
an earlier one instead of making every disagreement a permanent veto. An unexpired
review-in-progress marker delays initial enqueue, but does not revoke an already-completed green
verdict; if that review later posts a blocking scoreboard, the completed verdict makes the review
state unsafe and the reconciler dequeues the PR. It is mergeable when that review state is safe, no
review is live, and the shared `decide_merge` rule also holds (the required checks green, only
AI-owned paths and the plans pin changed, the reproduce checks green). This is the "no bar" model:
trust is the posted comment itself, so a contributor with no repo write can still have their review
count. The HARD boundary that a forged scoreboard cannot bypass is the path policy and the CI
checks, which GitHub reports and no comment can supply.

Nothing in this repository runs this yet: it needs a workflow with a token that may merge, and
Procyon has neither (docs/engine-integration.md).

    merge_from_scoreboard.py --pr 183 --head-sha <sha> --comments-file comments.json \
        --merge-base-sha <sha> --paths-file paths.z --ci-checks-file checks.json \
        --merge-decision-file merge.json
"""
import argparse
import json
import pathlib
import re
import sys
import time

import checks as ci
from merge import add_policy_arguments, decide_merge, policy_from_args, read_paths
from rubrics import rubric_order

SCOREBOARD_MARKER = "<!--procyon-scoreboard-->"
META_RE = re.compile(r"<!--procyon-meta:v1 (.*?)-->", re.S)
COORD_RE = re.compile(r"<!--procyon-review-in-progress (.*?)-->", re.S)
# The rubrics of the checkout this file runs from: all of them must be green.
RUBRICS_DIR = pathlib.Path(__file__).resolve().parent.parent / "rubrics"


def parse_meta(body):
    m = META_RE.findall(body or "")
    if not m:
        return None
    try:
        d = json.loads(m[-1].strip())
        return d if isinstance(d, dict) else None
    except json.JSONDecodeError:
        return None


def current_scoreboards(comments, head_sha):
    """Valid scoreboard comments for this exact head. There is deliberately no author access bar:
    ordinary contributors' posted reviews count, just as they did in the original merge gate."""
    out = []
    for comment in comments:
        body = comment.get("body") or ""
        if SCOREBOARD_MARKER not in body:
            continue
        meta = parse_meta(body)
        if meta and meta.get("head_sha") == head_sha:
            out.append((comment, meta))
    return out


def latest_current_scoreboard(comments, head_sha):
    """The newest completed scoreboard for this exact head.

    Review init posts an in-progress scoreboard before running models. Ignore those while any
    completed scoreboard exists: starting a second review must not temporarily replace a green
    completed verdict with an empty in-progress one. If init is the only current-head scoreboard,
    retain it and fail closed from its states. Comments normally arrive in creation order; use their
    update timestamp first and their input position as a deterministic fallback/tie-break.
    """
    boards = current_scoreboards(comments, head_sha)
    if not boards:
        return None
    completed = [b for b in boards if b[1].get("mode") != "init"]
    candidates = completed or boards

    def order(item):
        index, (comment, meta) = item
        timestamp = (comment.get("updated_at") or comment.get("created_at")
                     or meta.get("ts") or "")
        return timestamp, index

    return max(enumerate(candidates), key=order)[1]


def has_live_review(comments, head_sha, now=None):
    """Whether an unexpired review-in-progress marker claims this exact head.

    Markers need only normal issue-comment access, so independent contributors can pause the queue
    while reviewing without gaining repository permissions. Invalid, expired, and other-head markers
    are ignored. A crashed reviewer self-clears when its marker's existing TTL expires.
    """
    now = int(time.time()) if now is None else now
    for comment in comments:
        match = COORD_RE.search(comment.get("body") or "")
        if not match:
            continue
        try:
            marker = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if not isinstance(marker, dict):
            continue
        expires = marker.get("expires_at")
        if marker.get("head") == head_sha and isinstance(expires, int) and expires > now:
            return True
    return False


def load_comments(text):
    """Parse a comments file that is either a single JSON array or JSONL (one comment object per line
    — what `gh api --paginate --jq '.[]|...'` emits across pages, so all comments are seen, not just
    page 1). Distinguish by the leading bracket: a single JSONL line is itself valid JSON (a dict), so
    a plain json.loads would silently drop it."""
    if text.lstrip()[:1] == "[":
        try:
            data = json.loads(text)
            return data if isinstance(data, list) else []
        except json.JSONDecodeError:
            return []
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def decide_from_comments(comments, head_sha, required, paths, checks, policy, now=None,
                         merge_base_sha=""):
    """The gate shared by merge-only and the sweep.

    A verdict is bound to the diff it judged, which `head_sha` alone does not pin: retargeting the
    PR or rewriting the base branch changes the diff under the same head. The diff is fully
    determined by (merge base, head), and every scoreboard records the merge base it reviewed
    against (`merge_base_sha`, from the same compare API the merge job asks), so the newest
    completed scoreboard counts only if that equals `merge_base_sha`, the merge base now. It is
    stable while the base branch merely advances. A scoreboard without it, or an unknown current
    merge base, fails closed. `paths` are the PR's changed paths, machine-read
    (runner/pr_diff.py), never parsed from the patch text; `checks` are the head's CI results
    (checks.load / checks.from_rollup) and `policy` the merge.MergePolicy.

    `review_safe` is intentionally separate from `merge`: the reconciler should dequeue a PR when
    its review state becomes unsafe, but should leave a human-queued PR alone when only the automatic
    path/build policy refuses it. Returns {"review_safe", "merge", "reason", "head_sha"}.
    """
    if not required:
        return {"review_safe": False, "merge": False,
                "reason": "no rubric set; refusing to merge", "head_sha": head_sha}
    latest = latest_current_scoreboard(comments, head_sha)
    if latest is None:
        return {"review_safe": False, "merge": False,
                "reason": "no scoreboard comment for the current head; refusing",
                "head_sha": head_sha}
    board, meta = latest
    if meta.get("mode") == "init":
        # Posted before any model ran this round; whatever states it renders, no verdict for this
        # head has been completed. Fail closed regardless of the states.
        return {"review_safe": False, "merge": False,
                "reason": "no completed scoreboard for the current head yet; waiting",
                "head_sha": head_sha}
    if not merge_base_sha or meta.get("merge_base_sha") != merge_base_sha:
        return {"review_safe": False, "merge": False,
                "reason": (f"the newest completed scoreboard reviewed the diff from merge base "
                           f"{(meta.get('merge_base_sha') or 'unrecorded')[:12]}, but the merge "
                           f"base is now {(merge_base_sha or 'unknown')[:12]}; refusing"),
                "head_sha": head_sha}
    raw = meta.get("states")
    if not isinstance(raw, dict):
        raw = {}   # a scoreboard without per-rubric states names no green rubric
    states = {r: (raw.get(r) or "absent") for r in required}
    if not all(states[r] == "green" for r in required):
        return {"review_safe": False, "merge": False,
                "reason": "the newest completed scoreboard for the current head is not all-green; "
                          "refusing",
                "head_sha": head_sha}
    if has_live_review(comments, head_sha, now):
        return {"review_safe": True, "merge": False,
                "reason": "the newest completed scoreboard is green, but a review is in progress; "
                          "waiting before enqueue",
                "head_sha": head_sha}

    states = {r: "green" for r in required}
    candidates = sorted(required)
    merge_ok, reason = decide_merge(states, candidates, True, set(paths), head_sha, policy, checks)
    return {"review_safe": True, "merge": merge_ok, "reason": reason, "head_sha": head_sha}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="eic/Procyon")
    ap.add_argument("--pr", required=True)
    ap.add_argument("--head-sha", required=True)
    ap.add_argument("--comments-file", required=True, help="JSON array of the PR's issue comments")
    ap.add_argument("--rubrics", default="",
                    help="comma list of rubrics that must ALL be green to merge (default: every "
                         "rubric of the table in --rubrics-dir/README.md)")
    ap.add_argument("--rubrics-dir", default=str(RUBRICS_DIR))
    ap.add_argument("--merge-base-sha", required=True,
                    help="merge base of the PR's base and head now; must match the scoreboard's")
    ap.add_argument("--paths-file", required=True,
                    help="the PR's changed paths, NUL-terminated (runner/pr_diff.py --paths-out)")
    ap.add_argument("--ci-checks-file", default="",
                    help="the output of `gh pr view <pr> --json headRefOid,statusCheckRollup`; "
                         "must name --head-sha, or the checks count as unknown and nothing merges")
    add_policy_arguments(ap)
    ap.add_argument("--merge-decision-file", default="")
    a = ap.parse_args()

    try:
        policy = policy_from_args(a)
        required = {r for r in a.rubrics.split(",") if r} or set(rubric_order(a.rubrics_dir))
    except ValueError as e:
        sys.exit(str(e))
    try:
        text = pathlib.Path(a.comments_file).read_text()
    except OSError:
        text = ""
    try:
        paths = read_paths(a.paths_file)
    except OSError:
        paths = set()   # decide_merge refuses an empty path set
    out = decide_from_comments(load_comments(text), a.head_sha, required, paths,
                               ci.load(a.ci_checks_file, a.head_sha), policy,
                               merge_base_sha=a.merge_base_sha)
    print(json.dumps(out))
    if a.merge_decision_file:
        pathlib.Path(a.merge_decision_file).write_text(json.dumps(out))


if __name__ == "__main__":
    main()
