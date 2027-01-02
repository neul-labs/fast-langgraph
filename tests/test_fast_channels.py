"""Tests for RustLastValue and FastChannelUpdater (including mixed Python/Rust channels)."""

import pytest

import fast_langgraph

pytestmark = pytest.mark.skipif(
    not fast_langgraph.is_rust_available(),
    reason="Rust extension not available",
)


def test_rust_last_value_operations() -> None:
    """RustLastValue supports update, get, availability, checkpointing, and single-write checks."""
    chan = fast_langgraph.RustLastValue(int, "test_channel")
    assert chan.key == "test_channel"
    assert not chan.is_available()

    assert chan.update([42]) is True
    assert chan.is_available()
    assert chan.get() == 42

    checkpoint = chan.checkpoint()
    assert checkpoint == 42

    restored = fast_langgraph.RustLastValue.from_checkpoint(int, checkpoint, "restored")
    assert restored.key == "restored"
    assert restored.get() == 42

    with pytest.raises(ValueError):
        chan.update([1, 2])


def test_fast_channel_updater_rust_channels() -> None:
    """FastChannelUpdater applies batched writes across multiple RustLastValue channels."""
    rust_chan1 = fast_langgraph.RustLastValue(int, "rust1")
    rust_chan2 = fast_langgraph.RustLastValue(str, "rust2")

    channels = {
        "rust1": rust_chan1,
        "rust2": rust_chan2,
    }
    pending_writes = {
        "rust1": [100],
        "rust2": ["hello"],
    }

    updater = fast_langgraph.FastChannelUpdater()
    updated = updater.apply_writes_batch(channels, pending_writes)

    assert rust_chan1.get() == 100
    assert rust_chan2.get() == "hello"
    assert set(updated) == {"rust1", "rust2"}


def test_fast_channel_updater_mixed_python_and_rust_channels() -> None:
    """FastChannelUpdater applies batched writes across mixed Python and Rust channels."""
    langgraph_channels = pytest.importorskip("langgraph.channels")

    rust_chan = fast_langgraph.RustLastValue(int, "rust")
    py_chan = langgraph_channels.LastValue(int)
    py_chan.key = "python"

    channels = {
        "rust": rust_chan,
        "python": py_chan,
    }
    pending_writes = {
        "rust": [42],
        "python": [99],
    }

    updater = fast_langgraph.FastChannelUpdater()
    updated = updater.apply_writes_batch(channels, pending_writes)

    assert rust_chan.get() == 42
    assert py_chan.get() == 99
    assert set(updated) == {"rust", "python"}
