"""
Tests for the accelerator module.
"""

import pytest

from fast_langgraph import accelerate_apply_writes, accelerate_triggers

channels = pytest.importorskip("langgraph.channels")
errors = pytest.importorskip("langgraph.errors")


def test_apply_writes_raises_channel_errors():
    """Two writes to a LastValue channel in one step are an error in LangGraph."""
    state = {"value": channels.LastValue(int)}

    with pytest.raises(errors.InvalidUpdateError):
        accelerate_apply_writes(state, [("a", "value", 1), ("b", "value", 2)])


def test_apply_writes_updates_channels():
    state = {"value": channels.LastValue(int), "other": channels.LastValue(int)}

    updated = accelerate_apply_writes(state, [("a", "value", 1), ("a", "unknown", 2)])

    assert updated == {"value"}
    assert state["value"].get() == 1


def test_triggers_compare_versions():
    state = {"value": channels.LastValue(int)}
    accelerate_apply_writes(state, [("a", "value", 1)])

    assert accelerate_triggers(state, {"value": 2}, {"value": 1}, ["value"])
    assert not accelerate_triggers(state, {"value": 2}, {"value": 2}, ["value"])
