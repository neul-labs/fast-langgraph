
"""
Thread pool executor caching for Fast LangGraph.

This module provides a cached executor pool that eliminates the overhead
of creating and destroying thread pools for each graph invocation.
"""

import atexit
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, Optional, Tuple

_original_get_executor: Optional[Callable[..., Any]] = None
_patched_lc_config: Any = None
_patched_get_executor: Any = None
_langchain_patch_lock = threading.RLock()


class ExecutorCache:
    """Cached thread pool executors for graph execution."""

    def __init__(self) -> None:
        self._cache: Dict[Tuple[int, str], ThreadPoolExecutor] = {}
        self._lock = threading.RLock()
        self._max_workers_default = 16
        atexit.register(self.shutdown_all)

    def get_executor(
        self, max_workers: Optional[int] = None, thread_name_prefix: str = "langgraph-"
    ) -> ThreadPoolExecutor:
        """Get or create a cached executor."""
        if max_workers is None:
            max_workers = self._max_workers_default

        cache_key = (max_workers, thread_name_prefix)

        with self._lock:
            if cache_key in self._cache:
                executor = self._cache[cache_key]
                if not executor._shutdown:
                    return executor
                del self._cache[cache_key]

            executor = ThreadPoolExecutor(
                max_workers=max_workers,
                thread_name_prefix=thread_name_prefix,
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
                    pass
            self._cache.clear()

    def clear_cache(self) -> None:
        """Clear the cache and shutdown all executors."""
        self.shutdown_all(wait=False)


_executor_cache = ExecutorCache()


def get_cached_executor(
    max_workers: Optional[int] = None,
    thread_name_prefix: str = "langgraph-",
) -> ThreadPoolExecutor:
    """Get a cached thread pool executor."""
    return _executor_cache.get_executor(max_workers, thread_name_prefix)


def shutdown_executor_cache(wait: bool = True) -> None:
    """Shutdown all cached executors."""
    _executor_cache.shutdown_all(wait)


def clear_executor_cache() -> None:
    """Clear the executor cache."""
    _executor_cache.clear_cache()


class CachedExecutorContext:
    """Context manager for using cached executors."""

    def __init__(self, max_workers: Optional[int] = None) -> None:
        self.max_workers = max_workers
        self.executor: Optional[ThreadPoolExecutor] = None

    def __enter__(self) -> ThreadPoolExecutor:
        self.executor = get_cached_executor(self.max_workers)
        return self.executor

    def __exit__(self, *args: Any) -> None:
        # Cached executors are intentionally not shut down here.
        pass


def patch_langchain_executor() -> bool:
    """Patch LangChain's executor creation to use cached executors."""
    global _original_get_executor
    global _patched_lc_config
    global _patched_get_executor

    with _langchain_patch_lock:
        try:
            from langchain_core.runnables import config as lc_config

            if _patched_get_executor is not None:
                if lc_config.get_executor_for_config is _patched_get_executor:
                    return True

            original = getattr(lc_config, "get_executor_for_config", None)

            if original is None:
                print(
                    "Warning: Could not find get_executor_for_config "
                    "in langchain_core"
                )
                return False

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

            _original_get_executor = original
            _patched_lc_config = lc_config
            _patched_get_executor = get_executor_for_config_cached

            lc_config.get_executor_for_config = get_executor_for_config_cached  # type: ignore[assignment]

            print("Patched LangChain executor to use caching")
            return True

        except ImportError:
            print(
                "Warning: langchain_core not available, "
                "executor caching disabled"
            )
            return False
        except Exception as exc:
            print(f"Error patching executor: {exc}")
            return False


def unpatch_langchain_executor() -> None:
    """Restore original LangChain executor creation."""
    global _original_get_executor
    global _patched_lc_config
    global _patched_get_executor

    with _langchain_patch_lock:
        if _original_get_executor is None or _patched_lc_config is None:
            return

        if (
            _patched_lc_config.get_executor_for_config
            is _patched_get_executor
        ):
            _patched_lc_config.get_executor_for_config = _original_get_executor

        _original_get_executor = None
        _patched_lc_config = None
        _patched_get_executor = None
