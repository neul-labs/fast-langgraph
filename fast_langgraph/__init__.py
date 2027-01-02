"""
Fast LangGraph - High-performance Rust implementation with Python bindings.

This module provides high-performance Rust implementations of core LangGraph components
that can be used as drop-in replacements for the original Python implementations.
"""

import os
import sys
from typing import Any, Optional

# Try to import the Rust extension module
try:
    from . import fast_langgraph

    _rust_available = True
except ImportError:
    _rust_available = False
    fast_langgraph = None

# Re-export main classes for direct usage
if _rust_available:
    # Import Python-friendly cached decorator
    from .cache_decorator import cached
    from .fast_langgraph import (
        BaseChannel,
        # Hybrid acceleration classes
        ChannelManager,
        Checkpoint,
        FastChannelUpdater,
        GraphExecutor,
        LastValue,
        Pregel,
        PregelAccelerator,
        # Fast checkpoint
        RustCheckpointer,
        # Function caching (low-level)
        RustFunctionCache,
        # Fast channel types
        RustLastValue,
        # LLM cache
        RustLLMCache,
        RustSQLiteCheckpointer,
        RustSQLiteLLMCache,
        RustTTLCache,
        TaskScheduler,
        apply_writes_batch,
        deep_merge_dicts,
        get_state_diff,
        langgraph_state_update,
        # State merge operations
        merge_dicts,
        merge_lists,
        merge_many_dicts,
        states_equal,
        update_dict_inplace,
    )

    # Legacy alias
    PregelExecutor = GraphExecutor
    LastValueChannel = LastValue
else:
    # Fallback stubs if Rust extension is not available
    _RUST_EXTENSION_ERROR = "Rust extension not available; reinstall fast-langgraph or run `uv run maturin develop`"

    class BaseChannel:  # type: ignore[no-redef]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(_RUST_EXTENSION_ERROR)

    class LastValue:  # type: ignore[no-redef]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(_RUST_EXTENSION_ERROR)

    class Checkpoint:  # type: ignore[no-redef]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(_RUST_EXTENSION_ERROR)

    class Pregel:  # type: ignore[no-redef]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(_RUST_EXTENSION_ERROR)

    class GraphExecutor:  # type: ignore[no-redef]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(_RUST_EXTENSION_ERROR)

    PregelExecutor = GraphExecutor
    LastValueChannel = LastValue

# Import shim module
# Import accelerator module
# Import profiler module
from . import accelerator, profiler, shim
from .accelerator import (
    AcceleratedPregelLoop,
    accelerate_apply_writes,
    accelerate_triggers,
    is_accelerator_available,
    patch_algo,
    unpatch_algo,
)
from .profiler import (
    GraphProfiler,
    NodeProfiler,
    PerformanceRecommendations,
    create_node_profiler,
    create_profiler,
    profile_function,
)

__all__ = [
    "BaseChannel",
    "LastValue",
    "LastValueChannel",
    "Checkpoint",
    "Pregel",
    "GraphExecutor",
    "PregelExecutor",
    # Hybrid acceleration
    "ChannelManager",
    "TaskScheduler",
    "PregelAccelerator",
    # Fast channel types
    "RustLastValue",
    "FastChannelUpdater",
    # Fast checkpoint
    "RustCheckpointer",
    "RustSQLiteCheckpointer",
    # LLM cache
    "RustLLMCache",
    "RustSQLiteLLMCache",
    # State merge operations
    "merge_dicts",
    "deep_merge_dicts",
    "merge_many_dicts",
    "update_dict_inplace",
    "merge_lists",
    "apply_writes_batch",
    "states_equal",
    "get_state_diff",
    "langgraph_state_update",
    # Function caching
    "RustFunctionCache",
    "cached",
    "RustTTLCache",
    # Profiling
    "profiler",
    "GraphProfiler",
    "NodeProfiler",
    "PerformanceRecommendations",
    "create_profiler",
    "create_node_profiler",
    "profile_function",
    "shim",
    "is_rust_available",
    # Accelerator module
    "accelerator",
    "AcceleratedPregelLoop",
    "is_accelerator_available",
    "accelerate_apply_writes",
    "accelerate_triggers",
    "patch_algo",
    "unpatch_algo",
]


def is_rust_available() -> bool:
    """Check if the Rust extension is available."""
    return _rust_available


_UNAVAILABLE_RUST_EXPORTS = (
    frozenset(name for name in __all__ if name not in globals())
    if not _rust_available
    else frozenset()
)


def __getattr__(name: str) -> Any:
    """Explain when a Rust-only export is requested without the extension."""
    if name in _UNAVAILABLE_RUST_EXPORTS:
        raise ImportError(_RUST_EXTENSION_ERROR)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


if not _rust_available:
    __all__ = [name for name in __all__ if name not in _UNAVAILABLE_RUST_EXPORTS]


# Auto-patch if environment variable is set (support both old and new env var names)
_auto_patch = os.environ.get("FAST_LANGGRAPH_AUTO_PATCH") == "1"
_legacy_auto_patch = os.environ.get("LANGGRAPH_RS_AUTO_PATCH") == "1"
if _legacy_auto_patch and not _auto_patch:
    import warnings

    warnings.warn(
        "LANGGRAPH_RS_AUTO_PATCH is deprecated and will be removed in a future release; "
        "use FAST_LANGGRAPH_AUTO_PATCH instead.",
        DeprecationWarning,
        stacklevel=2,
    )

if _auto_patch or _legacy_auto_patch:
    try:
        shim.patch_langgraph()
    except Exception as e:
        import warnings

        warnings.warn(f"Failed to auto-patch langgraph: {e}", RuntimeWarning)
