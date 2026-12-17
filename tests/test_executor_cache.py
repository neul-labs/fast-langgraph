
import threading
from concurrent.futures import ThreadPoolExecutor as TestThreadPoolExecutor

import pytest

from fast_langgraph.executor_cache import (
    _executor_cache,
    clear_executor_cache,
    get_cached_executor,
    patch_langchain_executor,
    shutdown_executor_cache,
    unpatch_langchain_executor,
)


@pytest.fixture(autouse=True)
def clean_executor_cache():
    clear_executor_cache()
    yield
    clear_executor_cache()


def test_same_key_reuses_executor():
    first = get_cached_executor(4, "test-")
    second = get_cached_executor(4, "test-")

    assert first is second


def test_different_keys_create_different_executors():
    first = get_cached_executor(4, "first-")
    second = get_cached_executor(4, "second-")

    assert first is not second


def test_shutdown_executor_is_replaced():
    first = get_cached_executor(4, "test-")
    first.shutdown(wait=True)

    second = get_cached_executor(4, "test-")

    assert second is not first
    assert not second._shutdown


def test_shutdown_executor_cache_clears_cache():
    get_cached_executor(4, "test-")

    shutdown_executor_cache()

    assert len(_executor_cache._cache) == 0


def test_clear_executor_cache_clears_cache():
    get_cached_executor(4, "test-")

    clear_executor_cache()

    assert len(_executor_cache._cache) == 0


def test_concurrent_calls_reuse_one_executor():
    worker_count = 10
    barrier = threading.Barrier(worker_count)

    def get_executor():
        barrier.wait()
        return get_cached_executor(4, "concurrent-")

    with TestThreadPoolExecutor(max_workers=worker_count) as pool:
        executors = list(pool.map(lambda _: get_executor(), range(worker_count)))

    assert all(executor is executors[0] for executor in executors)


def test_patch_and_unpatch_restore_langchain_executor():
    pytest.importorskip("langchain_core")
    from langchain_core.runnables import config

    original = config.get_executor_for_config

    try:
        assert patch_langchain_executor() is True
        assert config.get_executor_for_config is not original

        unpatch_langchain_executor()

        assert config.get_executor_for_config is original
    finally:
        unpatch_langchain_executor()
