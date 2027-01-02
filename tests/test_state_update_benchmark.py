"""Regression coverage for the sustained state-update benchmark's comparison."""

import pytest

from scripts import benchmark_rust_strengths as benchmark


@pytest.mark.parametrize(
    "update_state", [benchmark.python_state_update, benchmark.langgraph_state_update]
)
def test_state_update_shallow_copies_dict_and_extends_existing_list(update_state):
    state = {"messages": [{"content": "initial"}], "current_step": 0, "context": {}}
    update = {"messages": [{"content": "new"}], "current_step": 1}

    result = update_state(state, update, ["messages"])

    assert result is not state
    assert result["messages"] is state["messages"]
    assert result["messages"] == [{"content": "initial"}, {"content": "new"}]
    assert result["messages"][-1] is update["messages"][0]
    assert result["context"] is state["context"]
    assert result["current_step"] == 1
    assert state["current_step"] == 0
    assert update == {"messages": [{"content": "new"}], "current_step": 1}
