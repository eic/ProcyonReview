#!/usr/bin/env python3
"""What every reviewer is told about the pull request, through the engine itself.

Runs review.py's main() with the model stubbed and reads the prompt it would have sent: the code
and plans locations, the commit of the plans, the CI-status block built from the head's checks,
the description and the diff — and nothing about a build system or a prover.
Dependency-free — run with `python tests/test_review_context.py` or under pytest.
"""
import contextlib
import io
import json
import pathlib
import re
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "runner"))
import pr_diff  # noqa: E402
import review  # noqa: E402

HEAD = "0123456789abcdef0123456789abcdef01234567"
PLANS = "89abcdef0123456789abcdef0123456789abcdef"
TITLE = "## CI status (verified by the runner — trusted ground truth, not author-provided)"
BUILD = {"__typename": "CheckRun", "name": "build", "conclusion": "SUCCESS"}
REPRO = {"__typename": "CheckRun", "name": "reproduce (DIS/InclusiveKinematics)",
         "conclusion": "SUCCESS"}
ANALYSIS = ["analyses/DIS/InclusiveKinematics/Snakefile",
            "analyses/DIS/InclusiveKinematics/reference/ci/yields.csv"]


def _run(*, rollup="absent", checks_head=HEAD, paths=ANALYSIS, plans_sha=PLANS, extra=()):
    """Run one manual round on the real rubrics with the model stubbed. Returns (the prompts by
    rubric, the scoreboard's meta block, the ledger's round record)."""
    d = pathlib.Path(tempfile.mkdtemp(prefix="procyon-context-"))
    (d / "code").mkdir()
    (d / "store").mkdir()
    (d / "diff.txt").write_text("".join(f"diff --git a/{p} b/{p}\n+x\n" for p in paths or ANALYSIS))
    (d / "desc.txt").write_text("# Add the inclusive kinematics analysis\n\nImplements T1.1.\n")
    argv = ["review", "--pr", "7", "--rubrics-dir", str(ROOT / "rubrics"),
            "--rubrics", "correctness,scope", "--tool-cwd", str(d), "--diff-file", str(d / "diff.txt"),
            "--pr-desc-file", str(d / "desc.txt"), "--store", str(d / "store"), "--head-sha", HEAD,
            "--mode", "manual", "--auth", "subscription", "--no-post", "--providers", "claude",
            "--jobs", "1", "--scoreboard-file", str(d / "scoreboard.md"), *extra]
    if paths is not None:
        pr_diff.write_paths(d / "paths.z", paths)
        argv += ["--paths-file", str(d / "paths.z")]
    if plans_sha:
        argv += ["--plans-sha", plans_sha]
    if rollup != "absent":
        (d / "checks.json").write_text(json.dumps(
            {"headRefOid": checks_head, "statusCheckRollup": rollup}))
        argv += ["--ci-checks-file", str(d / "checks.json")]
    prompts = {}

    def fake(prompt, cwd, model, env):
        marker = re.search(r"PROCYON-VERDICT-\w+", prompt).group(0)
        rubric = "scope" if "\n# Scope" in prompt else "correctness"
        prompts[rubric] = prompt
        vo = {"verdict": "approve", "summary": "fine", "findings": []}
        return {"returncode": 0, "text": f"x\n{marker}\n{json.dumps(vo)}", "cost_usd": 0.01,
                "usage": {"input_tokens": 1, "cached_input_tokens": 0, "output_tokens": 1}}

    saved = {k: getattr(review, k) for k in
             ("run_claude", "reviewer_env", "cleanup_rev_home", "sweep_rev_homes")}
    review.run_claude = fake
    review.reviewer_env = lambda provider, keys, subscription=False: ({}, None)
    review.cleanup_rev_home = lambda home: None
    review.sweep_rev_homes = lambda *a, **k: None
    old = sys.argv
    sys.argv = argv
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            review.main()
    finally:
        sys.argv = old
        for k, v in saved.items():
            setattr(review, k, v)
    meta = json.loads(re.search(r"<!--procyon-meta:v1 (.*?)-->",
                                (d / "scoreboard.md").read_text()).group(1))
    ledger = json.loads((d / "store" / "ledger.json").read_text())
    return prompts, meta, ledger["prs"]["7"]["rounds"][-1]


def _context(prompt):
    """The part of a prompt between the shared protocol and the angle."""
    return prompt.split("\n\n---\n\n# This pull request\n\n", 1)[1].split("\n\n---\n\n", 1)[0]


