"""Contract tests for the Rust-backed LangGraph checkpoint savers.

Runs LangGraph's own conformance suite (``langgraph-checkpoint-conformance``)
when it is installed, plus graph-level tests that compile real graphs with the
savers: round-trip, metadata, pending writes, latest checkpoint, and an
interrupt/resume flow with a human-approval interrupt.
"""

import asyncio
import operator
import sys
from collections.abc import Callable
from typing import Annotated, Any, List, TypedDict

import pytest

pytest.importorskip("langgraph")

from langgraph.checkpoint.base import BaseCheckpointSaver  # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from langgraph.graph import END, START, StateGraph  # noqa: E402
from langgraph.types import Command, interrupt  # noqa: E402

from fast_langgraph.checkpoint_wrapper import (  # noqa: E402
    RustCheckpointSaver,
    RustSqliteSaver,
)

SAVER_FACTORIES: dict[str, Callable[[Any], BaseCheckpointSaver]] = {
    "RustCheckpointSaver": lambda tmp_path: RustCheckpointSaver(),
    "RustSqliteSaver": lambda tmp_path: RustSqliteSaver(str(tmp_path / "cp.db")),
    "RustSqliteSaver-zstd": lambda tmp_path: RustSqliteSaver(
        str(tmp_path / "cpz.db"), compression="zstd"
    ),
    "RustSqliteSaver-memory": lambda tmp_path: RustSqliteSaver(":memory:"),
}


@pytest.fixture(params=sorted(SAVER_FACTORIES))
def saver(request: Any, tmp_path: Any) -> BaseCheckpointSaver:
    return SAVER_FACTORIES[request.param](tmp_path)


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


class CountState(TypedDict):
    n: int
    log: Annotated[List[str], operator.add]


def _counter_graph(checkpointer: BaseCheckpointSaver) -> Any:
    g = StateGraph(CountState)
    g.add_node("inc", lambda s: {"n": s["n"] + 1, "log": ["inc"]})
    g.add_node("double", lambda s: {"n": s["n"] * 2, "log": ["double"]})
    g.add_edge(START, "inc")
    g.add_edge("inc", "double")
    g.add_edge("double", END)
    return g.compile(checkpointer=checkpointer)


class ApprovalState(TypedDict):
    request: str
    approved: bool
    result: str


def _approval_graph(checkpointer: BaseCheckpointSaver) -> Any:
    def draft(state: ApprovalState) -> dict:
        return {"result": f"draft for {state['request']}"}

    def ask_human(state: ApprovalState) -> dict:
        answer = interrupt({"question": "Approve?", "draft": state["result"]})
        return {"approved": answer == "yes"}

    def finish(state: ApprovalState) -> dict:
        status = "sent" if state["approved"] else "rejected"
        return {"result": f"{state['result']} ({status})"}

    g = StateGraph(ApprovalState)
    g.add_node("draft", draft)
    g.add_node("ask_human", ask_human)
    g.add_node("finish", finish)
    g.add_edge(START, "draft")
    g.add_edge("draft", "ask_human")
    g.add_edge("ask_human", "finish")
    g.add_edge("finish", END)
    return g.compile(checkpointer=checkpointer)


# ---------------------------------------------------------------------------
# LangGraph's own conformance suite
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(SAVER_FACTORIES))
def test_langgraph_conformance_base_capabilities(name: str, tmp_path: Any) -> None:
    conformance = pytest.importorskip(
        "langgraph.checkpoint.conformance",
        reason="langgraph-checkpoint-conformance is not installed",
    )

    @conformance.checkpointer_test(name=name)
    async def factory() -> Any:
        # A fresh directory per suite keeps SQLite-backed savers isolated.
        sub = tmp_path / f"run{len(list(tmp_path.iterdir()))}"
        sub.mkdir()
        yield SAVER_FACTORIES[name](sub)

    report = asyncio.run(conformance.validate(factory))
    failures = {
        cap: result.failures
        for cap, result in report.results.items()
        if result.passed is False
    }
    assert report.passed_all_base(), failures


# ---------------------------------------------------------------------------
# Graph-level behaviour
# ---------------------------------------------------------------------------


def test_invoke_round_trip_and_resume_from_saved_state(
    saver: BaseCheckpointSaver,
) -> None:
    app = _counter_graph(saver)
    assert app.invoke({"n": 1, "log": []}, _config("t1")) == {
        "n": 4,
        "log": ["inc", "double"],
    }
    # A second invoke on the same thread starts from the saved state.
    assert app.invoke({"n": 10, "log": []}, _config("t1")) == {
        "n": 22,
        "log": ["inc", "double", "inc", "double"],
    }
    # Other threads are isolated.
    assert app.invoke({"n": 0, "log": []}, _config("t2"))["n"] == 2


