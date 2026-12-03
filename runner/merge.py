"""procyon-review merge — the auto-merge rule and the path policy it reads.

Run as a script (runner/ on sys.path), so imports are flat siblings, not package-relative."""

import re
import tomllib
from dataclasses import dataclass

import checks as ci

# The built-in policy. The first two are `[paths]` of the code repository's procyon.toml
# (`ai_owned`, `guarded`) as of this engine; pass that file with --paths-config to read them from
# it instead. The others are names of the code repository's CI jobs.
DEFAULT_PREFIXES = ("analyses/", "procyon/")
DEFAULT_ALLOW = ("plans.lock",)
DEFAULT_REQUIRED_CHECKS = ("build",)
DEFAULT_REPRODUCE_CHECK = "reproduce"
DEFAULT_ANALYSES_PREFIX = "analyses/"


@dataclass(frozen=True)
class MergePolicy:
    """What a pull request may change, and which checks must have passed, for it to merge on AI
    review alone.

    prefixes         directories the AIs own: a changed path under one of them is in scope
    allow_files      exact human-owned paths a machine-validated change may also touch (the plans
                     pin, whose forward-only rule the code repository's `build` check enforces)
    required_checks  checks that must have passed on the head
    reproduce_check  name of the job that regenerates an analysis's CI tables (see checks.gate)
    analyses_prefix  where the analyses live: `<prefix><Area>/<Name>/`
    """
    prefixes: tuple = DEFAULT_PREFIXES
    allow_files: tuple = DEFAULT_ALLOW
    required_checks: tuple = DEFAULT_REQUIRED_CHECKS
    reproduce_check: str = DEFAULT_REPRODUCE_CHECK
    analyses_prefix: str = DEFAULT_ANALYSES_PREFIX

    def __post_init__(self):
        for prefix in (*self.prefixes, self.analyses_prefix):
            # `analyses` without the slash would also own `analyses-of-mine/`.
            if prefix and not prefix.endswith("/"):
                raise ValueError(f"a path prefix must end with '/': {prefix!r}")
        if not self.prefixes or not all(self.prefixes):
            raise ValueError("the merge policy needs at least one non-empty path prefix")

    def owns(self, path):
        return path.startswith(self.prefixes) or path in self.allow_files

    def outside(self, paths):
        """The changed paths that are neither under an AI-owned prefix nor an allowed file."""
        return sorted(p for p in paths if not self.owns(p))

    def describe(self):
        return ", ".join(self.prefixes)


def load_paths_config(path):
    """(ai_owned, guarded) from the `[paths]` table of a procyon.toml. The file must be a trusted
    copy — the base branch's, never the pull request's — because it decides what merges without a
    human. Raises ValueError when it is not what the code repository documents."""
    with open(path, "rb") as f:
        try:
            paths = tomllib.load(f).get("paths")
        except tomllib.TOMLDecodeError as e:
            raise ValueError(f"{path}: not valid TOML: {e}") from e
    if not isinstance(paths, dict):
        raise ValueError(f"{path}: no [paths] table")
    out = []
    for key in ("ai_owned", "guarded"):
        value = paths.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
            raise ValueError(f"{path}: [paths] {key} must be a list of non-empty strings")
        out.append(tuple(value))
    return out[0], out[1]


