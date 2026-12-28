"""Tests for enable_all_optimizations silence and single executor patching."""

from collections.abc import Iterator
from typing import Any

import pytest

from fast_langgraph import executor_cache, shim
from fast_langgraph.optimizations import enable_all_optimizations


@pytest.fixture(autouse=True)
def _restore_patch_state() -> Iterator[None]:
    """Reset shim and LangChain executor patches between tests."""
    lc_config: Any = None
    original_get_executor: Any = None
    try:
        from langchain_core.runnables import config as _lc_config

        lc_config = _lc_config
        original_get_executor = getattr(lc_config, "get_executor_for_config", None)
    except ImportError:
        pass

    prev_executor_patched = shim._executor_cache_patched
    shim.unpatch_langgraph(verbose=False)
    shim._executor_cache_patched = False

    yield

    shim.unpatch_langgraph(verbose=False)
    shim._executor_cache_patched = prev_executor_patched
    if lc_config is not None and original_get_executor is not None:
        lc_config.get_executor_for_config = original_get_executor


def test_enable_all_optimizations_silent_when_verbose_false(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """enable_all_optimizations(verbose=False) must print nothing."""
    enable_all_optimizations(verbose=False)
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_enable_all_optimizations_patches_executor_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """enable_all_optimizations must replace get_executor_for_config exactly once."""
    lc_config = pytest.importorskip("langchain_core.runnables.config")
    original_func = lc_config.get_executor_for_config

    call_count = 0
    real_patch = executor_cache.patch_langchain_executor

    def counting_patch(*args: Any, **kwargs: Any) -> bool:
        nonlocal call_count
        call_count += 1
        return real_patch(*args, **kwargs)

    monkeypatch.setattr(executor_cache, "patch_langchain_executor", counting_patch)

    results = enable_all_optimizations(verbose=False)

    assert call_count == 1
    assert results["executor_cache"] is True
    assert lc_config.get_executor_for_config is not original_func
    assert (
        lc_config.get_executor_for_config.__name__ == "get_executor_for_config_cached"
    )

    # A second call should not patch the executor again.
    second_results = enable_all_optimizations(verbose=False)
    assert call_count == 1
    assert second_results["executor_cache"] is True


def test_patch_langchain_executor_silent_by_default(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """patch_langchain_executor() defaults to verbose=False and prints when verbose=True."""
    pytest.importorskip("langchain_core.runnables.config")

    assert executor_cache.patch_langchain_executor() is True
    assert capsys.readouterr().out == ""

    assert executor_cache.patch_langchain_executor(verbose=True) is True
    assert "Patched LangChain executor" in capsys.readouterr().out



def test_unpatch_restores_original_executor_after_repeated_patching() -> None:
    """Unpatching after two patch calls restores the exact original function."""
    lc_config = pytest.importorskip("langchain_core.runnables.config")
    original_func = lc_config.get_executor_for_config

    shim.patch_langgraph(verbose=False)
    patched_func = lc_config.get_executor_for_config

    assert patched_func is not original_func

    # Patching a second time must not replace the saved original function.
    shim.patch_langgraph(verbose=False)
    assert lc_config.get_executor_for_config is patched_func

    # One unpatch must restore the exact original function object.
    assert shim.unpatch_langgraph(verbose=False) is True
    assert lc_config.get_executor_for_config is original_func

    # The shim must report that executor caching is no longer patched.
    assert shim.get_patch_status()["automatic"]["executor_cache"] is False
