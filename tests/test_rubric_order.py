#!/usr/bin/env python3
"""The engine carries no list of rubric names: the list, and the order a round runs them in, is
the angle table of `rubrics/README.md`.

Dependency-free — run with `python tests/test_rubric_order.py` or under pytest.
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
import review  # noqa: E402
import rubrics  # noqa: E402

RUBRICS = ROOT / "rubrics"
# The order of rubrics/README.md's table when the engine was adapted: the block-capable
# integrity angles first. tests/test_rubrics.py requires docs/engine-integration.md to carry the
# same list, so an edit to the table shows up in both places.
EXPECTED = ["correctness", "reproducibility", "scope", "bias", "statistics", "reuse",
            "attribution", "systematics", "validation", "workflow-design", "nomenclature",
            "documentation", "presentation"]


def raises(fn):
    try:
        fn()
    except ValueError as e:
        return str(e) or True
    return False


def _dir(table, files):
    d = pathlib.Path(tempfile.mkdtemp(prefix="procyon-rubric-order-"))
    (d / "README.md").write_text(table)
    (d / "_common.md").write_text("common rubric preamble\n")
    for name in files:
        (d / f"{name}.md").write_text(f"ANGLE:{name}\nreview angle for {name}\n")
    return d


TABLE = """# Rubrics

Prose before the table, with a [`link`](elsewhere.md) that is not a table row.

| Angle | Question | Can block? |
|---|---|---|
| [`scope`](scope.md) | Is it the plan? | yes |
| [`correctness`](correctness.md) | Is it right? | yes |
| [`workflow-design`](workflow-design.md) | Is it well built? | no |

## Boundaries

