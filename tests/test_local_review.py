#!/usr/bin/env python3
"""`procyon-review --local DIR` reviews an unpushed commit as a pre-push check.

A fixing agent can run the rubrics it was asked to clear against its own commit before pushing,
instead of pushing, waiting for a full review round, and finding out then. These tests drive
cli.main() against a throwaway git repository, with GitHub and the engine stubbed, and pin:

  1. the diff and the staged code are the LOCAL head against its merge base with the PR's base,
     not anything fetched from GitHub;
  2. nothing shared is touched: scratch store, no archive, no sync, no review-in-progress marker,
     no post, and manual mode so every requested rubric runs;
  3. an unpushed commit claims no CI result;
  3b. the plans are staged at the commit the local head pins in plans.lock, from the checkout's own
     plans/ when it holds that commit and by a fetch of that one commit otherwise;
  4. the final line is `LOCAL-REVIEW: PASS (...)` only when every requested rubric is green, and
     names the others otherwise;
  5. --local refuses --post.

Run: python3 tests/test_local_review.py   (exit 0 = pass, 1 = fail)
"""
import contextlib
import io
import json
import pathlib
import subprocess
import sys
import tempfile

RUNNER = pathlib.Path(__file__).resolve().parent.parent / "runner"
sys.path.insert(0, str(RUNNER))
import cli  # noqa: E402

fails = 0


def check(name, ok, detail=""):
    global fails
    print(f"  [{'OK ' if ok else 'FAIL'}] {name}" + ("" if ok else f"  {detail}"))
    fails += not ok


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def make_repo(root):
    """A code checkout with a base commit and one unpushed commit on top, and inside it a `plans/`
    checkout (ignored, as the code repository's own .gitignore has it) with two commits, the
    first of which the code pins. Returns (repo, base, head, pinned plans commit)."""
    repo = root / "checkout"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    plans = repo / "plans"
    plans.mkdir()
    git(plans, "init", "-q", "-b", "main")
    git(plans, "config", "user.email", "t@example.com")
    git(plans, "config", "user.name", "t")
    (plans / "plan.md").write_text("the pinned plan\n")
    git(plans, "add", "-A")
    git(plans, "commit", "-q", "-m", "plan")
    pinned = git(plans, "rev-parse", "HEAD")
    (plans / "plan.md").write_text("a later plan the code does not implement yet\n")
    git(plans, "commit", "-q", "-am", "later")
    (repo / "procyon").mkdir()
    (repo / "procyon" / "a.py").write_text("a = 1\n")
    (repo / "plans.lock").write_text(f'repository = "eic/ProcyonAnalyses"\ncommit = "{pinned}"\n')
    (repo / ".gitignore").write_text("/plans/\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "procyon" / "a.py").write_text("a = 1\nb = 2\n")
    git(repo, "commit", "-q", "-am", "the unpushed fix")
    return repo, base, git(repo, "rev-parse", "HEAD"), pinned


def drive(argv, states):
    """Run cli.main() with GitHub and the engine stubbed; return (engine_cmd, stdout, work)."""
    seen = {"engine": None, "coordinated": False, "fetches": []}
    real_run = cli.run

    def fake_run(cmd, **kw):
        if any(str(c).endswith("review.py") for c in cmd):
            seen["engine"] = cmd
            store = pathlib.Path(cmd[cmd.index("--store") + 1])
            work = pathlib.Path(cmd[cmd.index("--tool-cwd") + 1])
            seen["work"] = work
            seen["diff"] = (work / "diff.txt").read_text()
            seen["code"] = (work / "code" / "procyon" / "a.py").read_text()
            staged = work / "plans" / "plan.md"
            seen["plan"] = staged.read_text() if staged.is_file() else None
            seen["plans_git"] = (work / "plans" / ".git").exists()
            (store / "ledger.json").write_text(json.dumps(
                {"days": {}, "prs": {"7": {"rounds": [{"states": states}]}}}))
            (work / "scoreboard.md").write_text("scoreboard\n")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if "fetch" in cmd:
            seen["fetches"].append(" ".join(map(str, cmd)))
            return subprocess.CompletedProcess(cmd, 0, "", "")   # never the network in a test
        if "checkout" in cmd and "FETCH_HEAD" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "", "")   # what the stubbed fetch "fetched"
        if cmd[:2] == ["gh", "api"] and "user" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "tester\n", "")
        return real_run(cmd, **kw)

    def no_coordinate(*a, **k):
        seen["coordinated"] = True
        return ["claude"]

    real_which = cli.shutil.which

    def fake_which(name, *a, **k):
        # The CLI only offers a reviewer whose binary is on PATH; a CI runner has no `claude`, and
        # the engine is stubbed anyway, so report one rather than depend on the machine.
        return f"/usr/bin/{name}" if name == "claude" else real_which(name, *a, **k)

    patches = {"run": fake_run, "pr_ref_oids": lambda repo, pr: ("remote-head-not-used", BASE),
               "gh_json": lambda repo, pr, fields: {"title": "t", "body": "b"},
               "fetch_thread_replies": lambda repo, pr: {}, "coordinate": no_coordinate,
               "need": lambda *a: None}
    saved = {k: getattr(cli, k) for k in patches}
    for k, v in patches.items():
        setattr(cli, k, v)
    cli.shutil.which = fake_which
    old_argv, out, code = sys.argv, io.StringIO(), None
    sys.argv = ["procyon-review", *argv]
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            cli.main()
    except SystemExit as e:
        code = e.code
    finally:
        sys.argv = old_argv
        for k, v in saved.items():
            setattr(cli, k, v)
        cli.shutil.which = real_which
    return seen, out.getvalue(), code


