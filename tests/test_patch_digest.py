#!/usr/bin/env python3
"""Approvals carry across commits that leave the PR's own change untouched.

A stacked PR whose parent squash-merges must take the new base (merge-from-base or rebase); its
head moves, its diff does not. Before this, every approval went stale and the freshness sweep
re-ran all of them — one full review per PR per parent landing. `patch_digest` identifies the
change independently of the commit, and `carry_forward` re-pins approvals made on the same digest
under the same rubric text. Dependency-free: run with `python tests/test_patch_digest.py`.
"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "runner"))
import casefile  # noqa: E402
from verdict import state_of  # noqa: E402

fails = 0
def check(name, got, want):
    global fails
    ok = got == want
    print(f"[{'OK ' if ok else 'XX '}] {name}: {got!r}")
    fails += not ok

DIFF = """diff --git a/foo.py b/foo.py
index 1111111..2222222 100644
--- a/foo.py
+++ b/foo.py
@@ -10,6 +10,7 @@ def before
 context
+added = compute(1)
 more context
"""
# The same change after a rebase: new blob ids and shifted hunk offsets, same section label.
REBASED = DIFF.replace("1111111..2222222", "3333333..4444444").replace("@@ -10,6 +10,7 @@", "@@ -42,6 +42,7 @@")

d = casefile.patch_digest(DIFF)
check("digest is versioned",                d.startswith(casefile.PATCH_DIGEST_VERSION + ":"), True)
check("bytes and str agree",                casefile.patch_digest(DIFF.encode()), d)
check("rebase keeps the digest",            casefile.patch_digest(REBASED), d)
def differs(name, text):
    check(name, casefile.patch_digest(text) == d, False)
differs("a changed line changes it",         DIFF.replace("compute(1)", "compute(2)"))
differs("a changed context line changes it", DIFF.replace(" more context", " other context"))
differs("whitespace inside a line counts",   DIFF.replace("+added =", "+added  ="))
differs("the hunk section label counts",     DIFF.replace("@@ def before", "@@ def other"))
differs("the file mode counts",              DIFF.replace("2222222 100644", "2222222 100755"))
differs("line endings count",                DIFF.replace("\n", "\r\n"))
differs("the file name counts",              DIFF.replace("foo.py", "bar.py"))
check("empty diff has no digest",           casefile.patch_digest(""), None)
BINARY = "diff --git a/x.png b/x.png\nindex 1111111..2222222 100644\nBinary files a/x.png and b/x.png differ\n"
check("binary change has no digest",        casefile.patch_digest(BINARY), None)
check("binary patch has no digest",         casefile.patch_digest(BINARY.replace("Binary files a/x.png and b/x.png differ", "GIT binary patch\nliteral 3\n")), None)
# Content lines that happen to start like headers are prefixed and so are never normalised.
check("content lines are not headers",      casefile.patch_digest(DIFF.replace("+added = compute(1)", "+index 1..2")) == casefile.patch_digest(DIFF.replace("+added = compute(1)", "+index 3..4")), False)

RV = "rubrics-v1"
def approved(sha, digest, rv=RV):
    return casefile.update_case_file({}, "nomenclature", {"verdict_obj": {"verdict": "approve"}}, sha, digest, rv)
def requested(sha, digest, rv=RV):
    return casefile.update_case_file({}, "reuse", {"verdict_obj": {"verdict": "request_changes"}}, sha, digest, rv)

# Approval at sha1; head moves to sha2 with the same patch: carried, green, provenance kept.
sm = {"nomenclature": approved("sha1", d)}
check("stale before carry",                 state_of(sm["nomenclature"], "sha2"), "stale")
check("carry reports the rubric",           casefile.carry_forward(sm, "sha2", d, RV), ["nomenclature"])
check("green after carry",                  state_of(sm["nomenclature"], "sha2"), "green")
check("origin recorded",                    sm["nomenclature"]["carried_from_sha"], "sha1")
check("where the model ran is immutable",   sm["nomenclature"]["reviewed_sha"], "sha1")
check("carry is idempotent",                casefile.carry_forward(sm, "sha2", d, RV), [])
# A second carry keeps the true origin, not the previous carried-to head.
casefile.carry_forward(sm, "sha3", d, RV)
check("second carry keeps the origin",      sm["nomenclature"]["carried_from_sha"], "sha1")
check("green on the third head",            state_of(sm["nomenclature"], "sha3"), "green")

# A different patch carries nothing; the approval stays stale and is swept as before.
sm = {"nomenclature": approved("sha1", d)}
check("changed patch carries nothing",      casefile.carry_forward(sm, "sha2", casefile.patch_digest(REBASED.replace("compute(1)", "compute(2)")), RV), [])
check("still stale",                        state_of(sm["nomenclature"], "sha2"), "stale")

# Different rubric text: the approval was made against another rubric, so it does not carry.
sm = {"nomenclature": approved("sha1", d)}
check("rubric change carries nothing",      casefile.carry_forward(sm, "sha2", d, "rubrics-v2"), [])

# A different plans commit: the approval was made against another plan, so it does not carry. The
# plans checkout is part of what a rubric judges, and the patch does not show it when the pin is
# unchanged in the diff's context but the staged tree differs.
def approved_with_plans(sha, plans):
    return casefile.update_case_file({}, "nomenclature", {"verdict_obj": {"verdict": "approve"}},
                                     sha, d, RV, plans)
sm = {"nomenclature": approved_with_plans("sha1", "plans-a")}
check("plans change carries nothing",       casefile.carry_forward(sm, "sha2", d, RV, "plans-b"), [])
check("unknown plans commit carries nothing", casefile.carry_forward(sm, "sha2", d, RV, None), [])
check("same plans commit carries",          casefile.carry_forward(sm, "sha2", d, RV, "plans-a"), ["nomenclature"])
sm = {"nomenclature": approved("sha1", d)}
check("approval without a plans commit does not carry to one",
      casefile.carry_forward(sm, "sha2", d, RV, "plans-a"), [])

# No diff on this invocation (no digest) carries nothing.
sm = {"nomenclature": approved("sha1", d)}
check("no digest carries nothing",          casefile.carry_forward(sm, "sha2", None, RV), [])

# Approvals recorded by the old engine (no digest, no rubric version) never match.
sm = {"nomenclature": approved("sha1", None, None)}
check("undigested approval not carried",    casefile.carry_forward(sm, "sha2", d, RV), [])
check("undigested approval stays stale",    state_of(sm["nomenclature"], "sha2"), "stale")

# A blocking verdict is never carried: it is re-judged on the new head as before, so a base change
# that fixes the finding is seen and its thread never claims a head it was not made on.
sm = {"reuse": requested("sha1", d)}
check("blocker is not carried",             casefile.carry_forward(sm, "sha2", d, RV), [])
check("blocker keeps its verdict",          state_of(sm["reuse"], "sha2"), "blocking_request")
check("blocker still judged at sha1",       sm["reuse"]["reviewed_sha"], "sha1")

# A fresh run on the new head drops the carried provenance.
sm = {"nomenclature": approved("sha1", d)}
casefile.carry_forward(sm, "sha2", d, RV)
casefile.update_case_file(sm, "nomenclature", {"verdict_obj": {"verdict": "approve"}}, "sha3", d, RV)
check("fresh run clears carried_from",      "carried_from_sha" in sm["nomenclature"], False)

print("PASS" if not fails else f"FAIL ({fails})")
sys.exit(1 if fails else 0)
