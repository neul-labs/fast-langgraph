"""Cached executors must carry the caller's context into worker threads."""

from contextvars import ContextVar

from fast_langgraph.executor_cache import (
    CachedExecutorContext,
    clear_executor_cache,
    get_cached_executor,
)

current_request: ContextVar[str] = ContextVar("current_request", default="unset")


def read_request(_: object = None) -> str:
    return current_request.get()


def test_submit_runs_in_the_submitters_context() -> None:
    clear_executor_cache()
    token = current_request.set("first")
    try:
        with CachedExecutorContext() as pool:
            assert pool.submit(read_request).result() == "first"
    finally:
        current_request.reset(token)

    # The same cached executor picks up the context of the next caller.
    token = current_request.set("second")
    try:
        with CachedExecutorContext() as pool:
            assert pool.submit(read_request).result() == "second"
    finally:
        current_request.reset(token)


def test_map_runs_in_the_callers_context() -> None:
    clear_executor_cache()
    token = current_request.set("mapped")
    try:
        results = list(get_cached_executor(4).map(read_request, range(8)))
    finally:
        current_request.reset(token)

    assert results == ["mapped"] * 8


def test_task_changes_do_not_leak_back_to_the_caller() -> None:
    clear_executor_cache()

    def overwrite() -> str:
        current_request.set("changed in worker")
        return current_request.get()

    token = current_request.set("caller")
    try:
        assert get_cached_executor().submit(overwrite).result() == "changed in worker"
        assert current_request.get() == "caller"
    finally:
        current_request.reset(token)
