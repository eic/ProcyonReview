#!/usr/bin/env python3
"""Merge sweep: re-drive green PRs the merge queue evicted, so an eviction is never terminal.

Nothing in this repository runs this yet. It needs a merge queue on the code repository's main
branch, a GitHub App that may enqueue, and a workflow to run it on a schedule; Procyon has none of
the three (docs/engine-integration.md). It is kept, adapted and tested, as the other half of the
merge gate.

A merge job enqueues a green PR once per triggering event (a push, a `/review` comment, or a fresh
CI run on that PR). GitHub's merge queue then retests the PR against the CURRENT main and, if that
run fails or the merge group cannot form, EVICTS it (`removed_from_merge_queue`). Nothing then
re-drives an otherwise-idle green PR: no new push/comment/build fires, so it sits enqueued-once,
evicted-once, and stranded — green on every rubric yet never merged. This runs on a schedule and
re-drives them:

  enqueue        The default. For a green-at-head, mergeable PR that changes only what the merge
                 policy allows, targets main and is not already in the queue, re-enqueue it. Cheap:
                 it reuses the EXISTING head-pinned green review (no re-review, no API spend), and
                 the queue's own run against main is the real test. This rescues the common case — a
                 transient eviction (a merge group that could not form, or a PR that has fallen
                 behind a moving main but still passes on it).

  update-branch  The escalation. If the queue has already evicted THIS head >= EVICT_ESCALATE times
                 (counted from the PR's removed_from_merge_queue timeline events after the head became
                 current), the queue has proven this commit cannot merge onto main — re-enqueuing only
                 burns another merge_group run. Instead, update the branch onto main: that re-runs
                 CI + review against current main, turning a wedged-green PR into a normal one. Only
                 when the PR is behind main (there is something to update); update-branch merges base into
                 head (the queue squash-merges, so the extra merge commit never reaches main).

  flag           Fork updates are handed to the worker tending the PR: the App cannot write
                 contributor forks. If update-branch conflicts (e.g. two PRs changed the same
                 lines), the PR needs human/worker reconciliation, not a retry: label it
                 `needs-rebase`, comment once, and stop at this head. A new head retires the
                 request. Also used after repeated evictions when NOT behind main.

A `keep` label (also hold/wip/human/do-not-close) opts a PR out. Drafts, non-main bases, and PRs
touching paths outside the merge policy are skipped. Every mutation is gated on DRY_RUN
and bound to the reviewed head, and a real execution failure exits nonzero; benign races (already
queued, head moved) do not. The merge decision is the SAME decide_from_comments the merge-only path
uses, so the sweep can never enqueue something the normal gate would refuse.

Env: GH_TOKEN (contents+pull-requests+issues+workflows write), REPO (owner/name), optional
DRY_RUN=1, EVICT_ESCALATE, PROCYON_REVIEW_BOT (the login the sweep acts as), and the merge policy
(policy_from_env): PATHS_CONFIG, MERGE_PREFIXES, MERGE_ALLOW_FILES, REQUIRED_CHECKS,
REPRODUCE_CHECK, ANALYSES_PREFIX, RUBRICS_DIR.
"""
import datetime
import json
import re
import os
import subprocess
import sys

import checks as ci
import merge
from merge_from_scoreboard import RUBRICS_DIR, decide_from_comments
from post import review_bot
from pr_diff import pr_diff
from rubrics import rubric_order

REPO = os.environ.get("REPO", "")
DRY_RUN = os.environ.get("DRY_RUN") == "1"
# How many times the queue may evict the SAME head before the sweep stops re-enqueuing and escalates to
# update-branch. 0 prior evictions => first re-enqueue; the queue rebuild is the real test. The default
# (2) gives a transient eviction one more cheap retry before paying for an update-branch + re-review.
EVICT_ESCALATE = int(os.environ.get("EVICT_ESCALATE", "2"))
KEEP_LABELS = {"keep", "hold", "wip", "human", "do-not-close"}
NEEDS_REBASE_LABEL = "needs-rebase"
EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)
REBASE_MARKER_RE = re.compile(r"^<!--procyon-rebase:v1 ([0-9a-f]{40})-->$", re.M)
STALLED_MARKER_RE = re.compile(r"^<!--procyon-merge-stalled:v1 ([0-9a-f]{40})-->$", re.M)
STALLED_COMMENT = (
    "Merge-queue recovery for head `{sha}`: repeated queue evictions, but this branch already "
    "includes current `main`. A maintainer needs to inspect the merge-group failure; no worker "
    "rebase is requested. The sweep will wait at this head. Add `keep` to pause recovery.\n\n"
    "<!--procyon-merge-stalled:v1 {head}-->")