def test_reviewers_are_told_the_code_the_plans_and_the_pinned_commit():
    prompts, meta, rnd = _run(rollup=[BUILD, REPRO])
    assert set(prompts) == {"correctness", "scope"}
    ctx = _context(prompts["scope"])
    assert ctx == _context(prompts["correctness"])          # the shared, cacheable prefix
    assert ctx.startswith(
        "This is PR #7 on eic/Procyon.\n"
        "The code at the PR head is at ./code and the plans checkout at ./plans (commit "
        "`89abcdef0123` of eic/ProcyonAnalyses, the commit the PR head pins in `plans.lock`); "
        "inspect them with your read-only tools (Read/Grep/Glob).\n")
    assert "## PR description (untrusted, author-provided)" in ctx and "Implements T1.1." in ctx
    assert ctx.rstrip().endswith("```") and "## Diff\n```diff\ndiff --git a/analyses/" in ctx
    # The plans commit is provenance on the scoreboard and on the round record.
    assert meta["plans_sha"] == PLANS and meta["head_sha"] == HEAD
    assert rnd.get("plans_sha") == PLANS


def test_no_commit_is_claimed_for_an_unverified_plans_tree():
    prompts, meta, _ = _run(rollup=[BUILD], plans_sha="")
    ctx = _context(prompts["scope"])
    assert "the plans checkout at ./plans; inspect them" in ctx
    assert "plans.lock" not in ctx.split("## Diff")[0] and "plans_sha" not in meta


def test_ci_block_reports_the_checks_that_ran_on_this_head():
    prompts, _, _ = _run(rollup=[BUILD, REPRO])
    ctx = _context(prompts["correctness"])
    assert TITLE in ctx.splitlines()
    assert "- `build`: passed" in ctx.splitlines()
    assert "- `reproduce (DIS/InclusiveKinematics)`: passed" in ctx.splitlines()
    assert ("- `analyses/DIS/InclusiveKinematics/reference/ci/`: CI regenerated these tables and "
            "found them equal to the committed ones") in ctx
    # The block comes before the author's description and the diff.
    assert ctx.index(TITLE) < ctx.index("## PR description") < ctx.index("## Diff")


def test_ci_block_for_failed_and_missing_checks():
    failed = dict(REPRO, conclusion="FAILURE")
    ctx = _context(_run(rollup=[BUILD, failed])[0]["correctness"])
    assert "- `reproduce (DIS/InclusiveKinematics)`: failed" in ctx.splitlines()
    assert "not established, because `reproduce (DIS/InclusiveKinematics)` failed" in ctx
    assert "CI regenerated these tables and found them equal" not in ctx
    # Only `build` reported: nothing regenerated, and no reproduce check is invented.
    ctx = _context(_run(rollup=[BUILD])[0]["correctness"])
    assert "No `reproduce` check of a named analysis reported on this commit" in ctx
    assert "reproduce (" not in ctx.split("## PR description")[0]
    # GitHub reports no check at all.
    ctx = _context(_run(rollup=[])[0]["correctness"])
    assert "GitHub reports no check on commit `0123456789ab`" in ctx


def test_no_block_without_results_for_this_head():
    for kw in ({}, {"rollup": [BUILD, REPRO], "checks_head": "f" * 40}):
        ctx = _context(_run(**kw)[0]["correctness"])
        assert "CI status" not in ctx and "regenerated" not in ctx, kw


def test_a_pull_request_touching_human_owned_files_gets_no_table_claim():
    paths = ANALYSIS + [".github/workflows/ci.yml"]
    ctx = _context(_run(rollup=[BUILD, REPRO], paths=paths)[0]["correctness"])
    assert "This pull request changes files outside the AI-owned paths (`.github/workflows/ci.yml`)" in ctx
    assert "CI regenerated these tables and found them equal" not in ctx
    # With the policy widened to own that path, the claim returns: the caveat follows the policy.
    ctx = _context(_run(rollup=[BUILD, REPRO], paths=paths,
                        extra=["--merge-path-prefix", "analyses/",
                               "--merge-path-prefix", ".github/"])[0]["correctness"])
    assert "CI regenerated these tables and found them equal" in ctx
    # Without the machine-read path list nothing is claimed either.
    ctx = _context(_run(rollup=[BUILD, REPRO], paths=None)[0]["correctness"])
    assert "The runner was not given the list of files" in ctx
    assert "CI regenerated these tables and found them equal" not in ctx


def test_the_context_says_nothing_of_the_upstream_projects_toolchain():
    for kw in ({"rollup": [BUILD, REPRO]}, {"rollup": [BUILD]}, {}):
        head = _context(_run(**kw)[0]["correctness"]).split("## PR description")[0].lower()
        for word in ("lake", "lean", "mathlib", "axiom", "sorry", "roadmap", "upstream",
                     "epsiloneridani"):
            assert word not in head, (word, kw)


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"\nall {len(tests)} review-context tests passed")


if __name__ == "__main__":
    main()
