"""pytest configuration for this directory.

Most of the engine's tests are plain scripts: `python3 tests/test_x.py` runs their checks and
exits 0 or 1. Some of those also define `test_*` functions, which pytest collects; the ones listed
here do their work at import time or in a `main()` only, so under pytest they would either end the
whole session (a module-level `sys.exit`) or be collected as empty. They are run as scripts
instead — `.github/workflows/tests.yml` runs every test file that way.
"""

collect_ignore = [
    "test_billing.py",
    "test_local_review.py",
    "test_parallel_rubrics.py",
    "test_patch_digest.py",
    "test_provider_down.py",
    "test_reviewer_no_shell.py",
    "test_spend_journal.py",
    "test_thread_states.py",
    "test_tool_trace.py",
]
