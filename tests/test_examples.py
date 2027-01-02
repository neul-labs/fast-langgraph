"""Smoke-test every runnable example in ``examples/``.

The examples are what new users copy first, so CI runs each one the way a
reader would: a fresh interpreter, the repository root as the working
directory, and a hard timeout. Examples that change global state (the
monkeypatch demos) are isolated by the subprocess.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_DIR = REPO_ROOT / "examples"
TIMEOUT_SECONDS = 120

# Examples that cannot run unattended in CI, keyed by file name, with the
# reason they are skipped. Leave this empty unless an example genuinely needs a
# network service or a credential; an example that fails for any other reason
# is a bug to fix, not to skip.
SKIPPED: dict[str, str] = {}

EXAMPLES = sorted(EXAMPLES_DIR.glob("*.py"))


def test_examples_are_discovered() -> None:
    """A smoke test that silently finds nothing to run is worse than none."""
    assert EXAMPLES, f"no examples found in {EXAMPLES_DIR}"


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda path: path.name)
def test_example_runs(example: Path) -> None:
    """Run one example in a subprocess and require a zero exit status."""
    reason = SKIPPED.get(example.name)
    if reason is not None:
        pytest.skip(reason)

    completed = subprocess.run(
        [sys.executable, str(example)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
    )

    assert completed.returncode == 0, (
        f"{example.name} exited with {completed.returncode}\n"
        f"--- stdout ---\n{completed.stdout}\n"
        f"--- stderr ---\n{completed.stderr}"
    )