| Concern | Belongs to |
|---|---|
| a wrong formula | `correctness` |
"""


def test_this_repositorys_table():
    assert rubrics.rubric_order(RUBRICS) == EXPECTED
    assert rubrics.resolve_rubrics(RUBRICS) == EXPECTED
    assert rubrics.resolve_rubrics(RUBRICS, "") == EXPECTED


def test_order_is_the_tables_not_the_alphabets():
    d = _dir(TABLE, ["correctness", "scope", "workflow-design", "unlisted"])
    assert rubrics.rubric_order(d) == ["scope", "correctness", "workflow-design"]
    # A rubric file the table does not list is not run by default.
    assert "unlisted" not in rubrics.resolve_rubrics(d)


def test_a_broken_table_stops_the_run():
    files = ["correctness", "scope", "workflow-design"]
    assert "does not exist" in raises(lambda: rubrics.rubric_order(_dir(TABLE, files[:2])))
    twice = TABLE.replace("| [`workflow-design`](workflow-design.md)", "| [`scope`](scope.md)")
    assert "listed twice" in raises(lambda: rubrics.rubric_order(_dir(twice, files)))
    crossed = TABLE.replace("[`scope`](scope.md)", "[`scope`](correctness.md)")
    assert "links to correctness.md" in raises(lambda: rubrics.rubric_order(_dir(crossed, files)))
    assert "no angle table" in raises(lambda: rubrics.rubric_order(_dir("# Rubrics\n", files)))
    empty = pathlib.Path(tempfile.mkdtemp(prefix="procyon-rubric-order-"))
    assert "no README.md" in raises(lambda: rubrics.rubric_order(empty))


def test_a_requested_subset_keeps_the_requested_order():
    d = _dir(TABLE, ["correctness", "scope", "workflow-design", "unlisted"])
    assert rubrics.resolve_rubrics(d, "correctness, scope") == ["correctness", "scope"]
    assert rubrics.resolve_rubrics(d, "workflow-design,,scope,") == ["workflow-design", "scope"]
    # A rubric file outside the table may be asked for by name (an angle under trial).
    assert rubrics.resolve_rubrics(d, "unlisted") == ["unlisted"]
    for bad in ("naming", "scope,proofs", "_common", "README", "../scope", "Scope", "scope.md"):
        assert "no such rubric" in raises(lambda: rubrics.resolve_rubrics(d, bad)), bad
    # An explicit list does not need the table.
    (d / "README.md").unlink()
    assert rubrics.resolve_rubrics(d, "scope") == ["scope"]


# ---- through the engine ----

_ORDER = []


def _fake_runner(prompt, cwd, model, env):
    marker = re.search(r"PROCYON-VERDICT-\w+", prompt).group(0)
    rubric = re.search(r"ANGLE:(\S+)", prompt).group(1)
    _ORDER.append(rubric)
    vo = {"verdict": "approve", "summary": f"{rubric} approves", "findings": []}
    return {"returncode": 0, "text": f"analysis\n{marker}\n{json.dumps(vo)}", "cost_usd": 0.01,
            "usage": {"input_tokens": 1, "cached_input_tokens": 0, "output_tokens": 1}}


def _engine(d, extra=()):
    """Run review.py's main() on rubrics dir `d` with the model stubbed; return (order the rubrics
    were dispatched in, exit code, stderr, scoreboard text)."""
    work = pathlib.Path(tempfile.mkdtemp(prefix="procyon-rubric-order-run-"))
    (work / "diff.txt").write_text("diff --git a/procyon/x.py b/procyon/x.py\n+x\n")
    (work / "code").mkdir()
    (work / "store").mkdir()
    saved = {k: getattr(review, k) for k in
             ("run_claude", "reviewer_env", "cleanup_rev_home", "sweep_rev_homes")}
    review.run_claude = _fake_runner
    review.reviewer_env = lambda provider, keys, subscription=False: ({}, None)
    review.cleanup_rev_home = lambda home: None
    review.sweep_rev_homes = lambda *a, **k: None
    _ORDER.clear()
    old, code, err = sys.argv, 0, io.StringIO()
    sys.argv = ["review", "--pr", "1", "--repo", "Owner/Repo", "--rubrics-dir", str(d),
                "--tool-cwd", str(work / "code"), "--diff-file", str(work / "diff.txt"),
                "--store", str(work / "store"), "--head-sha", "a" * 40, "--mode", "manual",
                "--auth", "subscription", "--no-post", "--providers", "claude", "--jobs", "1",
                "--scoreboard-file", str(work / "scoreboard.md"), *extra]
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            review.main()
    except SystemExit as e:
        code = e.code
    finally:
        sys.argv = old
        for k, v in saved.items():
            setattr(review, k, v)
    sb = work / "scoreboard.md"
    return list(_ORDER), code, err.getvalue(), sb.read_text() if sb.is_file() else ""


def test_engine_runs_the_tables_rubrics_in_the_tables_order():
    d = _dir(TABLE, ["correctness", "scope", "workflow-design", "unlisted"])
    order, code, _, scoreboard = _engine(d)
    assert code in (0, None) and order == ["scope", "correctness", "workflow-design"], (code, order)
    rows = [m.group(1) for m in re.finditer(r"^\| ✅ \| \[?([a-z-]+)", scoreboard, flags=re.M)]
    assert rows == ["scope", "correctness", "workflow-design"], scoreboard
    meta = json.loads(re.search(r"<!--procyon-meta:v1 (.*?)-->", scoreboard).group(1))
    assert list(meta["states"]) == ["correctness", "scope", "workflow-design"]   # sorted keys
    assert set(meta["states"].values()) == {"green"}


def test_engine_honours_a_requested_subset():
    d = _dir(TABLE, ["correctness", "scope", "workflow-design"])
    order, code, _, _ = _engine(d, ["--rubrics", "workflow-design,scope"])
    assert code in (0, None) and order == ["workflow-design", "scope"], (code, order)


def test_engine_refuses_an_unknown_rubric_or_a_missing_table_before_spending():
    d = _dir(TABLE, ["correctness", "scope", "workflow-design"])
    order, code, _, scoreboard = _engine(d, ["--rubrics", "scope,naming"])
    assert order == [] and scoreboard == "" and "no such rubric" in str(code), code
    (d / "README.md").unlink()
    order, code, _, scoreboard = _engine(d)
    assert order == [] and scoreboard == "" and "no README.md" in str(code), code


def test_engine_has_no_built_in_rubric_list():
    assert not hasattr(review, "DEFAULT_RUBRICS")
    source = (ROOT / "runner" / "review.py").read_text() + (ROOT / "runner" / "cli.py").read_text()
    for name in ("placement", '"naming"', "proofs", "workflow-design", "nomenclature"):
        assert name not in source, name


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"\nall {len(tests)} rubric-order tests passed")


if __name__ == "__main__":
    main()