def add_policy_arguments(ap):
    """The merge-policy options, shared by review.py and merge_from_scoreboard.py."""
    ap.add_argument("--paths-config", default="",
                    help="a TRUSTED copy of the code repository's procyon.toml (the base "
                         "branch's): its [paths] ai_owned and guarded lists become the path "
                         "prefixes and the allowed files, unless the two options below are given")
    ap.add_argument("--merge-path-prefix", action="append", default=None, metavar="PREFIX/",
                    help="auto-merge only PRs whose every changed path is under one of these "
                         "prefixes (or is a --merge-allow-file); anything else is left for a "
                         f"human. Repeatable. Default: {' '.join(DEFAULT_PREFIXES)}")
    ap.add_argument("--merge-allow-file", action="append", default=None, metavar="PATH",
                    help="an exact path outside the prefixes that an auto-mergeable PR may also "
                         f"touch. Repeatable. Default: {' '.join(DEFAULT_ALLOW)}")
    ap.add_argument("--require-check", action="append", default=None, metavar="NAME",
                    help="a check that must have passed on HEAD for an auto-merge. Repeatable. "
                         f"Default: {' '.join(DEFAULT_REQUIRED_CHECKS)}")
    ap.add_argument("--reproduce-check", default=DEFAULT_REPRODUCE_CHECK, metavar="NAME",
                    help="the CI job that regenerates an analysis's reference/ci tables; its "
                         "matrix entries are named `NAME (<Area>/<Name>)`. Named in the CI-status "
                         "block and required by the merge gate. Empty: no such job "
                         f"(default: {DEFAULT_REPRODUCE_CHECK})")
    ap.add_argument("--analyses-prefix", default=DEFAULT_ANALYSES_PREFIX, metavar="PREFIX/",
                    help=f"where the analyses live (default: {DEFAULT_ANALYSES_PREFIX})")


def policy_from_args(a):
    """The MergePolicy the parsed options describe. Explicit options win over --paths-config,
    which wins over the built-in defaults. Raises ValueError on a bad config or prefix."""
    prefixes, allow = DEFAULT_PREFIXES, DEFAULT_ALLOW
    if a.paths_config:
        prefixes, allow = load_paths_config(a.paths_config)
    if a.merge_path_prefix is not None:
        prefixes = tuple(a.merge_path_prefix)
    if a.merge_allow_file is not None:
        allow = tuple(a.merge_allow_file)
    required = (tuple(a.require_check) if a.require_check is not None
                else DEFAULT_REQUIRED_CHECKS)
    return MergePolicy(prefixes=tuple(prefixes), allow_files=tuple(allow),
                       required_checks=required, reproduce_check=a.reproduce_check or "",
                       analyses_prefix=a.analyses_prefix or "")


def changed_paths(diff_text):
    """Repo-relative paths touched by a unified diff (both sides, to catch renames/deletes).

    Parsed from the human patch headers, which git quotes for names with control or non-ASCII
    bytes (and this skips): display only. A merge decision reads `read_paths` instead."""
    paths = set()
    for m in re.finditer(r"^diff --git a/(.+?) b/(.+)$", diff_text, flags=re.M):
        paths.add(m.group(1)); paths.add(m.group(2))
    return paths


def read_paths(path):
    """The changed paths runner/pr_diff.py wrote (`--paths-out`): NUL-terminated raw names, exact
    whatever bytes they contain."""
    with open(path, "rb") as f:
        return {p.decode("utf-8", "surrogateescape") for p in f.read().split(b"\0") if p}



def decide_merge(states, candidates, all_green, paths, head, policy, checks):
    """The single auto-merge rule, shared by the post-review path and the no-dispatch merge mode.

    Mergeable iff there is a head commit, the policy's required checks are green on it (so the
    merge path is self-sufficient and safe to run on comment events, not only after a successful
    build), every rubric is green on it (fresh, not stale), every changed path is under one of the
    policy's prefixes or is one of its allowed files, and the reproduce checks hold (checks.gate).
    `checks` is the head's CI results as checks.load returns them; None (not known) refuses.
    Returns (merge_ok, reason)."""
    paths = set(paths or ())
    if not head:
        return False, "no head_sha; refusing to merge"
    required = ci.gate(checks, policy.required_checks, "")
    if required:
        return False, f"{required}; refusing to merge"
    if not all_green:
        return False, f"not all rubrics green on HEAD: {[r for r in candidates if states[r] != 'green']}"
    if not paths:
        return False, "the changed paths are not known; refusing to merge"
    outside = policy.outside(paths)
    if outside:
        return False, (f"PR touches paths outside {policy.describe()} "
                       f"(allowed extras: {sorted(policy.allow_files)}); needs human merge")
    reproduce = ci.gate(checks, (), policy.reproduce_check, paths, policy.analyses_prefix)
    if reproduce:
        return False, f"{reproduce}; needs human merge"
    return True, f"all rubrics green on {head[:7]}; only {policy.describe()} + allowed files"
