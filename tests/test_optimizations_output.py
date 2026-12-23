"""enable_all_optimizations()'s printed output must not state speed figures.

The README says the speed figures are being re-measured (#13), so the
runtime output should only say which optimizations were applied.
"""

import re

import pytest

import fast_langgraph.optimizations as optimizations

SPEED_FIGURE = re.compile(r"\d+(\.\d+)?(-\d+(\.\d+)?)?x\b|\bspeedup\b|\bfaster\b", re.I)


@pytest.fixture(autouse=True)
def _restore() -> None:
    yield
    optimizations.disable_all_optimizations(verbose=False)


def test_enable_all_optimizations_output_has_no_speed_figures(
    capsys: pytest.CaptureFixture[str],
) -> None:
    results = optimizations.enable_all_optimizations(verbose=True)
    out = capsys.readouterr().out
    if results["total_enabled"] > 0:
        assert "optimizations enabled" in out
    assert not SPEED_FIGURE.search(out), out


def test_print_optimization_report_output_has_no_speed_figures(
    capsys: pytest.CaptureFixture[str],
) -> None:
    optimizations.print_optimization_report()
    out = capsys.readouterr().out
    assert not SPEED_FIGURE.search(out), out


def test_get_optimization_status_has_no_expected_speedup() -> None:
    status = optimizations.get_optimization_status()
    assert "expected_speedup" not in status


def test_module_docstring_has_no_speed_figures() -> None:
    assert optimizations.__doc__ is not None
    assert not SPEED_FIGURE.search(optimizations.__doc__), optimizations.__doc__