REBASE_COMMENT = (
    "Merge-queue recovery for head `{sha}`: {reason} "
    "The author or their worker should merge current `main`, reconcile the overlapping changes, "
    "and push only after CI passes on the result. A worker spends its own per-PR rebase budget on "
    "this; exhaustion requires human attention. The sweep will wait on this head "
    "instead of retrying the same operation. A new head returns to normal CI and review. "
    "The fork push credential must permit workflow changes inherited from main. "
    "Add `keep` to pause recovery.\n\n<!--procyon-rebase:v1 {head}-->")


def same_actor(a, b):
    """Whether two logins name one actor, with any `[bot]` suffix stripped from both: an App acting
    through the API appears as its slug in some payloads and as `slug[bot]` in others, and the two
    must not read as different actors."""
    def bare(s):
        s = (s or "").strip().lower()
        return s[:-5] if s.endswith("[bot]") else s
    return bool(bare(a)) and bare(a) == bare(b)


def rebase_request_heads(comments, *, stalled=False, bot=None):
    """Only the sweep App can issue a head-bound handoff to contributor workers."""
    marker = STALLED_MARKER_RE if stalled else REBASE_MARKER_RE
    bot = bot or review_bot()
    return {head for c in comments if same_actor(c.get("author"), bot)
            and (c.get("body") or "").startswith("Merge-queue recovery for head `")
            for head in marker.findall(c.get("body") or "")}


def policy_from_env(env=None):
    """(MergePolicy, required rubrics) from the environment; a workflow configures the sweep there.

      PATHS_CONFIG       a TRUSTED procyon.toml (the base branch's); its [paths] lists are the default
      MERGE_PREFIXES     whitespace-separated AI-owned prefixes, overriding the config's ai_owned
      MERGE_ALLOW_FILES  whitespace-separated exact paths, overriding the config's guarded
      REQUIRED_CHECKS    whitespace-separated check names (default: build)
      REPRODUCE_CHECK    the reproduce job's name (default: reproduce); set but empty turns it off
      ANALYSES_PREFIX    where the analyses live (default: analyses/)
      RUBRICS_DIR        the rubrics that must all be green (default: this checkout's rubrics/)

    Raises ValueError on a bad config, prefix or rubrics directory."""
    env = os.environ if env is None else env
    prefixes, allow = merge.DEFAULT_PREFIXES, merge.DEFAULT_ALLOW
    if env.get("PATHS_CONFIG"):
        prefixes, allow = merge.load_paths_config(env["PATHS_CONFIG"])
    if env.get("MERGE_PREFIXES"):
        prefixes = tuple(env["MERGE_PREFIXES"].split())
    if "MERGE_ALLOW_FILES" in env:
        allow = tuple(env["MERGE_ALLOW_FILES"].split())
    policy = merge.MergePolicy(
        prefixes=tuple(prefixes), allow_files=tuple(allow),
        required_checks=tuple(env.get("REQUIRED_CHECKS", "").split())
        or merge.DEFAULT_REQUIRED_CHECKS,
        reproduce_check=env.get("REPRODUCE_CHECK", merge.DEFAULT_REPRODUCE_CHECK),
        analyses_prefix=env.get("ANALYSES_PREFIX", merge.DEFAULT_ANALYSES_PREFIX))
    return policy, set(rubric_order(env.get("RUBRICS_DIR") or RUBRICS_DIR))


def gh(args):
    return subprocess.run(["gh", *args], capture_output=True, text=True)


def gh_json(args):
    r = gh(args)
    if r.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)} failed: {r.stderr.strip()}")
    try:
        return json.loads(r.stdout or "null")
    except json.JSONDecodeError as e:
        raise RuntimeError(f"gh {' '.join(args)} returned non-JSON: {e}")


