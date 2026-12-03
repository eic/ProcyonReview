#!/usr/bin/env python3
"""Focused tests for the user-facing procyon-review CLI."""
import contextlib
import io
import json
import os
import pathlib
import sys
import tempfile
import types
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "runner"))
import cli  # noqa: E402


def test_pr_ref_oids_uses_old_gh_compatible_rest_fields():
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return types.SimpleNamespace(
            stdout=json.dumps({"head": {"sha": "head-sha"}, "base": {"sha": "base-sha"}})
        )

    original = cli.run
    cli.run = fake_run
    try:
        assert cli.pr_ref_oids("owner/repo", 42) == ("head-sha", "base-sha")
    finally:
        cli.run = original

    assert len(calls) == 1
    cmd, kwargs = calls[0]
    assert cmd[:2] == ["gh", "api"] and cmd[2].endswith("/pulls/42"), calls
    assert kwargs.get("capture") is True


def test_pr_ref_lookup_does_not_require_new_pr_view_field():
    source = pathlib.Path(cli.__file__).read_text()
    assert '"headRefOid,baseRefOid"' not in source


def test_claude_model_reaches_engine_and_flag_overrides_worker_environment():
    class EngineCalled(Exception):
        def __init__(self, cmd):
            self.cmd = cmd

    def fake_run(cmd, **kwargs):
        if len(cmd) > 1 and pathlib.Path(cmd[1]).name == "review.py":
            raise EngineCalled(cmd)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    cases = [
        ("", [], None),
        # Whitespace-only is truthy and easy to produce from a CI variable; it must not reach
        # the engine and fail there as an unpriced model.
        ("   ", [], None),
        ("claude-fable-5-1", [], "claude-fable-5-1"),
        ("", ["--claude-model", "  claude-fable-5-1  "], "claude-fable-5-1"),
        ("", ["--claude-model", "claude-fable-5-1"], "claude-fable-5-1"),
        ("claude-fable-5-1", ["--claude-model", "claude-opus-5"], "claude-opus-5"),
    ]
    for env_model, flags, expected in cases:
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            argv = ["procyon-review", "1", "--reviewer", "claude", "--no-archive",
                    "--workdir", tmp, "--store", tmp + "/store",
                    "--submitted-by", "test-reviewer", *flags]
            stack.enter_context(patch.object(sys, "argv", argv))
            stack.enter_context(patch.dict(os.environ, {"PROCYON_CLAUDE_MODEL": env_model}))
            stack.enter_context(patch.object(cli, "run", fake_run))
            stack.enter_context(patch.object(cli, "need"))
            stack.enter_context(patch.object(cli.shutil, "which",
                                            side_effect=lambda name: "/bin/claude" if name == "claude" else None))
            stack.enter_context(patch.object(cli.subprocess, "run", return_value=types.SimpleNamespace(
                returncode=0, stdout=b"diff --git a/x.py b/x.py\n+x\n", stderr=b"")))
            stack.enter_context(patch.object(cli, "resolve_repo_dir",
                                            return_value=pathlib.Path(cli.__file__).resolve().parent.parent))
            stack.enter_context(patch.object(cli, "pr_ref_oids", return_value=("a" * 40, "b" * 40)))
            stack.enter_context(patch.object(cli, "gh_json", return_value={}))
            stack.enter_context(patch.object(cli, "stage_plans", return_value="d" * 40))
            stack.enter_context(patch.object(cli, "fetch_thread_replies", return_value={}))
            stack.enter_context(patch.object(cli, "rubrics_repo_sha", return_value=("c" * 40, False)))
            stack.enter_context(patch.object(cli, "merge_base_sha", return_value="b" * 40))
            stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
            try:
                cli.main()
            except EngineCalled as call:
                cmd = call.cmd
            else:
                raise AssertionError("CLI did not invoke the review engine")
            actual = cmd[cmd.index("--claude-model") + 1] if "--claude-model" in cmd else None
            assert actual == expected, (env_model, flags, cmd)



