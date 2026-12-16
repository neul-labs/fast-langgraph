"""Unit and LangGraph integration tests for RustSqliteSaver."""

import operator
from typing import Annotated, TypedDict

import pytest
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    CheckpointTuple,
    empty_checkpoint,
)
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from fast_langgraph import RustSqliteSaver


class TwoNodeState(TypedDict):
    count: int
    log: Annotated[list[str], operator.add]


def _build_two_node_graph() -> StateGraph:
    def step_a(state: TwoNodeState) -> TwoNodeState:
        return {"count": state["count"] + 1, "log": ["a"]}

    def step_b(state: TwoNodeState) -> TwoNodeState:
        return {"count": state["count"] * 2, "log": ["b"]}

    builder = StateGraph(TwoNodeState)
    builder.add_node("step_a", step_a)
    builder.add_node("step_b", step_b)
    builder.add_edge(START, "step_a")
    builder.add_edge("step_a", "step_b")
    builder.add_edge("step_b", END)
    return builder


def test_is_base_checkpoint_saver(tmp_path):
    saver = RustSqliteSaver(str(tmp_path / "cp.db"))
    assert isinstance(saver, BaseCheckpointSaver)


def test_put_get_tuple_and_parent_config(tmp_path):
    saver = RustSqliteSaver(str(tmp_path / "cp.db"))

    cp1 = empty_checkpoint()
    cp1["channel_values"] = {"x": 1}
    cfg1 = saver.put(
        {"configurable": {"thread_id": "t1", "checkpoint_ns": ""}},
        cp1,
        {"source": "input", "step": 0},
        {},
    )
    assert cfg1["configurable"]["thread_id"] == "t1"
    assert cfg1["configurable"]["checkpoint_ns"] == ""
    assert cfg1["configurable"]["checkpoint_id"] == cp1["id"]

    cp2 = empty_checkpoint()
    cp2["channel_values"] = {"x": 2}
    cfg2 = saver.put(cfg1, cp2, {"source": "loop", "step": 1}, {})
    assert cfg2["configurable"]["checkpoint_id"] == cp2["id"]

    # Latest lookup (no checkpoint_id)
    latest = saver.get_tuple({"configurable": {"thread_id": "t1"}})
    assert isinstance(latest, CheckpointTuple)
    assert latest.checkpoint["id"] == cp2["id"]
    assert latest.checkpoint["channel_values"] == {"x": 2}
    assert latest.parent_config is not None
    assert latest.parent_config["configurable"]["checkpoint_id"] == cp1["id"]

    # Specific checkpoint lookup
    first = saver.get_tuple(cfg1)
    assert first is not None
    assert first.checkpoint["id"] == cp1["id"]
    assert first.parent_config is None

    # Missing thread / missing checkpoint
    assert saver.get_tuple({"configurable": {"thread_id": "nonexistent"}}) is None
    assert (
        saver.get_tuple(
            {"configurable": {"thread_id": "t1", "checkpoint_id": "missing"}}
        )
        is None
    )


def test_checkpoint_ns_isolation(tmp_path):
    saver = RustSqliteSaver(str(tmp_path / "ns.db"))

    cp_root = empty_checkpoint()
    cp_root["channel_values"] = {"scope": "root"}
    saver.put(
        {"configurable": {"thread_id": "t1", "checkpoint_ns": ""}},
        cp_root,
        {"source": "input", "step": 0},
        {},
    )

    cp_sub = empty_checkpoint()
    cp_sub["channel_values"] = {"scope": "subgraph"}
    saver.put(
        {"configurable": {"thread_id": "t1", "checkpoint_ns": "sub:1"}},
        cp_sub,
        {"source": "input", "step": 0},
        {},
    )

    root_tuple = saver.get_tuple(
        {"configurable": {"thread_id": "t1", "checkpoint_ns": ""}}
    )
    sub_tuple = saver.get_tuple(
        {"configurable": {"thread_id": "t1", "checkpoint_ns": "sub:1"}}
    )
    assert root_tuple is not None
    assert sub_tuple is not None
    assert root_tuple.checkpoint["channel_values"] == {"scope": "root"}
    assert sub_tuple.checkpoint["channel_values"] == {"scope": "subgraph"}


def test_list_filter_before_limit_and_all_threads(tmp_path):
    saver = RustSqliteSaver(str(tmp_path / "list.db"))

    configs = []
    parent_cfg = {"configurable": {"thread_id": "t1", "checkpoint_ns": ""}}
    for step in range(4):
        cp = empty_checkpoint()
        cp["channel_values"] = {"step": step}
        parent_cfg = saver.put(
            parent_cfg,
            cp,
            {"source": "loop" if step % 2 == 0 else "input", "step": step},
            {},
        )
        configs.append(parent_cfg)

    # Also add a checkpoint on a second thread
    cp_other = empty_checkpoint()
    saver.put(
        {"configurable": {"thread_id": "t2", "checkpoint_ns": ""}},
        cp_other,
        {"source": "input", "step": 0},
        {},
    )

    # Full list for t1 is in reverse checkpoint_id order
    all_t1 = list(saver.list({"configurable": {"thread_id": "t1"}}))
    assert [t.config["configurable"]["checkpoint_id"] for t in all_t1] == [
        c["configurable"]["checkpoint_id"] for c in reversed(configs)
    ]

    # limit
    limited = list(saver.list({"configurable": {"thread_id": "t1"}}, limit=2))
    assert len(limited) == 2
    assert (
        limited[0].config["configurable"]["checkpoint_id"]
        == configs[-1]["configurable"]["checkpoint_id"]
    )

    # before
    before_res = list(
        saver.list({"configurable": {"thread_id": "t1"}}, before=configs[2])
    )
    assert [t.config["configurable"]["checkpoint_id"] for t in before_res] == [
        configs[1]["configurable"]["checkpoint_id"],
        configs[0]["configurable"]["checkpoint_id"],
    ]

    # filter by metadata
    filtered = list(
        saver.list({"configurable": {"thread_id": "t1"}}, filter={"source": "loop"})
    )
    assert len(filtered) == 2
    assert all(t.metadata["source"] == "loop" for t in filtered)

    # config=None lists across all threads
    all_threads = list(saver.list(None))
    assert len(all_threads) == 5