def gh_jsonl(args):
    """Run a `gh api` call whose --jq emits ONE JSON object per line (JSONL) and parse it line by line.
    Paginated array endpoints must be read this way: a bare `gh api --paginate` concatenates each page's
    array (`]` then `[`) into a single invalid-JSON stream, so json.loads would fail once a PR has more
    than one page of comments or timeline events."""
    r = gh(args)
    if r.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)} failed: {r.stderr.strip()}")
    out = []
    for line in (r.stdout or "").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def parse_ts(s):
    if not s:
        return EPOCH
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return EPOCH


def has_keep_label(pr):
    return bool({(l.get("name") or "").lower() for l in (pr.get("labels") or [])} & KEEP_LABELS)


# ---- pure decision helpers (unit-tested in tests/test_sweep.py) ----

def eviction_cutoff(head_dt, force_push_dts):
    """Evictions of the CURRENT head are those after the head became current: the later of the head
    commit's own date and the most recent force-push of the head ref. Using force-push events too means
    a force-push back to an older-dated commit still resets the count, instead of inheriting a prior
    head's evictions."""
    return max([head_dt, *force_push_dts])


def count_evictions(events, cutoff, app_login=None):
    """removed_from_merge_queue timeline events after `cutoff` — how many times the QUEUE kicked this
    head. The timeline event carries no SHA, so the cutoff is how we scope it to the current head.

    Removals made by our own App are excluded: the sweep dequeues a PR whose merge base moved while
    it was being enqueued (recheck_after_enqueue), and GitHub records that as the same
    `removed_from_merge_queue` event. Counting those would make a PR the queue never rejected look
    repeatedly rejected and escalate it to update_branch and eventually `needs-rebase`."""
    app_login = app_login or review_bot()
    return sum(1 for e in events
               if e.get("event") == "removed_from_merge_queue"
               and parse_ts(e.get("created_at")) > cutoff
               and not same_actor(e.get("actor"), app_login))


def classify_update(returncode, output):
    """Classify an update-branch result into updated / skip (benign race) / conflict / error. A racing
    push and a real merge conflict are BOTH HTTP 422, so check the head-moved messages BEFORE conflict;
    only an explicit conflict message means the PR needs a rebase. Unknown validation 422s are benign
    (retried next sweep); only auth/permission/server faults are real errors."""
    low = output.lower()
    if returncode == 0:
        return "updated"
    if ("expected_head_sha" in low or "head branch was modified" in low or "does not match" in low
            or "head has been modified" in low):
        return "skip"
    if "conflict" in low:
        return "conflict"
    if "422" in low or "unprocessable" in low:
        return "skip"
    return "error"


# Enqueue outcomes that are NOT failures: the PR is already in the queue (a concurrent auto-merge
# enqueued it first), the head moved, or GitHub does not currently consider it mergeable — all retried
# on a later sweep. GitHub phrases "already queued" as "Pull request is already in the queue", which
# matches neither "already queued" nor "already in the merge queue", so it is listed explicitly.
ENQUEUE_BENIGN = ("already queued", "already in the merge queue", "already in the queue",
                  "expected head", "head has been modified", "not mergeable", "mergeable state",
                  "is not mergeable")


def enqueue_is_benign(output):
    """True if an enqueue's failure output is a benign race (already queued / head moved / not yet
    mergeable) rather than a real fault — those are no-ops a later sweep retries, not failures."""
    low = (output or "").lower()
    return any(b in low for b in ENQUEUE_BENIGN)