def test_ainvoke(saver: BaseCheckpointSaver) -> None:
    app = _counter_graph(saver)
    out = asyncio.run(app.ainvoke({"n": 2, "log": []}, _config("async")))
    assert out["n"] == 6
    assert app.get_state(_config("async")).values["n"] == 6


def test_get_tuple_returns_latest_checkpoint(saver: BaseCheckpointSaver) -> None:
    app = _counter_graph(saver)
    app.invoke({"n": 1, "log": []}, _config("latest"))
    history = list(saver.list(_config("latest")))
    latest = saver.get_tuple(_config("latest"))
    assert latest is not None
    newest_id = max(t.config["configurable"]["checkpoint_id"] for t in history)
    assert latest.config["configurable"]["checkpoint_id"] == newest_id
    assert latest.checkpoint["channel_values"]["n"] == 4
    # list() is newest first.
    ids = [t.config["configurable"]["checkpoint_id"] for t in history]
    assert ids == sorted(ids, reverse=True)
    # limit and before
    assert len(list(saver.list(_config("latest"), limit=2))) == 2
    older = list(saver.list(_config("latest"), before=latest.config))
    assert all(t.config["configurable"]["checkpoint_id"] < newest_id for t in older)
    assert len(older) == len(history) - 1


def test_history_matches_in_memory_saver(saver: BaseCheckpointSaver) -> None:
    ours = _counter_graph(saver)
    ref = _counter_graph(InMemorySaver())
    for app in (ours, ref):
        app.invoke({"n": 3, "log": []}, _config("h"))
    ours_hist = list(ours.get_state_history(_config("h")))
    ref_hist = list(ref.get_state_history(_config("h")))
    assert [s.values for s in ours_hist] == [s.values for s in ref_hist]
    assert [s.next for s in ours_hist] == [s.next for s in ref_hist]
    assert [s.metadata["step"] for s in ours_hist] == [
        s.metadata["step"] for s in ref_hist
    ]
    assert [s.metadata["source"] for s in ours_hist] == [
        s.metadata["source"] for s in ref_hist
    ]


def test_metadata_is_kept_and_filterable(saver: BaseCheckpointSaver) -> None:
    app = _counter_graph(saver)
    config = {"configurable": {"thread_id": "meta"}, "metadata": {"user": "ana"}}
    app.invoke({"n": 1, "log": []}, config)
    history = list(saver.list(_config("meta")))
    assert history
    assert all(t.metadata.get("user") == "ana" for t in history)
    assert {t.metadata["source"] for t in history} >= {"input", "loop"}
    inputs = list(saver.list(_config("meta"), filter={"source": "input"}))
    assert len(inputs) == 1 and inputs[0].metadata["step"] == -1
    assert list(saver.list(_config("meta"), filter={"user": "bob"})) == []


def test_put_writes_are_returned_as_pending_writes(
    saver: BaseCheckpointSaver,
) -> None:
    app = _counter_graph(saver)
    app.invoke({"n": 1, "log": []}, _config("w"))
    latest = saver.get_tuple(_config("w"))
    assert latest is not None
    saver.put_writes(latest.config, [("n", 100), ("log", ["x"])], "task-b")
    saver.put_writes(latest.config, [("n", 50)], "task-a")
    # A repeated regular write for the same (task, idx) is ignored.
    saver.put_writes(latest.config, [("n", 999)], "task-a")
    again = saver.get_tuple(_config("w"))
    assert again is not None
    assert again.pending_writes == [
        ("task-a", "n", 50),
        ("task-b", "n", 100),
        ("task-b", "log", ["x"]),
    ]


def test_failed_node_keeps_successful_writes_pending(
    saver: BaseCheckpointSaver,
) -> None:
    calls = {"flaky": 0}

    class S(TypedDict):
        log: Annotated[List[str], operator.add]

    def steady(state: S) -> dict:
        return {"log": ["steady"]}

    def flaky(state: S) -> dict:
        calls["flaky"] += 1
        if calls["flaky"] == 1:
            raise RuntimeError("boom")
        return {"log": ["flaky"]}

    g = StateGraph(S)
    g.add_node("steady", steady)
    g.add_node("flaky", flaky)
    g.add_edge(START, "steady")
    g.add_edge(START, "flaky")
    app = g.compile(checkpointer=saver)

    with pytest.raises(RuntimeError, match="boom"):
        app.invoke({"log": []}, _config("fail"))
    pending = saver.get_tuple(_config("fail"))
    assert pending is not None
    channels = [c for _, c, _ in pending.pending_writes]
    assert "log" in channels  # steady's successful write was saved
    assert "__error__" in channels

    # Resuming re-runs only the failed node.
    out = app.invoke(None, _config("fail"))
    assert sorted(out["log"]) == ["flaky", "steady"]


