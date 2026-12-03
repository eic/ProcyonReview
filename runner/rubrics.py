"""procyon-review rubrics — which rubrics exist, and the order they are reviewed in.

Run as a script (runner/ on sys.path), so imports are flat siblings, not package-relative.

The engine carries no list of rubric names. The list and its order are the angle table of the
rubrics directory's README.md: one row per rubric, block-capable integrity angles first. That
order matters to a round: a `block` halts it, and the first rubric runs alone (review.run_rubrics),
so the README's order is the review order. tests/test_rubrics.py holds the table and the rubric
files to each other.
"""
import pathlib
import re

# A row of the angle table: | [`name`](name.md) | question | can block? |
_ROW = re.compile(r"^\| \[`(?P<name>[a-z][a-z-]*)`\]\((?P<file>[a-z][a-z-]*\.md)\) \|")

# Files of the rubrics directory that are not angles.
_NOT_RUBRICS = {"README", "_common"}


def rubric_order(rubrics_dir):
    """The rubric names of `rubrics_dir`, in the order of the angle table in its README.md.

    Raises ValueError when there is no table, a row's link does not name its own file, a name is
    listed twice, or a listed rubric has no file: a run must never be asked to dispatch a rubric
    that is not there."""
    d = pathlib.Path(rubrics_dir)
    readme = d / "README.md"
    if not readme.is_file():
        raise ValueError(f"no README.md in the rubrics directory {d}; it lists the rubrics to run")
    names = []
    for line in readme.read_text(encoding="utf-8").splitlines():
        m = _ROW.match(line)
        if not m:
            continue
        name = m["name"]
        if m["file"] != f"{name}.md":
            raise ValueError(f"{readme}: the row for `{name}` links to {m['file']}, not {name}.md")
        if name in names:
            raise ValueError(f"{readme}: `{name}` is listed twice")
        if not (d / f"{name}.md").is_file():
            raise ValueError(f"{readme} lists `{name}`, but {d / (name + '.md')} does not exist")
        names.append(name)
    if not names:
        raise ValueError(f"{readme} has no angle table; no rubric to run")
    return names


def resolve_rubrics(rubrics_dir, requested=""):
    """The rubrics a run judges: `requested` (comma-separated, in the order given) or, when that is
    empty, every rubric of the README table in table order. A requested name must be a rubric file
    of `rubrics_dir`, in the table or not; anything else raises ValueError."""
    wanted = [r.strip() for r in (requested or "").split(",") if r.strip()]
    if not wanted:
        return rubric_order(rubrics_dir)
    d = pathlib.Path(rubrics_dir)
    unknown = [r for r in wanted
               if r in _NOT_RUBRICS or not re.fullmatch(r"[a-z][a-z-]*", r)
               or not (d / f"{r}.md").is_file()]
    if unknown:
        raise ValueError(f"no such rubric in {d}: {', '.join(unknown)}")
    return wanted