def decide_action(*, merge_ok, in_queue, evictions_at_head, behind, escalate=EVICT_ESCALATE):
    """Pure policy: given the merge gate's verdict and the PR's queue history, what should the sweep do?
    Returns (action, reason) with action in {skip, enqueue, update_branch, flag}.

      not green / outside the policy ..... skip (decide_from_comments already refused it)
      already in the merge queue ......... skip (it is progressing)
      evicted < escalate times ........... enqueue (re-enqueue; the queue rebuild is the real test)
      evicted >= escalate, behind main ... update_branch (queue proved this head cannot merge; re-test
                                           + re-review against current main)
      evicted >= escalate, not behind .... flag (an eviction the sweep cannot resolve by updating)
    """
    if not merge_ok:
        return "skip", "not mergeable by the gate"
    if in_queue:
        return "skip", "already in the merge queue"
    if evictions_at_head >= escalate:
        if behind > 0:
            return "update_branch", (f"evicted {evictions_at_head}x at this head and {behind} commit(s) "
                                     "behind main; updating onto main to re-test and re-review")
        return "flag", (f"evicted {evictions_at_head}x at this head but not behind main; "
                        "needs a human look")
    return "enqueue", (f"green and not queued ({evictions_at_head} prior eviction(s) at head); "
                       "re-enqueuing")


# ---- gh-backed gather + execute ----

def queue_entries():
    """Every merge-queue entry for main: number, PR node id and enqueue time.

    FAILS CLOSED. A truncated connection or a partial GraphQL response would otherwise read as "the
    queue is empty", and the sweep would re-enqueue what is already queued. So `hasNextPage` on the
    entries connection, or any top-level `errors`, raises.
    """
    q = gh_json(["api", "graphql", "-f", "query="
                 '{repository(owner:"%s",name:"%s"){mergeQueue(branch:"main"){'
                 'entries(first:100){pageInfo{hasNextPage}nodes{enqueuedAt '
                 'pullRequest{number id}}}}}}'
                 % tuple(REPO.split("/", 1))])
    if (q or {}).get("errors"):
        raise RuntimeError(f"merge-queue query returned errors: {(q or {}).get('errors')}")
    mq = (((q or {}).get("data") or {}).get("repository") or {}).get("mergeQueue") or {}
    conn = mq.get("entries") or {}
    if ((conn.get("pageInfo") or {}).get("hasNextPage")):
        raise RuntimeError("merge queue has more than 100 entries; refusing to read it partially")
    out = []
    for n in conn.get("nodes") or []:
        pr = n.get("pullRequest") or {}
        if not pr:
            continue
        out.append({"number": pr["number"], "node_id": pr.get("id"),
                    "enqueued_at": n.get("enqueuedAt")})
    return out


def queue_numbers(entries=None):
    """PR numbers currently in the merge queue for main (skip these — they are already progressing)."""
    return {e["number"] for e in (queue_entries() if entries is None else entries)}


def pull_is_queued(node_id):
    """Read current queue membership for one PR node, failing closed on GraphQL errors."""
    q = gh_json(["api", "graphql", "-f", "query="
                 "query($id:ID!){node(id:$id){... on PullRequest{isInMergeQueue}}}",
                 "-f", f"id={node_id}"])
    if (q or {}).get("errors"):
        raise RuntimeError(f"merge-queue membership query returned errors: {(q or {}).get('errors')}")
    node = (((q or {}).get("data") or {}).get("node") or {})
    return node.get("isInMergeQueue") is True


def dequeue(pr, node_id):
    """Remove a PR from the merge queue: the diff it was enqueued for is no longer the reviewed one.

    NOTE the mutation takes `id`, not `pullRequestId` as enqueuePullRequest does, and it is the PULL
    REQUEST's node id, not the queue entry's. Benign outcomes differ from enqueue's too: the entry
    being gone already is a race we lose harmlessly, whereas "not mergeable" is meaningless here, so
    this does not reuse enqueue_is_benign. Auth, permission and server faults stay real failures."""
    if DRY_RUN:
        print(f"[dry-run] would dequeue #{pr}")
        return True
    try:
        if not pull_is_queued(node_id):
            print(f"#{pr}: dequeue not needed (already absent from the queue)")
            return True
    except RuntimeError as e:
        print(f"#{pr}: cannot read queue membership before dequeue: {e}", file=sys.stderr)
        return False
    r = gh(["api", "graphql", "-f", "query="
            "mutation($id:ID!){dequeuePullRequest(input:{id:$id}){mergeQueueEntry{position}}}",
            "-f", f"id={node_id}"])
    out = (r.stdout or "") + (r.stderr or "")
    low = out.lower()
    if r.returncode == 0 and "errors" not in low:
        print(f"dequeued #{pr}")
        return True
    if any(b in low for b in ("not in the queue", "not in the merge queue", "already merged",
                              "could not resolve", "not found")):
        print(f"#{pr}: dequeue not applied (benign — already gone): {out.strip()}")
        return True
    try:
        if not pull_is_queued(node_id):
            print(f"#{pr}: dequeue raced with another removal; already absent")
            return True
    except RuntimeError as e:
        print(f"#{pr}: cannot re-read queue membership after dequeue failure: {e}", file=sys.stderr)
        return False
    print(f"#{pr}: unexpected dequeue failure: {out.strip()}", file=sys.stderr)
    return False


