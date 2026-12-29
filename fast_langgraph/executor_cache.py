"""
Thread pool executor caching for Fast LangGraph.

This module provides a cached executor pool that eliminates the overhead
of creating and destroying thread pools for each graph invocation.

Key optimization: Reuse ThreadPoolExecutor instances across invocations
instead of creating new ones each time.
"""

import atexit
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import copy_context
from functools import partial
from typing import Any, Callable, Dict, Optional, Tuple, TypeVar

T = TypeVar("T")
_original_get_executor: Optional[Callable[..., Any]] = None
_patched_lc_config: Any = None
_patched_get_executor: Any = None
_langchain_patch_lock = threading.RLock()


class ContextThreadPoolExecutor(ThreadPoolExecutor):
    """
    ThreadPoolExecutor that runs each task in a copy of the submitter's context.

    LangChain's own executor does the same, and LangGraph relies on it: the
    current runnable config lives in a context variable, so ``interrupt()``,
    ``get_config()`` and friends only work in worker threads if the context is
    carried over. ``map`` goes through ``submit``, so it is covered too.
    """

    def submit(  # type: ignore[override]
        self, fn: Callable[..., T], /, *args: Any, **kwargs: Any
    ) -> "Future[T]":
        return super().submit(partial(copy_context().run, fn, *args, **kwargs))


class ExecutorCache:
    """
    Cached thread pool executors for graph execution.

    This cache eliminates the overhead of creating/destroying thread pools
    for each invocation, which was identified as the #1 bottleneck (58% of time).
    """

    def __init__(self) -> None:
        self._cache: Dict[Tuple[int, str], ThreadPoolExecutor] = {}
        self._lock = threading.RLock()
        self._max_workers_default = 16

        # Register cleanup on exit
        atexit.register(self.shutdown_all)

    def get_executor(
        self, max_workers: Optional[int] = None, thread_name_prefix: str = "langgraph-"
    ) -> ThreadPoolExecutor:
        """
        Get or create a cached executor.

        Args:
            max_workers: Maximum number of worker threads
            thread_name_prefix: Prefix for thread names

        Returns:
            Cached or new ThreadPoolExecutor
        """
        if max_workers is None:
            max_workers = self._max_workers_default

        cache_key = (max_workers, thread_name_prefix)

        with self._lock:
            # Return existing executor if available
            if cache_key in self._cache:
                executor = self._cache[cache_key]
                # Check if executor is still alive
                if not executor._shutdown:
                    return executor
                else:
                    # Remove dead executor
                    del self._cache[cache_key]

            # Create new executor
            executor = ContextThreadPoolExecutor(
                max_workers=max_workers, thread_name_prefix=thread_name_prefix
            )
            self._cache[cache_key] = executor
            return executor

    def shutdown_all(self, wait: bool = True) -> None:
        """Shutdown all cached executors."""
        with self._lock:
            for executor in self._cache.values():
                try:
                    executor.shutdown(wait=wait)
                except Exception:
                    pass  # Ignore errors during shutdown
            self._cache.clear()

    def clear_cache(self) -> None:
        """Clear the cache and shutdown all executors."""
        self.shutdown_all(wait=False)


# Global executor cache instance
_executor_cache = ExecutorCache()


def get_cached_executor(
    max_workers: Optional[int] = None, thread_name_prefix: str = "langgraph-"
) -> ThreadPoolExecutor:
    """
    Get a cached thread pool executor.

    This is the main entry point for getting executors. It returns
    a cached executor instead of creating a new one each time.

    Args:
        max_workers: Maximum number of worker threads (default: 16)
        thread_name_prefix: Prefix for thread names

    Returns:
        ThreadPoolExecutor instance (cached or new)
    """
    return _executor_cache.get_executor(max_workers, thread_name_prefix)


def shutdown_executor_cache(wait: bool = True) -> None:
    """
    Shutdown all cached executors.

    Call this at application shutdown to cleanly terminate all threads.

    Args:
        wait: If True, wait for all tasks to complete
    """
    _executor_cache.shutdown_all(wait)


def clear_executor_cache() -> None:
    """Clear the executor cache (mainly for testing)."""
    _executor_cache.clear_cache()


# Context manager for scoped executor usage
class CachedExecutorContext:
    """
    Context manager for using cached executors.

    Unlike the default LangChain approach, this DOES NOT shutdown
    the executor on exit, allowing it to be reused.
    """

    def __init__(self, max_workers: Optional[int] = None) -> None:
        self.max_workers = max_workers
        self.executor: Optional[ThreadPoolExecutor] = None

    def __enter__(self) -> ThreadPoolExecutor:
        self.executor = get_cached_executor(self.max_workers)
        return self.executor

    def __exit__(self, *args: Any) -> None:
        # DO NOT shutdown - that's the whole point of caching!
        # The executor will be reused for the next invocation
        pass


def patch_langchain_executor(verbose: bool = False) -> bool:
    """
    Patch LangChain's executor creation to use cached executors.

    Executors are created once per max_workers value and reused.

    Args:
        verbose: If True, print status messages (default: False)
    """
    global _original_get_executor, _patched_lc_config, _patched_get_executor

    try:
        from langchain_core.runnables import config as lc_config

        with _langchain_patch_lock:
            current_executor = getattr(lc_config, "get_executor_for_config", None)

            if current_executor is None:
                if verbose:
                    print(
                        "⚠ Warning: Could not find get_executor_for_config in langchain_core"
                    )
                return False

            if (
                _original_get_executor is not None
                and lc_config is _patched_lc_config
                and current_executor is _patched_get_executor
            ):
                if verbose:
                    print("✓ Patched LangChain executor to use caching")
                return True

            if _original_get_executor is None:
                _original_get_executor = current_executor
                _patched_lc_config = lc_config

            def get_executor_for_config_cached(
                config: Optional[Dict[str, Any]] = None,
                *args: Any,
                **kwargs: Any,
            ) -> CachedExecutorContext:
                """Cached version of get_executor_for_config."""
                max_workers: Optional[int] = None

                if config and isinstance(config, dict):
                    max_workers = config.get("max_concurrency")

                return CachedExecutorContext(max_workers)

            _patched_get_executor = get_executor_for_config_cached
            lc_config.get_executor_for_config = _patched_get_executor

            if verbose:
                print("✓ Patched LangChain executor to use caching")

            return True

    except ImportError:
        if verbose:
            print("⚠ Warning: langchain_core not available, executor caching disabled")
        return False

    except Exception as e:
        if verbose:
            print(f"✗ Error patching executor: {e}")
        return False


def unpatch_langchain_executor() -> bool:
    """Restore the original LangChain executor creation."""
    global _original_get_executor, _patched_lc_config, _patched_get_executor

    with _langchain_patch_lock:
        if (
            _original_get_executor is None
            or _patched_lc_config is None
            or _patched_get_executor is None
        ):
            return False

        restored = False

        if (
            getattr(_patched_lc_config, "get_executor_for_config", None)
            is _patched_get_executor
        ):
            _patched_lc_config.get_executor_for_config = _original_get_executor
            restored = True

        _original_get_executor = None
        _patched_lc_config = None
        _patched_get_executor = None

        return restored
