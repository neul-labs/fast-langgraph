"""Optional OpenTelemetry integration for the profiling context managers."""

import subprocess
import sys
from pathlib import Path

import pytest

from fast_langgraph.profiler import GraphProfiler


def test_profiling_without_opentelemetry() -> None:
    """Keep profiling usable without OpenTelemetry even in all-extras CI."""
    script = """
import sys
sys.modules["opentelemetry"] = None

from fast_langgraph.profiler import GraphProfiler

profiler = GraphProfiler()
with profiler.profile_run():
    with profiler.node_profiler.profile_node("retrieve"):
        pass

summary = profiler.get_summary()
assert summary["total_runs"] == 1
assert summary["node_stats"]["retrieve"]["count"] == 1
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


@pytest.fixture
def tracing():
    pytest.importorskip("opentelemetry.sdk.trace")
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )
    from opentelemetry.sdk.trace.sampling import ALWAYS_ON

    exporter = InMemorySpanExporter()
    provider = TracerProvider(sampler=ALWAYS_ON)
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    try:
        yield GraphProfiler(tracer=provider.get_tracer(__name__)), exporter
    finally:
        provider.shutdown()


def test_node_spans_share_the_run_parent(tracing):
    profiler, exporter = tracing
    with profiler.profile_run():
        for name in ("retrieve", "answer"):
            with profiler.node_profiler.profile_node(name):
                pass

    first, second, run = exporter.get_finished_spans()
    assert run.name == "langgraph.run"
    for node, name in ((first, "retrieve"), (second, "answer")):
        assert node.name == "langgraph.node"
        assert node.parent == run.context
        assert node.attributes["langgraph.node.name"] == name
    assert profiler.get_summary()["total_runs"] == 1


def test_failure_closes_spans_and_preserves_profiling(tracing):
    from opentelemetry import trace

    profiler, exporter = tracing
    previous = trace.get_current_span()
    with pytest.raises(ValueError, match="bad input"), profiler.profile_run():
        with profiler.node_profiler.profile_node("parse"):
            raise ValueError("bad input")

    node, run = exporter.get_finished_spans()
    assert node.status.status_code == trace.StatusCode.ERROR
    assert run.status.status_code == trace.StatusCode.ERROR
    assert trace.get_current_span() is previous
    summary = profiler.get_summary()
    assert summary["total_runs"] == 1
    assert summary["node_stats"]["parse"]["errors"] == 1
