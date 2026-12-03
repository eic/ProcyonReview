#!/usr/bin/env python3
"""The auto-merge rule: which paths a pull request may change, and which checks must have passed,
for it to merge on AI review alone.

The policy is the code repository's `procyon.toml` `[paths]` table — several AI-owned prefixes and
the guarded plans pin — plus the names of its CI jobs. These tests pin the defaults against that
table, the ways to override them, and the rule itself (merge.decide_merge), including through the
command line of merge_from_scoreboard.py.
Dependency-free — run with `python tests/test_merge_policy.py` or under pytest.
"""
import argparse
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "runner"))
import merge  # noqa: E402
import pr_diff  # noqa: E402

HEAD = "0123456789abcdef0123456789abcdef01234567"
MB = "f" * 40
# `[paths]` of eic/Procyon's procyon.toml when this engine was adapted. The built-in defaults
# must equal it, and --paths-config must read it.
PROCYON_TOML = '''schema_version = 1

[project]
name = "Procyon"

[paths]
# Paths a pull request may change and still merge on AI review alone.
ai_owned = ["analyses/", "procyon/"]
# Human-owned files that a machine-validated, forward-only change may also touch.
guarded = ["plans.lock"]
'''
BUILD = [{"name": "build", "state": "success"}]
GREEN = {"correctness": "green", "scope": "green"}
RUBRICS = ["correctness", "scope"]


def decide(paths, checks=BUILD, policy=None, states=GREEN, head=HEAD):
    all_green = all(states[r] == "green" for r in RUBRICS)
    return merge.decide_merge(states, RUBRICS, all_green, set(paths), head,
                              policy or merge.MergePolicy(), checks)


def parse(argv):
    ap = argparse.ArgumentParser()
    merge.add_policy_arguments(ap)
    return merge.policy_from_args(ap.parse_args(argv))


def raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False


# ---- the policy ----

def test_defaults_are_the_code_repositorys_paths_table():
    with tempfile.TemporaryDirectory() as d:
        cfg = pathlib.Path(d) / "procyon.toml"
        cfg.write_text(PROCYON_TOML)
        assert merge.load_paths_config(cfg) == (merge.DEFAULT_PREFIXES, merge.DEFAULT_ALLOW)
    policy = merge.MergePolicy()
    assert policy.prefixes == ("analyses/", "procyon/")
    assert policy.allow_files == ("plans.lock",)
    assert policy.required_checks == ("build",)
    assert policy.reproduce_check == "reproduce" and policy.analyses_prefix == "analyses/"
    assert parse([]) == policy


def test_every_prefix_is_owned_and_nothing_else_is():
    policy = merge.MergePolicy()
    for owned in ("analyses/DIS/InclusiveKinematics/Snakefile", "analyses/README.md",
                  "procyon/kinematics.py", "procyon/sub/dir/x.py", "plans.lock"):
        assert policy.owns(owned), owned
    for other in ("procyon.toml", "pyproject.toml", "plans.lock.bak", "x/plans.lock",
                  "scripts/check_layout.py", ".github/workflows/ci.yml", "README.md",
                  "procyon", "analyses", "procyonx/x.py", "analyses-of-mine/x.py",
                  "docs/procyon/x.py", "plans/ProcyonAnalyses/DIS/plan.md"):
        assert not policy.owns(other), other
    assert policy.outside(["procyon/x.py", "scripts/b.py", "README.md", "plans.lock"]) \
        == ["README.md", "scripts/b.py"]
    assert policy.describe() == "analyses/, procyon/"


def test_a_prefix_must_be_a_directory():
    # `analyses` without the slash would also own `analyses-of-mine/`.
    assert raises(lambda: merge.MergePolicy(prefixes=("analyses", "procyon/")))
    assert raises(lambda: merge.MergePolicy(prefixes=()))
    assert raises(lambda: merge.MergePolicy(prefixes=("",)))
    assert raises(lambda: merge.MergePolicy(analyses_prefix="analyses"))
    assert raises(lambda: parse(["--merge-path-prefix", "procyon"]))


def test_paths_config_is_read_and_explicit_options_win():
    with tempfile.TemporaryDirectory() as d:
        cfg = pathlib.Path(d) / "procyon.toml"
        cfg.write_text('[paths]\nai_owned = ["analyses/", "procyon/", "notebooks/"]\n'
                       'guarded = ["plans.lock", "environment.lock"]\n')
        policy = parse(["--paths-config", str(cfg)])
        assert policy.prefixes == ("analyses/", "procyon/", "notebooks/")
        assert policy.allow_files == ("plans.lock", "environment.lock")
        policy = parse(["--paths-config", str(cfg), "--merge-path-prefix", "procyon/",
                        "--merge-allow-file", "a.lock", "--merge-allow-file", "b.lock"])
        assert policy.prefixes == ("procyon/",) and policy.allow_files == ("a.lock", "b.lock")
        # A config that is not what the code repository documents is an error, never a default.
        for bad in ("", "[paths]\nai_owned = \"procyon/\"\n", "[paths]\nai_owned = [1]\n",
                    "[paths]\nai_owned = ['']\n", "[paths]\nguarded = 'plans.lock'\n",
                    "not = [toml", "[paths]\nai_owned = ['procyon']\n"):
            cfg.write_text(bad)
            assert raises(lambda: parse(["--paths-config", str(cfg)])), bad
        assert raises(lambda: parse(["--paths-config", str(cfg) + ".missing"]), OSError)


