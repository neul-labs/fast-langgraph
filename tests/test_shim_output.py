"""The shim's printed output must not state speed figures.

The README says the speed figures are being re-measured (#13), so the
runtime output should only say which patches were applied.
"""

import re

import pytest

import fast_langgraph
from fast_langgraph import shim

SPEED_FIGURE = re.compile(r"\d+(\.\d+)?(-\d+(\.\d+)?)?x\b|\bspeedup\b|\bfaster\b", re.I)


@pytest.fixture(autouse=True)
def _restore() -> None:
    yield
    shim.unpatch_langgraph(verbose=False)


def test_patch_langgraph_output_has_no_speed_figures(
    capsys: pytest.CaptureFixture[str],
) -> None:
    pytest.importorskip("langgraph")
    shim.patch_langgraph(verbose=True)
    out = capsys.readouterr().out
    assert "apply_writes" in out or "no automatic patches" in out
    assert not SPEED_FIGURE.search(out), out


def test_print_status_output_has_no_speed_figures(
    capsys: pytest.CaptureFixture[str],
) -> None:
    fast_langgraph.shim.print_status()
    out = capsys.readouterr().out
    assert not SPEED_FIGURE.search(out), out
