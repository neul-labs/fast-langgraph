"""
LangChain BaseCache adapter for Fast LangGraph's Rust LLM caches.

Allows using ``RustLLMCache`` (in-memory LRU) or ``RustSQLiteLLMCache``
(persistent SQLite with optional TTL) with LangChain's global cache API::

    from langchain_core.globals import set_llm_cache
    from fast_langgraph import RustLLMCache
    from fast_langgraph.langchain_cache import RustLangChainCache

    set_llm_cache(RustLangChainCache(RustLLMCache(max_size=1000)))
"""

from typing import Any, Dict, List, Optional, Sequence

try:
    from langchain_core.caches import BaseCache as _BaseCache

    _LANGCHAIN_CORE_AVAILABLE = True
except ImportError:
    _BaseCache = object
    _LANGCHAIN_CORE_AVAILABLE = False

_KEY_SEPARATOR = "\0"


class RustLangChainCache(_BaseCache):  # type: ignore[misc]
    """LangChain ``BaseCache`` adapter backed by ``RustLLMCache`` or ``RustSQLiteLLMCache``.

    Args:
        backend: A ``RustLLMCache`` or ``RustSQLiteLLMCache`` instance (or any
            compatible backend exposing ``get``, ``put``, and ``clear``). If
            omitted, a default ``RustLLMCache()`` instance is created.

    Raises:
        ImportError: If ``langchain-core`` is not installed, or if ``backend``
            is ``None`` and the Rust extension is not available.
    """

    def __init__(self, backend: Optional[Any] = None) -> None:
        if not _LANGCHAIN_CORE_AVAILABLE:
            raise ImportError(
                "langchain-core is required to use RustLangChainCache. "
                "Install it with: pip install langchain-core"
            )

        if backend is None:
            from . import RustLLMCache

            backend = RustLLMCache()

        self.backend = backend

    @staticmethod
    def _make_key(prompt: str, llm_string: str) -> str:
        """Build a collision-free cache key from ``prompt`` and ``llm_string``."""
        return prompt + _KEY_SEPARATOR + llm_string

    def lookup(self, prompt: str, llm_string: str) -> Optional[List[Any]]:
        """Look up cached generations for ``(prompt, llm_string)``.

        Returns:
            The stored ``list[Generation]`` on a cache hit, or ``None`` on a miss.
        """
        result = self.backend.get(self._make_key(prompt, llm_string))
        if result is None:
            return None
        return list(result)

    def update(self, prompt: str, llm_string: str, return_val: Sequence[Any]) -> None:
        """Store generations for ``(prompt, llm_string)`` in the backing Rust cache."""
        self.backend.put(self._make_key(prompt, llm_string), list(return_val))

    def clear(self, **kwargs: Any) -> None:
        """Clear all entries from the backing Rust cache."""
        self.backend.clear()

    def stats(self) -> Dict[str, int]:
        """Return cache statistics from the backing Rust cache."""
        return dict(self.backend.stats())


__all__ = ["RustLangChainCache"]
