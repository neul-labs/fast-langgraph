"""
patch_algo() and unpatch_algo() never changed anything and are deprecated.
"""

import pytest

import fast_langgraph


@pytest.mark.parametrize("name", ["patch_algo", "unpatch_algo"])
def test_deprecated_and_reports_no_patch(name, capsys):
    _algo = pytest.importorskip("langgraph.pregel._algo")
    before = _algo.apply_writes

    with pytest.warns(DeprecationWarning, match=f"{name}.*shim") as record:
        assert getattr(fast_langgraph, name)() is False

    assert record[0].filename == __file__
    assert _algo.apply_writes is before
    assert capsys.readouterr().out == ""
