"""Subprocess tests for the deprecated LANGGRAPH_RS_AUTO_PATCH env var warning."""

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _import_in_subprocess(**env_overrides: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("FAST_LANGGRAPH_AUTO_PATCH", None)
    env.pop("LANGGRAPH_RS_AUTO_PATCH", None)
    env.update(env_overrides)
    return subprocess.run(
        [
            sys.executable,
            "-W",
            "default::DeprecationWarning",
            "-c",
            "import fast_langgraph",
        ],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_legacy_auto_patch_warns_when_set_alone() -> None:
    proc = _import_in_subprocess(LANGGRAPH_RS_AUTO_PATCH="1")
    assert proc.returncode == 0
    assert "DeprecationWarning" in proc.stderr
    assert "LANGGRAPH_RS_AUTO_PATCH" in proc.stderr
    assert "FAST_LANGGRAPH_AUTO_PATCH" in proc.stderr


def test_new_auto_patch_does_not_warn() -> None:
    proc = _import_in_subprocess(FAST_LANGGRAPH_AUTO_PATCH="1")
    assert proc.returncode == 0
    assert "LANGGRAPH_RS_AUTO_PATCH" not in proc.stderr


def test_both_auto_patch_vars_do_not_warn() -> None:
    proc = _import_in_subprocess(
        FAST_LANGGRAPH_AUTO_PATCH="1",
        LANGGRAPH_RS_AUTO_PATCH="1",
    )
    assert proc.returncode == 0
    assert "LANGGRAPH_RS_AUTO_PATCH" not in proc.stderr
