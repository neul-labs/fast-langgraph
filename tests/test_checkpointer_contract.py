"""Shared checkpointer contract tests.

Runs the same LangGraph BaseCheckpointSaver contract against LangGraph's
reference savers (``InMemorySaver``, ``SqliteSaver``, ``AsyncSqliteSaver``) and
Fast LangGraph's Rust-backed savers so behavioral differences are caught
immediately and tracked with ``xfail(strict=True)`` until fixed.
"""

import operator
from datetime import datetime, timezone
from typing import Annotated, Any, TypedDict

import pytest
import pytest_asyncio
from langgraph.checkpoint.base import CheckpointTuple, empty_checkpoint
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

import fast_langgraph.checkpoint_wrapper as checkpoint_wrapper
from fast_langgraph import RustSQLiteCheckpointer

ISSUE_34_URL = "https://github.com/neul-labs/fast-langgraph/issues/34"
_RUST_SAVER_XFAIL = pytest.mark.xfail(
    strict=True,
    reason=f"Rust saver does not yet implement the BaseCheckpointSaver contract ({ISSUE_34_URL})",
)


class SamplePayload(BaseModel):
    """Pydantic model used to verify non-JSON round-trip serialization."""

    name: str
    score: float
    created_at: datetime


class InterruptGraphState(TypedDict):
    value: int
    steps: Annotated[list[str], operator.add]


def _build_interrupt_graph() -> StateGraph:
    def first(state: InterruptGraphState) -> InterruptGraphState:
        return {"value": state["value"] + 10, "steps": ["first"]}

    def second(state: InterruptGraphState) -> InterruptGraphState:
        return {"value": state["value"] * 3, "steps": ["second"]}

    builder = StateGraph(InterruptGraphState)
    builder.add_node("first", first)
    builder.add_node("second", second)
    builder.add_edge(START, "first")
    builder.add_edge("first", "second")
    builder.add_edge("second", END)
    return builder


def _sync_saver_params() -> list[Any]:
    params: list[Any] = [
        pytest.param("in_memory", id="InMemorySaver"),
        pytest.param("sqlite", id="SqliteSaver"),
    ]
    if hasattr(checkpoint_wrapper, "RustCheckpointSaver"):
        params.append(
            pytest.param(
                "rust_checkpoint_saver",
                id="RustCheckpointSaver",
                marks=_RUST_SAVER_XFAIL,
            )
        )
    params.append(
        pytest.param(
            "rust_sqlite_checkpointer",
            id="RustSQLiteCheckpointer",
            marks=_RUST_SAVER_XFAIL,
        )
    )
    if hasattr(checkpoint_wrapper, "RustSqliteSaver"):
        params.append(pytest.param("rust_sqlite_saver", id="RustSqliteSaver"))
    return params


def _async_saver_params() -> list[Any]:
    params: list[Any] = [
        pytest.param("in_memory", id="InMemorySaver"),
        pytest.param("async_sqlite", id="AsyncSqliteSaver"),
    ]
    if hasattr(checkpoint_wrapper, "RustCheckpointSaver"):
        params.append(
            pytest.param(
                "rust_checkpoint_saver",
                id="RustCheckpointSaver",
                marks=_RUST_SAVER_XFAIL,
            )
        )
    params.append(
        pytest.param(
            "rust_sqlite_checkpointer",
            id="RustSQLiteCheckpointer",
            marks=_RUST_SAVER_XFAIL,
        )
    )
    if hasattr(checkpoint_wrapper, "RustSqliteSaver"):
        params.append(pytest.param("rust_sqlite_saver", id="RustSqliteSaver"))
    return params