def test_check_names_are_configurable():
    policy = parse(["--require-check", "ci / build", "--require-check", "analyses",
                    "--reproduce-check", "tables", "--analyses-prefix", "studies/"])
    assert policy.required_checks == ("ci / build", "analyses")
    assert policy.reproduce_check == "tables" and policy.analyses_prefix == "studies/"
    assert parse(["--reproduce-check", ""]).reproduce_check == ""


# ---- the rule ----

def test_merges_only_ai_owned_paths_with_build_green():
    ok, reason = decide(["procyon/x.py", "analyses/README.md", "plans.lock"],
                        checks=BUILD + [{"name": "reproduce (DIS/X)", "state": "success"}])
    assert ok and reason == "all rubrics green on 0123456; only analyses/, procyon/ + allowed files"
    assert decide(["procyon/x.py"])[0]
    assert decide(["plans.lock"])[0]


def test_refusals_in_order():
    paths = ["procyon/x.py"]
    assert decide(paths, head="") == (False, "no head_sha; refusing to merge")
    assert decide(paths, checks=None) \
        == (False, "the checks of HEAD are not known; refusing to merge")
    assert decide(paths, checks=[]) \
        == (False, "build is not green on HEAD (=missing); refusing to merge")
    red = {"correctness": "green", "scope": "blocking_request"}
    ok, reason = decide(paths, states=red)
    assert not ok and reason == "not all rubrics green on HEAD: ['scope']"
    # A red build is reported before a red rubric: it is what the author has to fix first.
    assert "build is not green" in decide(paths, checks=[], states=red)[1]
    assert decide([]) == (False, "the changed paths are not known; refusing to merge")
    ok, reason = decide(["procyon/x.py", "scripts/b.py"])
    assert not ok and reason == ("PR touches paths outside analyses/, procyon/ "
                                 "(allowed extras: ['plans.lock']); needs human merge")
    ok, reason = decide(["analyses/DIS/X/Snakefile"])
    assert not ok and reason == ("PR touches analyses/ but no reproduce check reported on HEAD; "
                                 "needs human merge")


def test_analyses_need_their_reproduce_check():
    touched = ["analyses/DIS/X/Snakefile", "analyses/DIS/X/reference/ci/yields.csv"]
    ran = BUILD + [{"name": "reproduce (DIS/X)", "state": "success"}]
    assert decide(touched, checks=ran)[0]
    assert not decide(touched, checks=BUILD + [{"name": "reproduce (DIS/X)", "state": "failure"}])[0]
    assert not decide(touched, checks=BUILD + [{"name": "reproduce (DIS/Y)", "state": "success"}])[0]
    # A library-only change does not need one, but a failed one still refuses it.
    assert decide(["procyon/x.py"], checks=BUILD)[0]
    assert not decide(["procyon/x.py"],
                      checks=BUILD + [{"name": "reproduce (DIS/X)", "state": "failure"}])[0]


def test_a_custom_policy_changes_what_merges():
    wide = merge.MergePolicy(prefixes=("analyses/", "procyon/", "notebooks/"),
                             allow_files=("plans.lock", "environment.lock"),
                             required_checks=("build", "lint"), reproduce_check="")
    checks = BUILD + [{"name": "lint", "state": "success"}]
    assert decide(["notebooks/a.py", "environment.lock"], checks=checks, policy=wide)[0]
    assert not decide(["notebooks/a.py"], policy=wide)[0]                     # lint missing
    assert not decide(["notebooks/a.py", "environment.lock"], checks=checks)[0]   # default policy
    # With no reproduce job configured, analyses merge on the required checks alone.
    assert decide(["analyses/DIS/X/Snakefile"], checks=checks, policy=wide)[0]


# ---- through the command line the merge job would run ----

def _scoreboard(states, head=HEAD, merge_base=MB):
    meta = json.dumps({"kind": "scoreboard", "head_sha": head, "merge_base_sha": merge_base,
                       "mode": "commit", "states": states})
    return {"body": f"<!--procyon-scoreboard-->\n## AI review\n\n<!--procyon-meta:v1 {meta}-->",
            "updated_at": "2026-11-01T00:00:00Z", "user": {"login": "procyon-review-bot[bot]"}}


