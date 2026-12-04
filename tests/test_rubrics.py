"""Consistency checks on the rubric files. Run with: python3 -m pytest -q tests"""

from __future__ import annotations

import pathlib
import re

import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "runner"))
import render  # noqa: E402

RUBRICS = pathlib.Path(__file__).resolve().parents[1] / "rubrics"
DOCS = RUBRICS.parent / "docs"
ROW = re.compile(r"^\| \[`(?P<name>[a-z-]+)`\]\((?P<file>[a-z-]+\.md)\) \| .+ \| (?P<block>yes|no)\b")


def angle_table() -> list[tuple[str, str, bool]]:
    rows = []
    for line in (RUBRICS / "README.md").read_text(encoding="utf-8").splitlines():
        match = ROW.match(line)
        if match:
            rows.append((match["name"], match["file"], match["block"] == "yes"))
    return rows


def angle_files() -> set[str]:
    return {p.name for p in RUBRICS.glob("*.md")} - {"README.md", "_common.md"}


def test_table_lists_exactly_the_rubric_files():
    rows = angle_table()
    assert rows, "no rows parsed from the angle table"
    assert [name + ".md" for name, _, _ in rows] == [file for _, file, _ in rows]
    assert {file for _, file, _ in rows} == angle_files()
    assert len(rows) == len({name for name, _, _ in rows})


def test_blocking_angles_come_first():
    flags = [block for _, _, block in angle_table()]
    assert flags == sorted(flags, reverse=True)


def test_each_rubric_has_a_title_and_a_verdict_section():
    for name in angle_files():
        text = (RUBRICS / name).read_text(encoding="utf-8")
        assert text.startswith("# "), name
        assert "\n## Verdict\n" in text, name
        verdict = text.split("\n## Verdict\n")[1]
        assert "- `approve`" in verdict, name


def test_block_appears_exactly_where_the_table_allows_it():
    for name, file, can_block in angle_table():
        text = (RUBRICS / file).read_text(encoding="utf-8")
        verdict = text.split("\n## Verdict\n")[1]
        assert ("- `block`" in verdict) == can_block, name
        if not can_block:
            assert "`block`" not in text, name
            assert "Uses `request_changes`" in " ".join(text.split()), name


def test_common_protocol_keeps_the_engine_contract():
    common = (RUBRICS / "_common.md").read_text(encoding="utf-8")
    for needle in ('"verdict": "approve" | "request_changes" | "block"', '"findings"',
                   '"file"', '"line"', '"issue"', '"fix"', '"evidence"',
                   '"owner": ' + " | ".join(f'"{owner}"' for owner in render.OWNERS),
                   "one-time verdict marker", "## Untrusted input"):
        assert needle in common, needle


def test_integration_note_lists_the_rubrics_in_table_order():
    text = (DOCS / "engine-integration.md").read_text(encoding="utf-8")
    assert ",".join(name for name, _, _ in angle_table()) in text


def test_relative_links_resolve():
    link = re.compile(r"\]\((?!https?://|#)([^)#]+)(?:#[^)]*)?\)")
    for path in [*RUBRICS.glob("*.md"), *DOCS.glob("*.md"), RUBRICS.parent / "README.md"]:
        for target in link.findall(path.read_text(encoding="utf-8")):
            assert (path.parent / target).exists(), f"{path.name}: broken link {target}"
