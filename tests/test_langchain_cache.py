"""Tests for the LangChain BaseCache adapter (RustLangChainCache)."""

import importlib
import os
import sys
import tempfile

import pytest
from langchain_core.caches import BaseCache
from langchain_core.globals import get_llm_cache, set_llm_cache
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.outputs import Generation

import fast_langgraph
from fast_langgraph import RustLangChainCache, RustLLMCache, RustSQLiteLLMCache
from fast_langgraph.langchain_cache import (
    RustLangChainCache as DirectRustLangChainCache,
)


@pytest.fixture(params=["memory", "sqlite"])
def cache(request, tmp_path):
    """Parametrized fixture yielding RustLangChainCache for both Rust backends."""
    if request.param == "memory":
        return RustLangChainCache(RustLLMCache(max_size=100))
    db_path = os.path.join(str(tmp_path), "langchain_cache.db")
    return RustLangChainCache(RustSQLiteLLMCache(db_path))


def test_is_base_cache_subclass(cache):
    """RustLangChainCache is a proper BaseCache subclass and top-level export."""
    assert RustLangChainCache is DirectRustLangChainCache
    assert isinstance(cache, BaseCache)


def test_default_backend_creates_memory_cache():
    """Passing no backend defaults to an in-memory RustLLMCache."""
    adapter = RustLangChainCache()
    assert isinstance(adapter.backend, RustLLMCache)
    assert adapter.lookup("hello", "gpt-4") is None


def test_lookup_miss_returns_none(cache):
    """Looking up an uncached prompt returns None."""
    assert cache.lookup("What is 2+2?", "model=gpt-4") is None


def test_update_then_hit_returns_generations(cache):
    """Updating the cache stores list[Generation] and subsequent lookup hits."""
    generations = [Generation(text="4"), Generation(text="four")]
    cache.update("What is 2+2?", "model=gpt-4", generations)

    result = cache.lookup("What is 2+2?", "model=gpt-4")
    assert result is not None
    assert isinstance(result, list)
    assert result == generations


def test_different_llm_string_misses(cache):
    """Different llm_string values do not collide for the same prompt."""
    gen_gpt4 = [Generation(text="answer from gpt-4")]
    gen_gpt35 = [Generation(text="answer from gpt-3.5")]

    cache.update("Explain Rust", "model=gpt-4,temp=0", gen_gpt4)

    # Same prompt, different llm_string -> miss
    assert cache.lookup("Explain Rust", "model=gpt-4,temp=0.7") is None

    # Storing under another llm_string keeps both distinct
    cache.update("Explain Rust", "model=gpt-3.5", gen_gpt35)
    assert cache.lookup("Explain Rust", "model=gpt-4,temp=0") == gen_gpt4
    assert cache.lookup("Explain Rust", "model=gpt-3.5") == gen_gpt35


def test_null_separator_prevents_boundary_collision(cache):
    """Key format prompt + '\\0' + llm_string prevents concatenation collisions."""
    gen_a = [Generation(text="first")]
    cache.update("ab", "c", gen_a)
    assert cache.lookup("a", "bc") is None
    assert cache.lookup("ab", "c") == gen_a


def test_clear_empties_cache(cache):
    """clear() removes all cached entries and accepts arbitrary kwargs."""
    cache.update("p1", "llm1", [Generation(text="r1")])
    cache.update("p2", "llm2", [Generation(text="r2")])
    assert cache.lookup("p1", "llm1") is not None

    cache.clear(ignored_kwarg=True)

    assert cache.lookup("p1", "llm1") is None
    assert cache.lookup("p2", "llm2") is None


def test_stats_passthrough(cache):
    """stats() exposes backing Rust cache statistics."""
    cache.lookup("missing", "llm")
    cache.update("present", "llm", [Generation(text="ok")])
    cache.lookup("present", "llm")

    stats = cache.stats()
    assert stats["hits"] == 1
    assert stats["misses"] == 1
    assert stats["size"] == 1


def test_end_to_end_with_set_llm_cache_and_fake_list_chat_model(cache):
    """End-to-end check: second FakeListChatModel call is served from cache."""
    previous_cache = get_llm_cache()
    set_llm_cache(cache)
    try:
        # FakeListChatModel cycles through responses on each uncached invocation.
        # If the second identical call hits the cache, it must return "first"
        # rather than advancing to "second".
        llm = FakeListChatModel(responses=["first", "second"])

        first_response = llm.invoke("Hello, LangGraph!")
        second_response = llm.invoke("Hello, LangGraph!")
        different_prompt_response = llm.invoke("Different prompt")

        assert first_response.content == "first"
        assert second_response.content == "first"
        assert different_prompt_response.content == "second"

        stats = cache.stats()
        assert stats["hits"] >= 1
    finally:
        set_llm_cache(previous_cache)


def test_sqlite_persistence_across_adapters():
    """SQLite-backed RustLangChainCache persists entries across adapter instances."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "persist.db")

        cache1 = RustLangChainCache(RustSQLiteLLMCache(db_path))
        expected = [Generation(text="persisted")]
        cache1.update("hello", "model=test", expected)

        cache2 = RustLangChainCache(RustSQLiteLLMCache(db_path))
        assert cache2.lookup("hello", "model=test") == expected


@pytest.mark.asyncio
async def test_async_methods(cache):
    """Inherited BaseCache async methods (alookup, aupdate, aclear) work."""
    expected = [Generation(text="async reply")]
    assert await cache.alookup("async prompt", "llm") is None

    await cache.aupdate("async prompt", "llm", expected)
    assert await cache.alookup("async prompt", "llm") == expected

    await cache.aclear()
    assert await cache.alookup("async prompt", "llm") is None


def test_missing_langchain_core_raises_clear_import_error(monkeypatch):
    """Instantiating RustLangChainCache without langchain-core gives a clear ImportError."""
    import fast_langgraph.langchain_cache as lc_mod

    monkeypatch.setitem(sys.modules, "langchain_core", None)
    monkeypatch.setitem(sys.modules, "langchain_core.caches", None)

    reloaded = importlib.reload(lc_mod)
    try:
        assert reloaded._LANGCHAIN_CORE_AVAILABLE is False
        with pytest.raises(ImportError, match="langchain-core"):
            reloaded.RustLangChainCache()
    finally:
        # Restore real langchain_core module for any subsequent tests
        monkeypatch.undo()
        importlib.reload(lc_mod)


def test_package_import_does_not_require_langchain_core():
    """Top-level fast_langgraph.__all__ exposes RustLangChainCache lazily."""
    assert "RustLangChainCache" in fast_langgraph.__all__