def test_put_writes_and_delete_thread(tmp_path):
    db_path = str(tmp_path / "writes.db")
    saver = RustSqliteSaver(db_path)

    cp = empty_checkpoint()
    cfg = saver.put(
        {"configurable": {"thread_id": "t1", "checkpoint_ns": ""}},
        cp,
        {"source": "loop", "step": 1},
        {},
    )

    saver.put_writes(cfg, [("messages", "hello"), ("count", 42)], task_id="task-1")
    # Duplicate positive write index for same task_id should not overwrite
    saver.put_writes(cfg, [("messages", "ignored")], task_id="task-1")

    # Reload from a fresh instance to verify SQLite persistence of writes
    saver_reloaded = RustSqliteSaver(db_path)
    loaded = saver_reloaded.get_tuple(cfg)
    assert loaded is not None
    assert loaded.pending_writes == [
        ("task-1", "messages", "hello"),
        ("task-1", "count", 42),
    ]

    # delete_thread clears checkpoints and pending writes
    saver_reloaded.delete_thread("t1")
    assert saver_reloaded.get_tuple({"configurable": {"thread_id": "t1"}}) is None
    assert list(saver_reloaded.list({"configurable": {"thread_id": "t1"}})) == []
    assert list(saver_reloaded.list(None)) == []


def test_two_node_state_graph_matches_in_memory_saver(tmp_path):
    """Compile a two-node StateGraph, invoke, resume, and compare get_state_history to InMemorySaver."""
    db_path = str(tmp_path / "graph.db")
    rust_saver = RustSqliteSaver(db_path, compression="zstd")
    mem_saver = InMemorySaver()

    rust_graph = _build_two_node_graph().compile(checkpointer=rust_saver)
    mem_graph = _build_two_node_graph().compile(checkpointer=mem_saver)

    config = {"configurable": {"thread_id": "thread-1"}}

    # First run: (1 + 1) * 2 = 4
    rust_out1 = rust_graph.invoke({"count": 1, "log": ["init"]}, config)
    mem_out1 = mem_graph.invoke({"count": 1, "log": ["init"]}, config)
    assert rust_out1 == mem_out1 == {"count": 4, "log": ["init", "a", "b"]}

    # Second run on same thread (resume from persisted state): (10 + 1) * 2 = 22
    rust_out2 = rust_graph.invoke({"count": 10, "log": ["resume"]}, config)
    mem_out2 = mem_graph.invoke({"count": 10, "log": ["resume"]}, config)
    assert (
        rust_out2
        == mem_out2
        == {
            "count": 22,
            "log": ["init", "a", "b", "resume", "a", "b"],
        }
    )

    # Compare full state history against InMemorySaver
    rust_history = list(rust_graph.get_state_history(config))
    mem_history = list(mem_graph.get_state_history(config))
    assert len(rust_history) == len(mem_history)

    for rust_snap, mem_snap in zip(rust_history, mem_history):
        assert rust_snap.values == mem_snap.values
        assert rust_snap.next == mem_snap.next
        assert rust_snap.metadata["step"] == mem_snap.metadata["step"]
        assert rust_snap.metadata["source"] == mem_snap.metadata["source"]
        assert (rust_snap.parent_config is None) == (mem_snap.parent_config is None)

    # Re-open SQLite DB in a fresh saver instance and verify persistence
    reopened_graph = _build_two_node_graph().compile(
        checkpointer=RustSqliteSaver(db_path, compression="zstd")
    )
    reopened_state = reopened_graph.get_state(config)
    assert reopened_state.values == mem_out2


@pytest.mark.asyncio
async def test_async_graph_execution_and_saver_methods(tmp_path):
    saver = RustSqliteSaver(str(tmp_path / "async.db"))
    graph = _build_two_node_graph().compile(checkpointer=saver)
    config = {"configurable": {"thread_id": "async-thread"}}

    result = await graph.ainvoke({"count": 3, "log": ["start"]}, config)
    assert result == {"count": 8, "log": ["start", "a", "b"]}

    latest = await saver.aget_tuple(config)
    assert latest is not None
    assert latest.checkpoint["channel_values"]["count"] == 8

    history = [item async for item in saver.alist(config)]
    assert len(history) >= 3

    await saver.adelete_thread("async-thread")
    assert await saver.aget_tuple(config) is None


def test_readme_checkpointing_example_verbatim(tmp_path, monkeypatch):
    """Verbatim copy of README.md '2. Fast Checkpointing (Biggest Impact)' example."""
    monkeypatch.chdir(tmp_path)
    graph = _build_two_node_graph()

    # --- Verbatim from README.md ---
    from fast_langgraph import RustSqliteSaver

    # Rust-backed replacement for the default SQLite checkpointer
    checkpointer = RustSqliteSaver("state.db")
    graph = graph.compile(checkpointer=checkpointer)
    # --- End verbatim ---

    result = graph.invoke(
        {"count": 2, "log": ["readme"]},
        {"configurable": {"thread_id": "readme-thread"}},
    )
    assert result == {"count": 6, "log": ["readme", "a", "b"]}
    assert (tmp_path / "state.db").exists()