def test_human_approval_interrupt_and_resume(saver: BaseCheckpointSaver) -> None:
    app = _approval_graph(saver)
    config = _config("approval")
    first = app.invoke({"request": "refund", "approved": False, "result": ""}, config)
    assert "__interrupt__" in first
    assert first["__interrupt__"][0].value == {
        "question": "Approve?",
        "draft": "draft for refund",
    }
    state = app.get_state(config)
    assert state.next == ("ask_human",)

    out = app.invoke(Command(resume="yes"), config)
    assert out["approved"] is True
    assert out["result"] == "draft for refund (sent)"
    assert app.get_state(config).next == ()


@pytest.mark.skipif(
    sys.version_info < (3, 11),
    reason="LangGraph's interrupt() in async runs needs Python 3.11+ "
    "(contextvars are not passed to asyncio tasks before 3.11)",
)
def test_human_approval_interrupt_and_resume_async(
    saver: BaseCheckpointSaver,
) -> None:
    app = _approval_graph(saver)
    config = _config("approval-async")

    async def run() -> tuple:
        first = await app.ainvoke(
            {"request": "upgrade", "approved": False, "result": ""}, config
        )
        return first, await app.ainvoke(Command(resume="no"), config)

    first, out = asyncio.run(run())
    assert "__interrupt__" in first
    assert out["approved"] is False
    assert out["result"] == "draft for upgrade (rejected)"


def test_interrupt_before_and_resume(saver: BaseCheckpointSaver) -> None:
    g = StateGraph(CountState)
    g.add_node("inc", lambda s: {"n": s["n"] + 1, "log": ["inc"]})
    g.add_node("double", lambda s: {"n": s["n"] * 2, "log": ["double"]})
    g.add_edge(START, "inc")
    g.add_edge("inc", "double")
    g.add_edge("double", END)
    app = g.compile(checkpointer=saver, interrupt_before=["double"])
    app.invoke({"n": 1, "log": []}, _config("ib"))
    assert app.get_state(_config("ib")).next == ("double",)
    app.update_state(_config("ib"), {"n": 5})
    assert app.invoke(None, _config("ib"))["n"] == 10


def test_delete_thread(saver: BaseCheckpointSaver) -> None:
    app = _counter_graph(saver)
    app.invoke({"n": 1, "log": []}, _config("keep"))
    app.invoke({"n": 1, "log": []}, _config("drop"))
    saver.delete_thread("drop")
    assert saver.get_tuple(_config("drop")) is None
    assert list(saver.list(_config("drop"))) == []
    assert saver.get_tuple(_config("keep")) is not None
    threads = {t.config["configurable"]["thread_id"] for t in saver.list(None)}
    assert threads == {"keep"}


# ---------------------------------------------------------------------------
# RustSqliteSaver specifics
# ---------------------------------------------------------------------------


def test_sqlite_saver_survives_a_new_saver_instance(tmp_path: Any) -> None:
    path = str(tmp_path / "persist.db")
    _approval_graph(RustSqliteSaver(path)).invoke(
        {"request": "refund", "approved": False, "result": ""}, _config("p")
    )
    # A new saver on the same file (as after a process restart) can resume.
    app = _approval_graph(RustSqliteSaver(path))
    assert app.get_state(_config("p")).next == ("ask_human",)
    out = app.invoke(Command(resume="yes"), _config("p"))
    assert out["result"] == "draft for refund (sent)"


def test_top_level_import() -> None:
    import fast_langgraph

    assert fast_langgraph.RustSqliteSaver is RustSqliteSaver
    assert fast_langgraph.RustCheckpointSaver is RustCheckpointSaver
    assert issubclass(fast_langgraph.RustSqliteSaver, BaseCheckpointSaver)


def test_readme_checkpointing_example(tmp_path: Any, monkeypatch: Any) -> None:
    """The README's checkpointing snippet runs as written."""
    import re
    from pathlib import Path

    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text()
    section = readme.split("### 2. Fast Checkpointing", 1)[1]
    snippet = re.search(r"```python\n(.*?)```", section, re.S)
    assert snippet is not None
    code = snippet.group(1)
    assert "RustSqliteSaver(" in code and "compile(checkpointer=" in code

    monkeypatch.chdir(tmp_path)
    graph = StateGraph(CountState)
    graph.add_node("inc", lambda s: {"n": s["n"] + 1, "log": ["inc"]})
    graph.add_edge(START, "inc")
    graph.add_edge("inc", END)
    namespace: dict[str, Any] = {"graph": graph}
    exec(code, namespace)
    app = namespace["graph"]
    assert app.invoke({"n": 1, "log": []}, _config("readme"))["n"] == 2
    assert (tmp_path / "state.db").exists()
