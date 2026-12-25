"""LangGraph's Functional API with RustCheckpointSaver, with and without the shim.

``@entrypoint`` and ``@task`` run on the same Pregel loop as ``StateGraph``, but
through ``PUSH`` tasks and other channels, so each workflow runs unpatched and
with ``patch_langgraph()`` and must give the same output.
"""

import operator
import sys
from collections.abc import Callable, Iterator
from typing import Any, Optional

import pytest

pytest.importorskip("langgraph.func")

import langgraph.pregel._algo as algo  # noqa: E402
import langgraph.pregel._loop as loop  # noqa: E402
from langgraph.checkpoint.base import BaseCheckpointSaver  # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from langgraph.func import entrypoint, task  # noqa: E402
from langgraph.types import Command, interrupt  # noqa: E402

from fast_langgraph import shim  # noqa: E402
from fast_langgraph.checkpoint_wrapper import RustCheckpointSaver  # noqa: E402

PATCHED = pytest.param(
    "patched",
    marks=pytest.mark.xfail(
        raises=ImportError,
        strict=False,
        reason="the shim's apply_writes cannot import task_path_str on LangGraph 1.x (#14)",
    ),
)


@pytest.fixture(params=["unpatched", PATCHED])
def apply_writes_calls(
    request: Any, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Optional[list]]:
    """Run the test unpatched (None) or patched (the shim's calls so far)."""
    if request.param == "unpatched":
        yield None
        return

    calls: list = []
    try:
        shim.patch_langgraph(verbose=False)
        accelerated = algo.apply_writes

        def spy(*args: Any, **kwargs: Any) -> Any:
            calls.append(args)
            return accelerated(*args, **kwargs)

        # The loop imported apply_writes by name before the patch, so point it at
        # the patched function; otherwise the shim would never run here.
        monkeypatch.setattr(loop, "apply_writes", spy)
        yield calls
    finally:
        shim.unpatch_langgraph(verbose=False)


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def _totals_workflow(checkpointer: BaseCheckpointSaver) -> Any:
    @task
    def double(n: int) -> int:
        return n * 2

    @task
    def add(a: int, b: int) -> int:
        return a + b

    @entrypoint(checkpointer=checkpointer)
    def workflow(n: int, *, previous: Optional[dict] = None) -> dict:
        total = previous["total"] if previous else 0
        doubled = double(n).result()
        return {"previous": previous, "total": add(total, doubled).result()}

    return workflow


def test_second_run_sees_previous(apply_writes_calls: Optional[list]) -> None:
    app = _totals_workflow(RustCheckpointSaver())

    first = app.invoke(3, _config("t1"))
    assert first == {"previous": None, "total": 6}
    assert app.invoke(5, _config("t1")) == {"previous": first, "total": 16}
    # Other threads start without a previous value.
    assert app.invoke(1, _config("t2")) == {"previous": None, "total": 2}

    if apply_writes_calls is not None:
        assert apply_writes_calls


def test_history_matches_in_memory_saver(apply_writes_calls: Optional[list]) -> None:
    ours = _totals_workflow(RustCheckpointSaver())
    ref = _totals_workflow(InMemorySaver())
    for app in (ours, ref):
        app.invoke(3, _config("h"))
        app.invoke(5, _config("h"))

    def summary(app: Any) -> list:
        return [
            (s.values, s.next, s.metadata["source"], s.metadata["step"])
            for s in app.get_state_history(_config("h"))
        ]

    assert summary(ours) == summary(ref)


def test_interrupt_inside_a_task_and_resume(apply_writes_calls: Optional[list]) -> None:
    calls = {"draft": 0, "ask_human": 0}

    @task
    def draft(request: str) -> str:
        calls["draft"] += 1
        return f"draft for {request}"

    @task
    def ask_human(text: str) -> bool:
        calls["ask_human"] += 1
        return interrupt({"question": "Approve?", "draft": text}) == "yes"

    @entrypoint(checkpointer=RustCheckpointSaver())
    def workflow(request: str) -> str:
        text = draft(request).result()
        return f"{text} ({'sent' if ask_human(text).result() else 'rejected'})"

    config = _config("approval")
    first = workflow.invoke("refund", config)
    assert [i.value for i in first["__interrupt__"]] == [
        {"question": "Approve?", "draft": "draft for refund"}
    ]
    assert workflow.get_state(config).next == ("workflow",)

    assert workflow.invoke(Command(resume="yes"), config) == "draft for refund (sent)"
    assert workflow.get_state(config).next == ()
    # The finished task's result came from the checkpoint; only the interrupted one ran again.
    assert calls == {"draft": 1, "ask_human": 2}