def _merge_cli(d, *, paths, rollup, states, extra=(), rubrics_dir=None):
    d = pathlib.Path(d)
    (d / "comments.json").write_text(json.dumps([_scoreboard(states)]))
    pr_diff.write_paths(d / "paths.z", paths)
    (d / "checks.json").write_text(json.dumps({"headRefOid": HEAD, "statusCheckRollup": rollup}))
    out = d / "merge.json"
    r = subprocess.run(
        [sys.executable, str(ROOT / "runner" / "merge_from_scoreboard.py"), "--pr", "7",
         "--head-sha", HEAD, "--merge-base-sha", MB, "--comments-file", str(d / "comments.json"),
         "--paths-file", str(d / "paths.z"), "--ci-checks-file", str(d / "checks.json"),
         "--merge-decision-file", str(out), *(["--rubrics-dir", str(rubrics_dir)] if rubrics_dir else []),
         *extra], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    decision = json.loads(out.read_text())
    assert json.loads(r.stdout) == decision
    return decision


def test_merge_job_requires_every_rubric_of_the_readme_table():
    from rubrics import rubric_order
    names = rubric_order(ROOT / "rubrics")
    green = {r: "green" for r in names}
    build = [{"__typename": "CheckRun", "name": "build", "conclusion": "SUCCESS"}]
    with tempfile.TemporaryDirectory() as d:
        ok = _merge_cli(d, paths=["procyon/x.py"], rollup=build, states=green)
        assert ok["merge"] and ok["review_safe"] and ok["head_sha"] == HEAD, ok
        # One rubric of the table missing from the scoreboard, or not green: no merge.
        for states in ({r: "green" for r in names[:-1]}, {**green, names[3]: "stale"}):
            no = _merge_cli(d, paths=["procyon/x.py"], rollup=build, states=states)
            assert not no["merge"] and not no["review_safe"], no
        # An explicit list replaces the table.
        ok = _merge_cli(d, paths=["procyon/x.py"], rollup=build,
                        states={"correctness": "green"}, extra=["--rubrics", "correctness"])
        assert ok["merge"], ok


def test_merge_job_applies_the_path_and_check_policy():
    from rubrics import rubric_order
    green = {r: "green" for r in rubric_order(ROOT / "rubrics")}
    build = {"__typename": "CheckRun", "name": "build", "conclusion": "SUCCESS"}
    repro = {"__typename": "CheckRun", "name": "reproduce (DIS/X)", "conclusion": "SUCCESS"}
    analysis = ["analyses/DIS/X/Snakefile", "procyon/x.py", "plans.lock"]
    with tempfile.TemporaryDirectory() as d:
        assert _merge_cli(d, paths=analysis, rollup=[build, repro], states=green)["merge"]
        no = _merge_cli(d, paths=analysis, rollup=[build], states=green)
        assert no["review_safe"] and not no["merge"] and "reproduce" in no["reason"], no
        no = _merge_cli(d, paths=analysis, rollup=[repro], states=green)
        assert not no["merge"] and "build is not green" in no["reason"], no
        no = _merge_cli(d, paths=["procyon/x.py", "procyon.toml"], rollup=[build], states=green)
        assert not no["merge"] and "needs human merge" in no["reason"], no
        # The same pull request under a policy read from a trusted procyon.toml.
        cfg = pathlib.Path(d) / "procyon.toml"
        cfg.write_text('[paths]\nai_owned = ["procyon/"]\nguarded = []\n')
        no = _merge_cli(d, paths=["procyon/x.py", "plans.lock"], rollup=[build], states=green,
                        extra=["--paths-config", str(cfg)])
        assert not no["merge"] and "outside procyon/" in no["reason"], no
        ok = _merge_cli(d, paths=["procyon/x.py"], rollup=[build], states=green,
                        extra=["--paths-config", str(cfg)])
        assert ok["merge"], ok


def test_merge_job_refuses_checks_of_another_head():
    from rubrics import rubric_order
    green = {r: "green" for r in rubric_order(ROOT / "rubrics")}
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        (d / "comments.json").write_text(json.dumps([_scoreboard(green)]))
        pr_diff.write_paths(d / "paths.z", ["procyon/x.py"])
        (d / "checks.json").write_text(json.dumps({"headRefOid": "e" * 40, "statusCheckRollup": [
            {"__typename": "CheckRun", "name": "build", "conclusion": "SUCCESS"}]}))
        for checks_arg in (["--ci-checks-file", str(d / "checks.json")], []):
            r = subprocess.run(
                [sys.executable, str(ROOT / "runner" / "merge_from_scoreboard.py"), "--pr", "7",
                 "--head-sha", HEAD, "--merge-base-sha", MB,
                 "--comments-file", str(d / "comments.json"), "--paths-file", str(d / "paths.z"),
                 *checks_arg], capture_output=True, text=True)
            decision = json.loads(r.stdout)
            assert r.returncode == 0 and not decision["merge"], decision
            assert "the checks of HEAD are not known" in decision["reason"], decision


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"\nall {len(tests)} merge-policy tests passed")


if __name__ == "__main__":
    main()
