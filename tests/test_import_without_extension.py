"""Tests for importing the package when its optional Rust extension is absent."""

import subprocess
import sys
from pathlib import Path


def test_missing_extension_allows_wildcard_import_and_explains_rust_exports() -> None:
    """Keep pure-Python imports usable and explain unavailable Rust exports."""
    script = """
import sys
sys.modules["fast_langgraph.fast_langgraph"] = None

import fast_langgraph

assert not fast_langgraph.is_rust_available()
namespace = {}
exec("from fast_langgraph import *", namespace)
assert "is_rust_available" in namespace

try:
    fast_langgraph.RustLLMCache
except ImportError as error:
    assert "Rust extension not available" in str(error)
    assert "reinstall fast-langgraph" in str(error)
    assert "uv run maturin develop" in str(error)
else:
    raise AssertionError("RustLLMCache should explain that the extension is missing")
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        check=False,
        cwd=Path(__file__).resolve().parents[1],
        text=True,
    )

    assert result.returncode == 0, result.stderr
