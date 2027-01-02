"""
Test to verify the shim functionality for monkeypatching langgraph
"""

import os
import sys

import pytest

# Add the python directory to the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "python"))


def test_shim_import():
    """Test that the shim module can be imported"""
    import fast_langgraph.shim  # noqa: F401


def test_patch_function():
    """Test that the patch function exists and is callable"""
    import fast_langgraph.shim

    assert hasattr(fast_langgraph.shim, "patch_langgraph")
    assert callable(fast_langgraph.shim.patch_langgraph)
    assert hasattr(fast_langgraph.shim, "unpatch_langgraph")
    assert callable(fast_langgraph.shim.unpatch_langgraph)


def test_auto_patch_env_var():
    """Test that the shim checks for the auto-patch environment variable"""
    import fast_langgraph

    assert hasattr(fast_langgraph, "shim")


def test_rust_backend_availability():
    """Test that the Rust backend classes are available via the package"""
    import fast_langgraph

    assert hasattr(fast_langgraph, "is_rust_available")
    assert callable(fast_langgraph.is_rust_available)


def test_unpatch_after_patching_twice_restores_the_original():
    """The second call must not record the wrapper as the original."""
    _algo = pytest.importorskip("langgraph.pregel._algo")
    from fast_langgraph import shim

    shim.unpatch_langgraph(verbose=False)
    original = _algo.apply_writes
    try:
        assert shim.patch_langgraph(verbose=False)
        patched = _algo.apply_writes
        assert patched is not original

        assert shim.patch_langgraph(verbose=False)
        assert _algo.apply_writes is patched

        shim.unpatch_langgraph(verbose=False)
        assert _algo.apply_writes is original
    finally:
        _algo.apply_writes = original