def test_unresolved_merge_base_stops_before_the_diff_or_review():
    # A scoreboard without a merge base can never pass the merge gate, so nothing may be spent.
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
        argv = ["procyon-review", "1", "--reviewer", "claude", "--no-archive",
                "--workdir", tmp, "--store", tmp + "/store", "--submitted-by", "test-reviewer"]
        stack.enter_context(patch.object(sys, "argv", argv))
        stack.enter_context(patch.object(cli, "run", fake_run))
        stack.enter_context(patch.object(cli, "need"))
        stack.enter_context(patch.object(cli.shutil, "which",
                                         side_effect=lambda n: "/bin/claude" if n == "claude" else None))
        sub = stack.enter_context(patch.object(cli.subprocess, "run"))
        stack.enter_context(patch.object(cli, "resolve_repo_dir",
                                         return_value=pathlib.Path(cli.__file__).resolve().parent.parent))
        stack.enter_context(patch.object(cli, "pr_ref_oids", return_value=("a" * 40, "b" * 40)))
        stack.enter_context(patch.object(cli, "merge_base_sha", return_value=""))
        stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
        try:
            cli.main()
        except SystemExit as e:
            assert e.code == 1
        else:
            raise AssertionError("CLI went on without a merge base")
    sub.assert_not_called()                     # no pr_diff run
    assert not any(len(c) > 1 and str(c[1]).endswith("review.py") for c in calls)

def test_fable_review_preserves_exact_model_and_reported_cost():
    # Exercise the actual engine dispatch and ledger, with only model I/O stubbed.
    import test_billing as billing
    import pricing

    model = "claude-fable-5-1"
    seen = []

    def fake_claude(prompt, cwd, requested_model, env):
        seen.append(requested_model)
        return billing._fake_runner(prompt, cwd, requested_model, env)

    with contextlib.ExitStack() as stack:
        stack.enter_context(patch.object(billing.review, "run_claude", fake_claude))
        stack.enter_context(patch.object(billing.review, "reviewer_env", return_value=({}, None)))
        stack.enter_context(patch.object(billing.review, "cleanup_rev_home"))
        stack.enter_context(patch.object(billing.review, "sweep_rev_homes"))
        d, rd, store = billing._workspace(["correctness"])
        stack.callback(cli.shutil.rmtree, d)
        ledger = billing._run(store, rd, d / "diff.txt", mode="manual", rubrics=["correctness"],
                              extra=["--claude-model", model])
    assert seen == [model], seen
    assert ledger["prs"]["1"]["state"]["correctness"]["model"] == model
    assert ledger["prs"]["1"]["rounds"][0]["cost"] == billing.COST
    assert pricing.CACHE_READ[model] == 0.25


def _gh_checks(stdout, returncode=0):
    return lambda cmd, **kw: types.SimpleNamespace(returncode=returncode, stdout=stdout, stderr="")


def test_ci_checks_are_handed_to_the_engine_as_github_reported_them():
    # cli.py never interprets the checks: it writes GitHub's answer to a file and the engine
    # (runner/checks.py) reads it. The CLI must ask for exactly the two fields the engine needs.
    answer = json.dumps({"headRefOid": "a" * 40, "statusCheckRollup": [
        {"__typename": "CheckRun", "name": "build", "conclusion": "SUCCESS"}]})
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return types.SimpleNamespace(returncode=0, stdout=answer, stderr="")

    with tempfile.TemporaryDirectory() as tmp, patch.object(cli, "run", fake_run):
        out = pathlib.Path(tmp) / "ci_checks.json"
        assert cli.fetch_ci_checks("eic/Procyon", 7, "a" * 40, out) == str(out)
        assert out.read_text() == answer
    assert calls == [["gh", "pr", "view", "7", "--repo", "eic/Procyon",
                      "--json", "headRefOid,statusCheckRollup"]]


def test_ci_checks_of_another_head_or_a_failed_fetch_are_dropped():
    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(tmp) / "ci_checks.json"
        moved = json.dumps({"headRefOid": "b" * 40, "statusCheckRollup": []})
        for fake in (_gh_checks(moved), _gh_checks("", returncode=1), _gh_checks("not json"),
                     _gh_checks("[]")):
            with patch.object(cli, "run", fake):
                assert cli.fetch_ci_checks("eic/Procyon", 7, "a" * 40, out) == ""
            assert not out.exists()