def main():
    global BASE
    root = pathlib.Path(tempfile.mkdtemp(prefix="procyon-local-review-"))
    repo, BASE, head, pinned = make_repo(root)
    common = ["7", "--repo", "owner/repo", "--local", str(repo),
              "--repo-dir", str(RUNNER.parent), "--reviewer", "claude",
              "--rubrics", "correctness,reuse"]

    print("1-3) local head, nothing shared touched")
    seen, out, code = drive(common, {"correctness": "green", "reuse": "green", "scope": "blocking_request"})
    cmd = seen["engine"] or []
    check("the engine ran", bool(cmd), code)
    check("reviews the local head", cmd[cmd.index("--head-sha") + 1] == head if cmd else False)
    check("diff is the local change", "+b = 2" in seen.get("diff", ""), seen.get("diff", "")[:200])
    check("code staged at the local head", "b = 2" in seen.get("code", ""))
    check("manual mode", cmd[cmd.index("--mode") + 1] == "manual" if cmd else False)
    check("never posts", "--no-post" in cmd and "--post" not in cmd)
    check("no archive", "--archive-dir" not in cmd)
    check("scratch store inside the workspace",
          pathlib.Path(cmd[cmd.index("--store") + 1]).parent == seen.get("work") if cmd else False)
    check("no review-in-progress marker", not seen["coordinated"])
    check("no CI result claimed", "--ci-checks-file" not in cmd, cmd)
    check("only the requested rubrics", cmd[cmd.index("--rubrics") + 1] == "correctness,reuse" if cmd else False)

    print("3b) the plans at the commit the local head pins")
    check("the engine is told the pinned commit",
          cmd[cmd.index("--plans-sha") + 1] == pinned if "--plans-sha" in cmd else False, cmd)
    check("the pinned plan is staged, not the checkout's newer one",
          seen.get("plan") == "the pinned plan\n", seen.get("plan"))
    check("no .git in the staged plans", seen.get("plans_git") is False)
    check("no fetch for a pin the plans checkout holds",
          not any("ProcyonAnalyses" in f for f in seen["fetches"]), seen["fetches"])

    print("4) the verdict line")
    check("PASS when the requested rubrics are green", out.strip().endswith("LOCAL-REVIEW: PASS (correctness, reuse)"),
          out.strip().splitlines()[-1:])
    _, out, _ = drive(common, {"correctness": "green", "reuse": "blocking_request"})
    check("FAIL names the rest", out.strip().endswith("LOCAL-REVIEW: FAIL (reuse: blocking_request)"),
          out.strip().splitlines()[-1:])

    check("no fetch for a base the checkout has", not any("github.com" in f for f in seen["fetches"]), seen["fetches"])
    _, out, _ = drive(common, {})
    check("no recorded verdict is a FAIL, never a PASS",
          out.strip().endswith("LOCAL-REVIEW: FAIL (no rubric verdicts were recorded; see the log above)"),
          out.strip().splitlines()[-1:])

    print("4b) a plans checkout without the pinned commit")
    (repo / "plans.lock").write_text(f'repository = "eic/ProcyonAnalyses"\ncommit = "{"e" * 40}"\n')
    git(repo, "commit", "-q", "-am", "pin a plans commit this checkout does not have")
    seen, out, _ = drive(common, {"correctness": "green", "reuse": "green"})
    cmd = seen["engine"] or []
    check("the pinned commit is fetched from the plans repository",
          any("fetch" in f and "e" * 40 in f for f in seen["fetches"]), seen["fetches"])
    check("and that is the commit the engine is told",
          cmd[cmd.index("--plans-sha") + 1] == "e" * 40 if "--plans-sha" in cmd else False, cmd)
    (repo / "plans.lock").write_text('repository = "someone/Else"\ncommit = "' + "e" * 40 + '"\n')
    git(repo, "commit", "-q", "-am", "pin another repository")
    seen, _, code = drive(common, {})
    check("a lock naming another repository stops the run", code == 1 and seen["engine"] is None, code)
    git(repo, "reset", "-q", "--hard", "HEAD~2")

    print("5) never posts")
    _, _, code = drive([*common, "--post"], {})
    check("--local --post is refused", code == 1, code)

    print(f"\n{'PASS' if not fails else 'FAIL'}: {fails} failure(s)")
    return 1 if fails else 0


BASE = ""

if __name__ == "__main__":
    sys.exit(main())
