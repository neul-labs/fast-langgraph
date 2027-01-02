"""
Python wrapper for the Rust cached decorator to provide Pythonic interface.
"""

import inspect
import pickle
from functools import update_wrapper
from types import MethodType
from typing import Any, Callable, Optional, TypeVar

from .fast_langgraph import RustFunctionCache

F = TypeVar("F", bound=Callable[..., Any])


class _CachedWrapper:
    """Internal type for the cached decorator wrapper to satisfy mypy."""

    # Set by functools.update_wrapper in __init__.
    __wrapped__: Callable[..., Any]
    __name__: str

    def __init__(self, func: Callable[..., Any], cache: RustFunctionCache) -> None:
        self._cache = cache
        update_wrapper(self, func)

    def __repr__(self) -> str:
        return f"<cached wrapper for {self.__name__}>"

    def __get__(self, instance: Any, owner: Optional[type] = None) -> Any:
        """Bind to an instance, so that a method can be cached.

        The instance becomes the first argument and thus part of the cache key.
        """
        if instance is None:
            return self
        return MethodType(self, instance)

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        cache_kwargs = kwargs if kwargs else None

        if self._cache.contains(args, cache_kwargs):
            return self._cache.get(args, cache_kwargs)

        # Record the miss: contains() does not update the statistics.
        self._cache.get(args, cache_kwargs)
        before = pickle.dumps((args, kwargs))
        result = self.__wrapped__(*args, **kwargs)
        # put() computes the key again. If the call changed an argument, such as the
        # instance of a method, that would be the key of a different call, and a later
        # hit would skip the change. Such results are not cached.
        if pickle.dumps((args, kwargs)) == before:
            self._cache.put(args, result, cache_kwargs)
        return result

    def cache_stats(self) -> Any:
        return self._cache.stats()

    def cache_clear(self) -> None:
        self._cache.clear()

    def cache_contains(self, *args: Any, **kwargs: Any) -> bool:
        return self._cache.contains(args, kwargs if kwargs else None)  # type: ignore[no-any-return]

    def cache_invalidate(self, *args: Any, **kwargs: Any) -> bool:
        return self._cache.invalidate(args, kwargs if kwargs else None)  # type: ignore[no-any-return]


class _AsyncCachedWrapper(_CachedWrapper):
    """Wrapper for ``async def`` functions: caches the awaited result."""

    async def __call__(self, *args: Any, **kwargs: Any) -> Any:
        cache_kwargs = kwargs if kwargs else None

        if self._cache.contains(args, cache_kwargs):
            return self._cache.get(args, cache_kwargs)

        # Record the miss: contains() does not update the statistics.
        self._cache.get(args, cache_kwargs)
        before = pickle.dumps((args, kwargs))
        result = await self.__wrapped__(*args, **kwargs)
        # Same rule as for a sync call: a result is not cached if the call changed
        # an argument, such as the instance of a method.
        if pickle.dumps((args, kwargs)) == before:
            self._cache.put(args, result, cache_kwargs)
        return result


def cached(func: Optional[Callable[..., Any]] = None, *, max_size: int = 1000) -> Any:
    """
    Decorator to cache function results using Rust-based caching.

    For an ``async def`` function the awaited result is cached.

    Usage:
        @cached
        def expensive_function(x, y):
            return x + y

        @cached(max_size=100)
        def another_function(x):
            return x * 2

    Args:
        func: The function to cache (when used without parameters)
        max_size: Maximum cache size (default: 1000)

    Returns:
        Decorated function with caching enabled
    """

    def decorator(f: Callable[..., Any]) -> _CachedWrapper:
        cache = RustFunctionCache(max_size=max_size)
        if inspect.iscoroutinefunction(f):
            return _AsyncCachedWrapper(f, cache)
        return _CachedWrapper(f, cache)

    # Support both @cached and @cached(max_size=100)
    if func is None:
        # Called with parameters: @cached(max_size=100)
        return decorator
    else:
        # Called without parameters: @cached
        return decorator(func)


__all__ = ["cached"]