def test_plans_lock_is_the_two_keys_the_code_repository_documents():
    sha = "0123456789abcdef0123456789abcdef01234567"
    good = f'repository = "eic/ProcyonAnalyses"\ncommit = "{sha}"\n'
    assert cli.read_plans_lock(good) == ("eic/ProcyonAnalyses", sha)
    for bad in ("", "not toml [",
                f'commit = "{sha}"\n',
                'repository = "eic/ProcyonAnalyses"\ncommit = "main"\n',
                f'repository = "eic/ProcyonAnalyses"\ncommit = "{sha.upper()}"\n',
                f'repository = "eic/ProcyonAnalyses"\ncommit = "{sha[:12]}"\n',
                f'repository = "not a repo"\ncommit = "{sha}"\n',
                good + 'branch = "main"\n'):
        try:
            cli.read_plans_lock(bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted a bad plans.lock: {bad!r}")


def _git(cwd, *args):
    import subprocess
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           "-c", "commit.gpgsign=false", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def _plans_checkout(root):
    """A plans repository with two commits; returns (dir, first sha, second sha)."""
    plans = root / "plans-src"
    plans.mkdir()
    _git(plans, "init", "-q", "-b", "main")
    (plans / "plan.md").write_text("first\n")
    _git(plans, "add", "."), _git(plans, "commit", "-q", "-m", "one")
    first = _git(plans, "rev-parse", "HEAD")
    (plans / "plan.md").write_text("second\n")
    _git(plans, "commit", "-q", "-am", "two")
    return plans, first, _git(plans, "rev-parse", "HEAD")


def test_plans_are_staged_at_the_commit_the_pr_head_pins():
    # The checkout's HEAD is the second commit; the PR head pins the first. The reviewers must
    # read the first.
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
        root = pathlib.Path(tmp)
        plans, first, second = _plans_checkout(root)
        lock = root / "plans.lock"
        lock.write_text(f'repository = "eic/ProcyonAnalyses"\ncommit = "{first}"\n')
        work = root / "work"
        work.mkdir()
        assert cli.stage_plans(work, "eic/ProcyonAnalyses", str(plans), lock) == first
        assert (work / "plans" / "plan.md").read_text() == "first\n"
        assert not (work / "plans" / ".git").exists()


def test_plans_staging_refuses_what_it_cannot_tie_to_the_pin():
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
        root = pathlib.Path(tmp)
        plans, first, _ = _plans_checkout(root)
        lock = root / "plans.lock"

        def refused(text, plans_repo="eic/ProcyonAnalyses", plans_dir=str(plans)):
            lock.write_text(text)
            work = pathlib.Path(tempfile.mkdtemp(dir=root))
            try:
                cli.stage_plans(work, plans_repo, plans_dir, lock)
            except SystemExit as e:
                return e.code == 1 and not (work / "plans").exists()
            return False

        # The lock names another repository: the author chose it, the operator did not.
        assert refused(f'repository = "someone/Else"\ncommit = "{first}"\n')
        # The checkout does not hold the pinned commit.
        assert refused(f'repository = "eic/ProcyonAnalyses"\ncommit = "{"f" * 40}"\n')
        # No usable lock: a git checkout cannot be staged at an unknown commit.
        assert refused("commit = 1\n")


def test_a_plain_plans_tree_is_staged_without_claiming_a_commit():
    # A tree mounted into a network-restricted run has no history to check against the pin, so
    # the CLI stages it and tells the engine no commit (the prompt then names none).
    err = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(err):
        root = pathlib.Path(tmp)
        tree = root / "tree"
        tree.mkdir()
        (tree / "plan.md").write_text("plain\n")
        lock = root / "plans.lock"
        lock.write_text(f'repository = "eic/ProcyonAnalyses"\ncommit = "{"a" * 40}"\n')
        work = root / "work"
        work.mkdir()
        assert cli.stage_plans(work, "eic/ProcyonAnalyses", str(tree), lock) == ""
        assert (work / "plans" / "plan.md").read_text() == "plain\n"
    assert "cannot check" in err.getvalue()


def _engine_command(extra_argv):
    """The review.py command line cli.main() builds for `procyon-review 1 <extra_argv>`."""
    class EngineCalled(Exception):
        def __init__(self, cmd):
            self.cmd = cmd

    def fake_run(cmd, **kwargs):
        if len(cmd) > 1 and pathlib.Path(cmd[1]).name == "review.py":
            raise EngineCalled(cmd)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
        argv = ["procyon-review", "1", "--reviewer", "claude", "--workdir", tmp,
                "--store", tmp + "/store", "--submitted-by", "test-reviewer", "--no-coordinate",
                *extra_argv]
        stack.enter_context(patch.object(sys, "argv", argv))
        stack.enter_context(patch.dict(os.environ, {"PROCYON_CLAUDE_MODEL": ""}))
        stack.enter_context(patch.object(cli, "run", fake_run))
        stack.enter_context(patch.object(cli, "need"))
        stack.enter_context(patch.object(cli.shutil, "which",
                                         side_effect=lambda n: "/bin/claude" if n == "claude" else None))
        stack.enter_context(patch.object(cli.subprocess, "run", return_value=types.SimpleNamespace(
            returncode=0, stdout=b"", stderr=b"")))
        stack.enter_context(patch.object(cli, "resolve_repo_dir",
                                         return_value=pathlib.Path(cli.__file__).resolve().parent.parent))
        stack.enter_context(patch.object(cli, "pr_ref_oids", return_value=("a" * 40, "b" * 40)))
        stack.enter_context(patch.object(cli, "gh_json", return_value={}))
        stack.enter_context(patch.object(cli, "fetch_ci_checks", return_value=tmp + "/ci.json"))
        stack.enter_context(patch.object(cli, "stage_plans", return_value="d" * 40))
        stack.enter_context(patch.object(cli, "fetch_thread_replies", return_value={}))
        stack.enter_context(patch.object(cli, "rubrics_repo_sha", return_value=("c" * 40, False)))
        stack.enter_context(patch.object(cli, "merge_base_sha", return_value="b" * 40))
        stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
        try:
            cli.main()
        except EngineCalled as call:
            return call.cmd
    raise AssertionError("CLI did not invoke the review engine")


def _option(cmd, flag):
    return cmd[cmd.index(flag) + 1] if flag in cmd else None


def test_engine_is_told_the_plans_commit_and_the_ci_checks():
    cmd = _engine_command([])
    assert _option(cmd, "--repo") == "eic/Procyon"
    assert _option(cmd, "--plans-path") == "plans"
    assert _option(cmd, "--plans-repo") == "eic/ProcyonAnalyses"
    assert _option(cmd, "--plans-sha") == "d" * 40
    assert _option(cmd, "--ci-checks-file").endswith("/ci.json")
    # The engine reads the rubric list from rubrics/README.md unless the user named rubrics.
    assert "--rubrics" not in cmd
    assert _option(_engine_command(["--rubrics", "scope,bias"]), "--rubrics") == "scope,bias"
    assert _option(_engine_command(["--plans-repo", "me/Plans"]), "--plans-repo") == "me/Plans"


def test_archiving_is_off_unless_asked_for():
    # No data repository exists for Procyon, so a default run writes no archive record.
    assert "--archive-dir" not in _engine_command([])
    assert "--archive-dir" not in _engine_command(["--no-archive"])
    assert _option(_engine_command(["--archive"]), "--archive-dir").endswith("/store/outbox")
    # --no-archive stays the last word, as it was when archiving was the default.
    assert "--archive-dir" not in _engine_command(["--archive", "--no-archive"])


def test_removed_lean_flags_are_gone():
    for flag in ("--no-upstream", "--roadmap-repo", "--roadmap-dir"):
        with patch.object(sys, "argv", ["procyon-review", "1", flag]), \
                contextlib.redirect_stderr(io.StringIO()):
            try:
                cli.main()
            except SystemExit as e:
                assert e.code == 2, flag      # argparse: unrecognized argument
            else:
                raise AssertionError(f"{flag} is still accepted")


def test_sync_only_needs_a_data_repository_only_when_there_is_something_to_sync():
    # A worker that runs `--no-sync` and later `--sync-only --store S` keeps working with
    # archiving off: an empty outbox is a clean no-op, not an error.
    out, err = io.StringIO(), io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, patch.object(cli, "need"), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        with patch.object(sys, "argv", ["procyon-review", "1", "--sync-only", "--store", tmp]), \
                patch.dict(os.environ, {"PROCYON_DATA_REPO": ""}):
            cli.main()
        assert "outbox empty" in out.getvalue()
        record = pathlib.Path(tmp) / "outbox" / "records" / "runs" / "1" / "r.json"
        record.parent.mkdir(parents=True)
        record.write_text("{}")
        with patch.object(sys, "argv", ["procyon-review", "1", "--sync-only", "--store", tmp]), \
                patch.dict(os.environ, {"PROCYON_DATA_REPO": ""}):
            try:
                cli.main()
            except SystemExit as e:
                assert e.code == 1
            else:
                raise AssertionError("synced with no data repository named")
        assert "--data-repo" in err.getvalue() and record.is_file()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for test in tests:
        test()
        print(f"ok  {test.__name__}")
    print(f"\nall {len(tests)} CLI checks passed")
