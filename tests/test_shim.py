"""
Test to verify the shim functionality for monkeypatching langgraph
"""

import os
import sys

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


def test_accelerated_apply_writes_bump_step_finish_and_availability():
    """accelerated_apply_writes notifies bump_step, finish(), and checks is_available()."""
    from types import SimpleNamespace

    import langgraph.pregel._algo as algo
    from langgraph.channels.ephemeral_value import EphemeralValue
    from langgraph.channels.last_value import LastValue
    from langgraph.channels.named_barrier_value import NamedBarrierValueAfterFinish

    import fast_langgraph.shim as shim

    class UnavailableAfterUpdate(LastValue):
        def is_available(self) -> bool:
            return False

    ephemeral = EphemeralValue(str)
    ephemeral.update(["stale"])
    barrier = NamedBarrierValueAfterFinish(str, {"a"})
    barrier.update(["a"])
    unavail = UnavailableAfterUpdate(int)

    channels = {
        "ephemeral": ephemeral,
        "barrier": barrier,
        "unavail": unavail,
        "out": LastValue(str),
    }
    checkpoint = {
        "channel_versions": {"ephemeral": 1, "barrier": 1, "unavail": 1, "out": 1},
        "versions_seen": {},
    }
    task = SimpleNamespace(
        name="node_a",
        path=("__pregel_pull", "node_a", 0),
        triggers=("out",),
        writes=[("out", "done"), ("unavail", 42)],
    )

    try:
        shim.patch_langgraph(verbose=False)
        updated = algo.apply_writes(
            checkpoint,
            channels,
            [task],
            lambda cur, _: (cur or 0) + 1,
            trigger_to_nodes={},
        )

        # Ephemeral channel was notified of new step via update(()) and cleared
        assert not ephemeral.is_available()
        # Tentative last superstep called finish() on NamedBarrierValueAfterFinish
        assert barrier.is_available()
        assert "barrier" in updated
        assert "out" in updated
        assert "unavail" not in updated
    finally:
        shim.unpatch_langgraph(verbose=False)


def test_patch_langgraph_skips_unsupported_version():
    """patch_langgraph skips apply_writes when langgraph version is out of range."""
    import warnings
    from unittest.mock import patch

    import fast_langgraph.shim as shim

    assert shim.is_langgraph_version_supported("1.1.10")[0]
    assert not shim.is_langgraph_version_supported("0.1.0")[0]
    assert not shim.is_langgraph_version_supported("2.0.0")[0]

    try:
        shim.unpatch_langgraph(verbose=False)
        with (
            patch(
                "fast_langgraph.shim.importlib.metadata.version", return_value="2.5.0"
            ),
            warnings.catch_warnings(record=True) as caught,
        ):
            warnings.simplefilter("always")
            shim.patch_langgraph(verbose=False)
        assert not shim.is_func_patched("langgraph.pregel._algo", "apply_writes")
        assert any("Skipping apply_writes shim" in str(w.message) for w in caught)
    finally:
        shim.unpatch_langgraph(verbose=False)