@pytest.fixture(params=_sync_saver_params())
def saver(request, tmp_path):
    """Yield each synchronous checkpointer under test."""
    kind = request.param
    if kind == "in_memory":
        yield InMemorySaver()
    elif kind == "sqlite":
        with SqliteSaver.from_conn_string(":memory:") as sqlite_saver:
            yield sqlite_saver
    elif kind == "rust_checkpoint_saver":
        yield checkpoint_wrapper.RustCheckpointSaver()
    elif kind == "rust_sqlite_checkpointer":
        yield RustSQLiteCheckpointer(str(tmp_path / "rust_raw.db"))
    elif kind == "rust_sqlite_saver":
        yield checkpoint_wrapper.RustSqliteSaver(str(tmp_path / "rust_saver.db"))
    else:
        raise ValueError(f"Unknown saver kind: {kind}")


@pytest_asyncio.fixture(params=_async_saver_params())
async def async_saver(request, tmp_path):
    """Yield each asynchronous checkpointer under test."""
    kind = request.param
    if kind == "in_memory":
        yield InMemorySaver()
    elif kind == "async_sqlite":
        async with AsyncSqliteSaver.from_conn_string(":memory:") as sqlite_saver:
            yield sqlite_saver
    elif kind == "rust_checkpoint_saver":
        yield checkpoint_wrapper.RustCheckpointSaver()
    elif kind == "rust_sqlite_checkpointer":
        yield RustSQLiteCheckpointer(str(tmp_path / "rust_raw_async.db"))
    elif kind == "rust_sqlite_saver":
        yield checkpoint_wrapper.RustSqliteSaver(str(tmp_path / "rust_saver_async.db"))
    else:
        raise ValueError(f"Unknown async saver kind: {kind}")


def test_put_and_get_tuple_roundtrip_with_rich_types(saver):
    """put/get_tuple round-trips non-JSON types (datetime, Pydantic models) and parent_config."""
    ts = datetime(2026, 12, 16, 12, 0, 0, tzinfo=timezone.utc)
    payload = SamplePayload(name="alpha", score=9.5, created_at=ts)

    cp1 = empty_checkpoint()
    cp1["channel_values"] = {"timestamp": ts, "payload": payload}
    cp1["channel_versions"] = {"timestamp": "1", "payload": "1"}

    cfg1 = saver.put(
        {"configurable": {"thread_id": "t-rich", "checkpoint_ns": ""}},
        cp1,
        {"source": "input", "step": 0},
        {"timestamp": "1", "payload": "1"},
    )
    assert cfg1["configurable"]["thread_id"] == "t-rich"
    assert cfg1["configurable"]["checkpoint_id"] == cp1["id"]

    loaded1 = saver.get_tuple(cfg1)
    assert isinstance(loaded1, CheckpointTuple)
    assert loaded1.checkpoint["id"] == cp1["id"]
    assert loaded1.checkpoint["channel_values"]["timestamp"] == ts
    assert loaded1.checkpoint["channel_values"]["payload"] == payload
    assert loaded1.metadata["source"] == "input"
    assert loaded1.parent_config is None

    # Second checkpoint links parent_config back to cfg1
    cp2 = empty_checkpoint()
    cp2["channel_values"] = {"timestamp": ts, "payload": payload}
    cp2["channel_versions"] = {"timestamp": "1", "payload": "2"}
    cfg2 = saver.put(
        cfg1,
        cp2,
        {"source": "loop", "step": 1},
        {"payload": "2"},
    )

    latest = saver.get_tuple({"configurable": {"thread_id": "t-rich"}})
    assert isinstance(latest, CheckpointTuple)
    assert latest.checkpoint["id"] == cp2["id"]
    assert latest.parent_config is not None
    assert latest.parent_config["configurable"]["checkpoint_id"] == cp1["id"]
    assert cfg2["configurable"]["checkpoint_id"] == cp2["id"]


