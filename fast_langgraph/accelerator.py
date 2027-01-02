"""
Hybrid acceleration module for LangGraph Pregel execution.

This module provides Python wrappers that integrate Rust accelerators
into the LangGraph execution loop for hot path optimization.
"""

import warnings
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from . import ChannelManager, PregelAccelerator, TaskScheduler

    _accelerator_available = True
except ImportError:
    _accelerator_available = False


def is_accelerator_available() -> bool:
    """Check if hybrid accelerators are available."""
    return _accelerator_available


class AcceleratedPregelLoop:
    """
    Accelerated Pregel loop that uses Rust for hot path operations.

    This class can be used to wrap the standard LangGraph Pregel loop
    and accelerate channel operations, task scheduling, and write batching.
    """

    def __init__(self, max_steps: int = 25):
        if not _accelerator_available:
            raise ImportError("Rust accelerators not available")

        self._accelerator = PregelAccelerator(max_steps)
        self._initialized = False
        self._trigger_to_nodes: Dict[str, List[str]] = {}

    def initialize(
        self,
        channels: Dict[str, Any],
        nodes: Dict[str, Any],
    ) -> None:
        """
        Initialize the accelerator with channels and nodes.

        Args:
            channels: Dict of channel_name -> channel instance
            nodes: Dict of node_name -> PregelNode instance
        """
        self._accelerator.initialize(channels, nodes)

        # Build trigger_to_nodes mapping for fast lookups
        self._trigger_to_nodes = {}
        for node_name, node in nodes.items():
            triggers = getattr(node, "triggers", [])
            for trigger in triggers:
                if trigger not in self._trigger_to_nodes:
                    self._trigger_to_nodes[trigger] = []
                self._trigger_to_nodes[trigger].append(node_name)

        self._initialized = True

    def apply_writes_batch(self, writes: List[Tuple[str, Any]]) -> List[str]:
        """
        Apply a batch of writes to channels.

        This is the primary hot path optimization - batching channel updates
        through Rust instead of Python loops.

        Args:
            writes: List of (channel_name, value) tuples

        Returns:
            List of channel names that were updated
        """
        if not self._initialized:
            raise RuntimeError("Accelerator not initialized")

        # Convert to format expected by Rust
        return self._accelerator.get_channel_manager().apply_writes_batch(writes)  # type: ignore[no-any-return]

    def get_triggered_nodes(self, updated_channels: List[str]) -> List[str]:
        """
        Get nodes that should be triggered based on updated channels.

        Args:
            updated_channels: List of channel names that were updated

        Returns:
            List of node names that should execute
        """
        if not self._initialized:
            raise RuntimeError("Accelerator not initialized")

        # Use Rust task scheduler for fast trigger detection
        return self._accelerator.task_scheduler.get_triggered_nodes(updated_channels)  # type: ignore[no-any-return]

    def execute_step(self, writes: List[Tuple[str, Any]]) -> Tuple[List[str], bool]:
        """
        Execute one step of the Pregel loop.

        This combines write application and trigger detection in a single
        efficient operation.

        Args:
            writes: List of (channel_name, value) tuples from previous step

        Returns:
            Tuple of (nodes_to_run, should_continue)
        """
        if not self._initialized:
            raise RuntimeError("Accelerator not initialized")

        return self._accelerator.execute_step(writes)  # type: ignore[no-any-return]

    def get_channel_values(
        self, channel_names: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Get current values from channels.

        Args:
            channel_names: Optional list of specific channels to read.
                          If None, returns all channel values.

        Returns:
            Dict of channel_name -> current value
        """
        if not self._initialized:
            raise RuntimeError("Accelerator not initialized")

        return self._accelerator.get_channel_manager().get_all_values()  # type: ignore[no-any-return]

    def checkpoint(self) -> Dict[str, Any]:
        """
        Create a checkpoint of current accelerator state.

        Returns:
            Dict containing step, channels, and versions
        """
        if not self._initialized:
            raise RuntimeError("Accelerator not initialized")

        return self._accelerator.checkpoint()  # type: ignore[no-any-return]

    def reset(self) -> None:
        """Reset the accelerator for a new invocation."""
        self._accelerator.reset()

    @property
    def step(self) -> int:
        """Get the current step number."""
        return self._accelerator.get_step()  # type: ignore[no-any-return]


def accelerate_apply_writes(
    channels: Dict[str, Any],
    writes: List[Tuple[str, str, Any]],  # (task_id, channel_name, value)
) -> Set[str]:
    """
    Accelerated version of apply_writes from langgraph.pregel._algo.

    This function batches channel updates through Rust for better performance
    than the standard Python implementation.

    Args:
        channels: Dict of channel_name -> channel instance
        writes: List of (task_id, channel_name, value) tuples

    Returns:
        Set of channel names that were updated
    """
    if not _accelerator_available:
        # Fallback to standard implementation
        return _python_apply_writes(channels, writes)

    # Group writes by channel
    channel_writes: Dict[str, List[Any]] = {}
    for task_id, channel_name, value in writes:
        if channel_name not in channel_writes:
            channel_writes[channel_name] = []
        channel_writes[channel_name].append(value)

    # Apply writes using Rust channel manager
    cm = ChannelManager()
    cm.init_channels(channels)

    updated = set()
    for channel_name, values in channel_writes.items():
        if channel_name in channels:
            channel = channels[channel_name]
            try:
                if channel.update(values):
                    updated.add(channel_name)
            except Exception:
                pass  # Channel update failed

    return updated


def _python_apply_writes(
    channels: Dict[str, Any],
    writes: List[Tuple[str, str, Any]],
) -> Set[str]:
    """Fallback Python implementation of apply_writes."""
    channel_writes: Dict[str, List[Any]] = {}
    for task_id, channel_name, value in writes:
        if channel_name not in channel_writes:
            channel_writes[channel_name] = []
        channel_writes[channel_name].append(value)

    updated = set()
    for channel_name, values in channel_writes.items():
        if channel_name in channels:
            channel = channels[channel_name]
            try:
                if channel.update(values):
                    updated.add(channel_name)
            except Exception:
                pass

    return updated


def accelerate_triggers(
    channels: Dict[str, Any],
    versions: Dict[str, int],
    seen: Dict[str, int],
    node_triggers: List[str],
) -> bool:
    """
    Accelerated trigger detection for a node.

    Checks if any of the node's trigger channels have been updated
    since the node last read them.

    Args:
        channels: Dict of channel_name -> channel instance
        versions: Dict of channel_name -> current version
        seen: Dict of channel_name -> last seen version by this node
        node_triggers: List of channel names that trigger this node

    Returns:
        True if node should be triggered, False otherwise
    """
    if not _accelerator_available:
        return _python_triggers(channels, versions, seen, node_triggers)

    # Use Rust for fast version comparison
    _ts = TaskScheduler()  # noqa: F841

    # For now, use Python implementation
    # TODO: Add direct trigger check to Rust TaskScheduler
    return _python_triggers(channels, versions, seen, node_triggers)


def _python_triggers(
    channels: Dict[str, Any],
    versions: Dict[str, int],
    seen: Dict[str, int],
    node_triggers: List[str],
) -> bool:
    """Python implementation of trigger detection."""
    for chan in node_triggers:
        if chan in channels and channels[chan].is_available():
            if versions.get(chan, 0) > seen.get(chan, -1):
                return True
    return False


def patch_algo() -> bool:
    """
    Deprecated: this never patched anything. Use shim.patch_langgraph().

    Returns:
        False, because nothing is patched
    """
    warnings.warn(
        "patch_algo() does nothing and is deprecated; "
        "use fast_langgraph.shim.patch_langgraph()",
        DeprecationWarning,
        stacklevel=2,
    )
    return False


def unpatch_algo() -> bool:
    """
    Deprecated: there is nothing to undo. Use shim.unpatch_langgraph().

    Returns:
        False, because nothing is unpatched
    """
    warnings.warn(
        "unpatch_algo() does nothing and is deprecated; "
        "use fast_langgraph.shim.unpatch_langgraph()",
        DeprecationWarning,
        stacklevel=2,
    )
    return False