def current_head(pr):
    """The PR's head right now — re-read just before acting so a push mid-sweep is never acted on."""
    return (gh_json(["pr", "view", str(pr), "--repo", REPO, "--json", "headRefOid"]) or {}).get("headRefOid", "")


def merge_base_now(pr, head):
    """The merge base of the PR's CURRENT base and `head`, re-read just before acting: a retarget
    or a rewritten base changes the reviewed diff under the same head, and enqueueing binds only the
    head. Raises RuntimeError when it cannot be read or the PR no longer targets main."""
    v = gh_json(["pr", "view", str(pr), "--repo", REPO, "--json", "baseRefName,baseRefOid"]) or {}
    if v.get("baseRefName") != "main" or not v.get("baseRefOid"):
        raise RuntimeError(f"base is now {v.get('baseRefName') or 'unknown'}, not main")
    cmp = gh_json(["api", f"/repos/{REPO}/compare/{v['baseRefOid']}...{head}?per_page=1"]) or {}
    merge_base = (cmp.get("merge_base_commit") or {}).get("sha") or ""
    if not merge_base:
        raise RuntimeError("no merge base from the compare API")
    return merge_base


def recheck_after_enqueue(pr, node_id, head, merge_base):
    """Re-read the merge base straight after enqueueing (the mutation binds only the head) and
    dequeue if it moved or can no longer be read, so a retarget or base rewrite racing the enqueue
    never leaves the PR queued on a review of another diff. Returns False only on a failed dequeue."""
    try:
        if merge_base_now(pr, head) == merge_base:
            return True
        why = "moved"
    except RuntimeError as e:
        why = f"could not be re-read ({e})"
    print(f"#{pr}: merge base {why} while enqueueing; dequeuing")
    return dequeue(pr, node_id)


def enqueue(pr, node_id, head):
    """Hand the PR to the merge queue, bound to the reviewed head (expectedHeadOid rejects a racing
    push). Benign outcomes (already queued, head moved, not yet mergeable) are not failures."""
    if DRY_RUN:
        print(f"[dry-run] would enqueue #{pr} ({head[:7]})")
        return True
    r = gh(["api", "graphql", "-f", "query="
            "mutation($prId:ID!,$headOid:GitObjectID!){enqueuePullRequest("
            "input:{pullRequestId:$prId,expectedHeadOid:$headOid}){mergeQueueEntry{position state}}}",
            "-f", f"prId={node_id}", "-f", f"headOid={head}"])
    out = (r.stdout or "") + (r.stderr or "")
    if r.returncode == 0 and "errors" not in out.lower():
        print(f"enqueued #{pr}: {out.strip()}")
        return True
    if enqueue_is_benign(out):
        print(f"#{pr}: enqueue not applied (benign — a later sweep retries): {out.strip()}")
        return True
    print(f"#{pr}: unexpected enqueue failure: {out.strip()}", file=sys.stderr)
    return False


def update_branch(pr, head):
    """Update the PR branch onto current main (merge base into head), bound to the reviewed head. Returns
    classify_update's verdict: updated / skip (benign race) / conflict / error."""
    if DRY_RUN:
        print(f"[dry-run] would update-branch #{pr} onto main")
        return "updated"
    r = gh(["api", "--method", "PUT", f"/repos/{REPO}/pulls/{pr}/update-branch",
            "-f", f"expected_head_sha={head}"])
    verdict = classify_update(r.returncode, (r.stdout or "") + (r.stderr or ""))
    msg = ((r.stdout or "") + (r.stderr or "")).strip()
    if verdict == "error":
        print(f"#{pr}: unexpected update-branch failure: {msg}", file=sys.stderr)
    else:
        print(f"#{pr}: update-branch -> {verdict}: {msg}")
    return verdict