def test_list_ordering_limit_before_and_filter(saver):
    """list() yields newest-first and honors limit, before, and metadata filter."""
    parent_cfg: dict[str, Any] = {
        "configurable": {"thread_id": "t-list", "checkpoint_ns": ""}
    }
    saved_configs: list[dict[str, Any]] = []
    for step in range(4):
        cp = empty_checkpoint()
        cp["channel_values"] = {"step": step}
        cp["channel_versions"] = {"step": str(step + 1)}
        source = "loop" if step % 2 == 0 else "input"
        parent_cfg = saver.put(
            parent_cfg,
            cp,
            {"source": source, "step": step},
            {"step": str(step + 1)},
        )
        saved_configs.append(parent_cfg)

    all_items = list(saver.list({"configurable": {"thread_id": "t-list"}}))
    assert [c.config["configurable"]["checkpoint_id"] for c in all_items] == [
        c["configurable"]["checkpoint_id"] for c in reversed(saved_configs)
    ]

    limited = list(saver.list({"configurable": {"thread_id": "t-list"}}, limit=2))
    assert len(limited) == 2
    assert (
        limited[0].config["configurable"]["checkpoint_id"]
        == saved_configs[-1]["configurable"]["checkpoint_id"]
    )

    before_items = list(
        saver.list({"configurable": {"thread_id": "t-list"}}, before=saved_configs[2])
    )
    assert [c.config["configurable"]["checkpoint_id"] for c in before_items] == [
        saved_configs[1]["configurable"]["checkpoint_id"],
        saved_configs[0]["configurable"]["checkpoint_id"],
    ]

    filtered = list(
        saver.list({"configurable": {"thread_id": "t-list"}}, filter={"source": "loop"})
    )
    assert len(filtered) == 2
    assert all(c.metadata["source"] == "loop" for c in filtered)


def test_put_writes_visible_in_pending_writes(saver):
    """put_writes() stores writes that appear in CheckpointTuple.pending_writes."""
    cp = empty_checkpoint()
    cfg = saver.put(
        {"configurable": {"thread_id": "t-writes", "checkpoint_ns": ""}},
        cp,
        {"source": "loop", "step": 1},
        {},
    )

    saver.put_writes(cfg, [("messages", "hello"), ("count", 7)], task_id="task-1")
    loaded = saver.get_tuple(cfg)
    assert isinstance(loaded, CheckpointTuple)
    assert loaded.pending_writes is not None
    assert ("task-1", "messages", "hello") in loaded.pending_writes
    assert ("task-1", "count", 7) in loaded.pending_writes


def test_separate_checkpoint_namespaces(saver):
    """Checkpoints under different checkpoint_ns values on the same thread stay isolated."""
    cp_root = empty_checkpoint()
    cp_root["channel_values"] = {"ns": "root"}
    cp_root["channel_versions"] = {"ns": "1"}
    saver.put(
        {"configurable": {"thread_id": "t-ns", "checkpoint_ns": ""}},
        cp_root,
        {"source": "input", "step": 0},
        {"ns": "1"},
    )

    cp_sub = empty_checkpoint()
    cp_sub["channel_values"] = {"ns": "child"}
    cp_sub["channel_versions"] = {"ns": "1"}
    saver.put(
        {"configurable": {"thread_id": "t-ns", "checkpoint_ns": "sub:1"}},
        cp_sub,
        {"source": "input", "step": 0},
        {"ns": "1"},
    )

    root_tuple = saver.get_tuple(
        {"configurable": {"thread_id": "t-ns", "checkpoint_ns": ""}}
    )
    sub_tuple = saver.get_tuple(
        {"configurable": {"thread_id": "t-ns", "checkpoint_ns": "sub:1"}}
    )
    assert root_tuple is not None
    assert sub_tuple is not None
    assert root_tuple.checkpoint["channel_values"]["ns"] == "root"
    assert sub_tuple.checkpoint["channel_values"]["ns"] == "child"


