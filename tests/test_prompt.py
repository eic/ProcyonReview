#!/usr/bin/env python3
"""The assembled reviewer prompt, and the fingerprint of the rubric text that goes into it.

A prompt is `_common.md`, the pull request's context, then one angle file — nothing else. The
upstream engine could also splice a per-rubric reference document in; this one cannot, and no
Procyon rubric has one.
Dependency-free — run with `python tests/test_prompt.py` or under pytest.
"""
import pathlib
import shutil
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "runner"))
import render  # noqa: E402
import reviewers  # noqa: E402
import rubrics  # noqa: E402

RUBRICS = pathlib.Path(__file__).resolve().parent.parent / "rubrics"


def test_every_rubric_shares_the_context_prefix():
    # The provider's prompt cache matches on a prefix: every rubric's prompt must start with the
    # same shared protocol + PR context, byte for byte, so rubrics after the first read it from the
    # cache. The rubric-specific text (angle, follow-up) and the marker come after.
    ctx = "This is PR #1.\n## Diff\n```diff\n+x\n```"
    names = rubrics.rubric_order(RUBRICS)
    prompts = {r: reviewers.build_prompt(RUBRICS, r, ctx, f"MARKER-{r}",
                                         followup=f"\n## Your prior review of {r}\n")
               for r in names}
    assert len(prompts) == 13
    shared = (RUBRICS / "_common.md").read_text() + "\n\n---\n\n# This pull request\n\n" + ctx
    for rubric, p in prompts.items():
        assert p.startswith(shared), rubric
        rest = p[len(shared):]
        angle = (RUBRICS / f"{rubric}.md").read_text()
        assert rest.index(angle) < rest.index(f"## Your prior review of {rubric}") < rest.index(f"MARKER-{rubric}")


def test_a_prompt_is_the_protocol_the_context_and_one_angle():
    p = reviewers.build_prompt(RUBRICS, "correctness", "CTX", "MARKER")
    common = (RUBRICS / "_common.md").read_text()
    angle = (RUBRICS / "correctness.md").read_text()
    head = f"{common}\n\n---\n\n# This pull request\n\nCTX\n\n---\n\n{angle}\n\n"
    assert p.startswith(head)
    tail = p[len(head):]
    assert tail.startswith("Produce your review now.") and "MARKER" in tail
    # No other rubric's text, and no spliced reference document.
    assert (RUBRICS / "scope.md").read_text() not in p
    assert "[BEGIN REFERENCE:" not in p


def test_followup_defaults_to_nothing():
    plain = reviewers.build_prompt(RUBRICS, "correctness", "CTX", "MARKER")
    assert plain == reviewers.build_prompt(RUBRICS, "correctness", "CTX", "MARKER", followup="")


def test_fingerprint_covers_every_rubric_file_and_nothing_else():
    with tempfile.TemporaryDirectory() as td:
        shutil.copytree(RUBRICS, td, dirs_exist_ok=True)
        d = pathlib.Path(td)
        before = render.rubrics_fingerprint(d)
        assert before == render.rubrics_fingerprint(RUBRICS)      # content, not location
        # The shared protocol, an angle, and the README whose table orders the round.
        for name in ("_common.md", "scope.md", "README.md"):
            f = d / name
            original = f.read_text()
            f.write_text(original + "\nedited\n")
            assert render.rubrics_fingerprint(d) != before, name
            f.write_text(original)
        assert render.rubrics_fingerprint(d) == before
        # A file that is not rubric text does not move it.
        (d / "notes.txt").write_text("scratch\n")
        assert render.rubrics_fingerprint(d) == before
        (d / "extra.md").write_text("# a new angle\n")
        assert render.rubrics_fingerprint(d) != before


def test_the_reference_machinery_is_gone():
    for name in ("RUBRIC_REFERENCES", "resolve_reference", "_reference_block", "ci_status_block"):
        assert not hasattr(reviewers, name), name


def run():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"\n{len(tests)} passed")


if __name__ == "__main__":
    run()