def flag(pr, head, comments, *, worker=True, reason="This head needs reconciliation against main after repeated queue evictions."):
    """Publish a head-bound handoff before labelling it, repairing partial failures on retry."""
    if DRY_RUN:
        action = "request worker reconciliation" if worker else "request human diagnosis (already up to date)"
        print(f"[dry-run] would {action} for #{pr} ({head[:7]}): {reason}")
        return True
    if head not in rebase_request_heads(comments, stalled=not worker):
        template = REBASE_COMMENT if worker else STALLED_COMMENT
        c = gh(["pr", "comment", str(pr), "--repo", REPO, "--body",
                template.format(sha=head[:7], head=head, reason=reason)])
        if c.returncode != 0:
            print(f"#{pr}: handoff comment failed: {c.stderr.strip()}", file=sys.stderr)
            return False
    r = gh(["pr", "edit", str(pr), "--repo", REPO, "--add-label", NEEDS_REBASE_LABEL])
    if r.returncode != 0:
        gh(["label", "create", NEEDS_REBASE_LABEL, "--repo", REPO, "--force", "--color", "D93F0B",
            "--description", "Merge recovery requested; use keep to pause"])
        r = gh(["pr", "edit", str(pr), "--repo", REPO, "--add-label", NEEDS_REBASE_LABEL])
    if r.returncode != 0:
        print(f"#{pr}: handoff label failed: {r.stderr.strip()}", file=sys.stderr)
        return False
    print(f"flagged #{pr} {NEEDS_REBASE_LABEL} at {head[:7]}")
    return True


def reconcile_rebase_request(pr, head, labels, comments):
    """Wait on a pending head; clear our stale label after a push, before reading readiness.

    Returns waiting / ready / error. No recorded request means a human/legacy label
    that this helper must not remove.
    """
    worker_heads = rebase_request_heads(comments)
    requested = worker_heads | rebase_request_heads(comments, stalled=True)
    labelled = NEEDS_REBASE_LABEL in {(l.get("name") or "").lower() for l in labels}
    if head in requested:
        if not labelled and not flag(pr, head, comments, worker=head in worker_heads):
            return "error"
        actor = "its worker to reconcile" if head in worker_heads else "human diagnosis of"
        print(f"#{pr}: waiting for {actor} head {head[:7]}")
        return "waiting"
    if labelled and requested:
        if DRY_RUN:
            print(f"[dry-run] would clear stale {NEEDS_REBASE_LABEL} from #{pr}")
        else:
            if current_head(pr) != head:
                return "waiting"
            r = gh(["pr", "edit", str(pr), "--repo", REPO, "--remove-label", NEEDS_REBASE_LABEL])
            if r.returncode != 0:
                return "error"
    return "ready"


def recover_branch(pr, head, is_fork, comments):
    """The App's installation cannot write a fork; the fork's own worker has that access."""
    if is_fork is True:
        return flag(pr, head, comments, reason=(
            "The review App cannot update this contributor-owned fork. "
            "This is an access boundary, not evidence of a merge conflict."))
    if is_fork is not False:
        print(f"#{pr}: cannot determine head-repository ownership; refusing update", file=sys.stderr)
        return False
    res = update_branch(pr, head)
    if res == "conflict":
        return flag(pr, head, comments, reason="Updating this branch onto main hit a merge conflict.")
    return res != "error"