def test_delete_thread_removes_checkpoints_and_writes(saver):
    """delete_thread() removes all checkpoints and writes for the specified thread only."""
    cp1 = empty_checkpoint()
    cfg1 = saver.put(
        {"configurable": {"thread_id": "t-del-1", "checkpoint_ns": ""}},
        cp1,
        {"source": "input", "step": 0},
        {},
    )
    saver.put_writes(cfg1, [("x", 1)], task_id="task-1")

    cp2 = empty_checkpoint()
    saver.put(
        {"configurable": {"thread_id": "t-keep", "checkpoint_ns": ""}},
        cp2,
        {"source": "input", "step": 0},
        {},
    )

    saver.delete_thread("t-del-1")

    assert saver.get_tuple({"configurable": {"thread_id": "t-del-1"}}) is None
    assert list(saver.list({"configurable": {"thread_id": "t-del-1"}})) == []
    assert saver.get_tuple({"configurable": {"thread_id": "t-keep"}}) is not None


def test_graph_interrupt_before_resume_and_state_history_parity(saver):
    """Graph-level contract: interrupt_before, resume, and get_state_history match InMemorySaver."""
    config = {"configurable": {"thread_id": "t-interrupt"}}

    ref_graph = _build_interrupt_graph().compile(
        checkpointer=InMemorySaver(), interrupt_before=["second"]
    )
    sut_graph = _build_interrupt_graph().compile(
        checkpointer=saver, interrupt_before=["second"]
    )

    # Initial invoke pauses before "second"
    ref_paused = ref_graph.invoke({"value": 2, "steps": ["init"]}, config)
    sut_paused = sut_graph.invoke({"value": 2, "steps": ["init"]}, config)
    assert sut_paused == ref_paused == {"value": 12, "steps": ["init", "first"]}
    assert (
        sut_graph.get_state(config).next
        == ref_graph.get_state(config).next
        == ("second",)
    )

    # Resume with None input completes "second"
    ref_done = ref_graph.invoke(None, config)
    sut_done = sut_graph.invoke(None, config)
    assert sut_done == ref_done == {"value": 36, "steps": ["init", "first", "second"]}
    assert sut_graph.get_state(config).next == ()

    # Full get_state_history matches InMemorySaver
    ref_history = list(ref_graph.get_state_history(config))
    sut_history = list(sut_graph.get_state_history(config))
    assert len(sut_history) == len(ref_history)

    for sut_snap, ref_snap in zip(sut_history, ref_history):
        assert sut_snap.values == ref_snap.values
        assert sut_snap.next == ref_snap.next
        assert sut_snap.metadata["step"] == ref_snap.metadata["step"]
        assert sut_snap.metadata["source"] == ref_snap.metadata["source"]
        assert (sut_snap.parent_config is None) == (ref_snap.parent_config is None)


@pytest.mark.asyncio
async def test_async_contract_put_get_list_writes_delete(async_saver):
    """Async contract: aput, aget_tuple, alist, aput_writes, and adelete_thread."""
    cp = empty_checkpoint()
    cp["channel_values"] = {"msg": "async-hello"}
    cp["channel_versions"] = {"msg": "1"}

    cfg = await async_saver.aput(
        {"configurable": {"thread_id": "t-async", "checkpoint_ns": ""}},
        cp,
        {"source": "input", "step": 0},
        {"msg": "1"},
    )
    assert cfg["configurable"]["checkpoint_id"] == cp["id"]

    await async_saver.aput_writes(cfg, [("msg", "pending")], task_id="async-task")

    loaded = await async_saver.aget_tuple(cfg)
    assert isinstance(loaded, CheckpointTuple)
    assert loaded.checkpoint["channel_values"]["msg"] == "async-hello"
    assert loaded.pending_writes is not None
    assert ("async-task", "msg", "pending") in loaded.pending_writes

    listed = [
        item
        async for item in async_saver.alist({"configurable": {"thread_id": "t-async"}})
    ]
    assert len(listed) == 1
    assert listed[0].checkpoint["id"] == cp["id"]

    await async_saver.adelete_thread("t-async")
    assert (
        await async_saver.aget_tuple({"configurable": {"thread_id": "t-async"}}) is None
    )