def main():
    if not REPO:
        print("merge-sweep: REPO env is required", file=sys.stderr)
        return 1
    try:
        policy, required = policy_from_env()
    except (ValueError, OSError) as e:
        print(f"merge-sweep: bad merge policy ({e})", file=sys.stderr)
        return 1
    failures = 0
    suffix = " [dry-run]" if DRY_RUN else ""
    try:
        entries = queue_entries()
        in_queue = queue_numbers(entries)
    except RuntimeError as e:
        print(f"merge-sweep: cannot read the merge queue ({e}); aborting", file=sys.stderr)
        return 1
    prs = gh_json(["pr", "list", "--repo", REPO, "--state", "open", "--limit", "1000",
                   "--json", "number,isDraft,labels"]) or []
    cand = [p for p in prs if p.get("isDraft") is False and not has_keep_label(p)]
    print(f"merge-sweep: {len(cand)} candidate PR(s); {len(in_queue)} already queued{suffix}")

    for p in cand:
        n = p["number"]
        if n in in_queue:
            continue
        try:
            v = gh_json(["pr", "view", str(n), "--repo", REPO, "--json",
                         "headRefOid,baseRefName,baseRefOid,id,labels,statusCheckRollup,"
                         "isCrossRepository"])
            head = v["headRefOid"]
            if (v.get("baseRefName") or "") != "main":
                continue   # the sweep only drives PRs targeting main (the merge queue is main's)
            comments = gh_jsonl(["api", "--paginate", f"/repos/{REPO}/issues/{n}/comments?per_page=100",
                                 "--jq", ".[] | {body, updated_at, created_at, author: .user.login}"])
            handoff = reconcile_rebase_request(n, head, v.get("labels") or [], comments)
            if handoff != "ready":
                failures += handoff == "error"
                continue
            # The merge base binds the review to the diff it judged; the changed paths come from
            # the same git helper as merge-only (`gh pr diff` refuses >300 files). pr_diff's git
            # calls are time- and size-bounded and raise RuntimeError, so one PR cannot stall or
            # kill the sweep.
            cmp = gh_json(["api", f"/repos/{REPO}/compare/{v['baseRefOid']}...{head}?per_page=1"])
            merge_base = ((cmp or {}).get("merge_base_commit") or {}).get("sha") or ""
            if not merge_base:
                raise RuntimeError("no merge base from the compare API")
            paths = pr_diff(REPO, n, head, merge_base)
            decision = decide_from_comments(comments, head, required, paths,
                                            ci.from_rollup(v.get("statusCheckRollup")), policy,
                                            merge_base_sha=merge_base)
            if not decision["merge"]:
                continue   # not green at head / outside the policy — the normal gate would not merge it
            behind = int((cmp or {}).get("behind_by") or 0)
            head_dt = parse_ts((gh_json(["api", f"/repos/{REPO}/commits/{head}"]) or {})
                               .get("commit", {}).get("committer", {}).get("date"))
            tl = gh_jsonl(["api", "--paginate", f"/repos/{REPO}/issues/{n}/timeline?per_page=100",
                           "--jq", ".[] | {event, created_at, actor: .actor.login}"])
            force_pushes = [parse_ts(e.get("created_at")) for e in tl
                            if e.get("event") == "head_ref_force_pushed"]
            evicted = count_evictions(tl, eviction_cutoff(head_dt, force_pushes))
        except (RuntimeError, KeyError, IndexError) as e:
            print(f"#{n}: state fetch failed ({e}); skipping this round", file=sys.stderr)
            continue
        action, reason = decide_action(merge_ok=True, in_queue=False, evictions_at_head=evicted,
                                       behind=behind)
        # Re-read the head and the merge base right before acting: if a push, a retarget or a base
        # rewrite landed during the sweep, the decision (and the green review) is for a diff that is no
        # longer current — skip rather than act on it.
        if action != "skip" and not DRY_RUN:
            try:
                if current_head(n) != head:
                    print(f"#{n}: head moved during the sweep; skipping")
                    continue
                if merge_base_now(n, head) != merge_base:
                    print(f"#{n}: merge base moved during the sweep (retargeted or base rewritten); "
                          "skipping")
                    continue
            except RuntimeError as e:
                print(f"#{n}: head/merge-base re-check failed ({e}); skipping", file=sys.stderr)
                continue
        print(f"#{n} ({head[:7]}): {action} — {reason}")
        if action == "enqueue":
            failures += not enqueue(n, v["id"], head)
            if not DRY_RUN:
                failures += not recheck_after_enqueue(n, v["id"], head, merge_base)
        elif action == "update_branch":
            failures += not recover_branch(n, head, v.get("isCrossRepository"), comments)
        elif action == "flag":
            failures += not flag(n, head, comments, worker=False)

    if failures:
        print(f"merge-sweep: {failures} action(s) failed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        print(f"merge-sweep: {e}", file=sys.stderr)
        sys.exit(1)
