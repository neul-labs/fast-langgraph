"""
LangGraph-compatible SQLite checkpoint saver backed by ``RustSQLiteCheckpointer``.

Provides ``RustSqliteSaver``, a ``BaseCheckpointSaver`` implementation that
persists checkpoints and pending writes through Fast LangGraph's Rust SQLite
backend (with MessagePack serialization and optional ``zstd`` / ``lz4``
compression).
"""

import random
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any, Dict, List, Optional, Tuple, Union

try:
    from langgraph.checkpoint.base import (
        WRITES_IDX_MAP,
        BaseCheckpointSaver,
        ChannelVersions,
        Checkpoint,
        CheckpointMetadata,
        CheckpointTuple,
        SerializerProtocol,
        get_checkpoint_id,
        get_checkpoint_metadata,
    )

    _LANGGRAPH_CHECKPOINT_AVAILABLE = True
except ImportError:
    BaseCheckpointSaver = object  # type: ignore[assignment,misc]
    WRITES_IDX_MAP = {}
    ChannelVersions = Any  # type: ignore[assignment,misc]
    Checkpoint = Any  # type: ignore[assignment,misc]
    CheckpointMetadata = Any  # type: ignore[assignment,misc]
    CheckpointTuple = Any  # type: ignore[assignment,misc]
    SerializerProtocol = Any  # type: ignore[assignment,misc]
    get_checkpoint_id = None  # type: ignore[assignment]
    get_checkpoint_metadata = None  # type: ignore[assignment]
    _LANGGRAPH_CHECKPOINT_AVAILABLE = False

_SEP = "\0"
_CP_PREFIX = "cp"
_WR_PREFIX = "wr"
_THREAD_INDEX_THREAD_ID = "__fast_langgraph_thread_index__"
_THREAD_INDEX_KEY = "threads"


class RustSqliteSaver(BaseCheckpointSaver):  # type: ignore[type-arg,misc]
    """LangGraph ``BaseCheckpointSaver`` backed by ``RustSQLiteCheckpointer``.

    Args:
        db_path: Path to the SQLite database file.
        compression: Optional compression algorithm (``None``, ``"zstd"``, or
            ``"lz4"`` if enabled at build time).
        serde: Optional LangGraph serializer. Defaults to ``JsonPlusSerializer``
            via ``BaseCheckpointSaver``.

    Raises:
        ImportError: If ``langgraph-checkpoint`` or the Rust extension is not
            available.
    """

    def __init__(
        self,
        db_path: str,
        *,
        compression: Optional[str] = None,
        serde: Optional[SerializerProtocol] = None,
    ) -> None:
        if not _LANGGRAPH_CHECKPOINT_AVAILABLE:
            raise ImportError(
                "langgraph-checkpoint is required to use RustSqliteSaver. "
                "Install it with: pip install langgraph"
            )

        super().__init__(serde=serde)

        try:
            from .fast_langgraph import RustSQLiteCheckpointer

            self._checkpointer = RustSQLiteCheckpointer(
                db_path, compression=compression
            )
        except ImportError as e:
            raise ImportError(
                "RustSQLiteCheckpointer not available. "
                "Build the Rust extension with: uv run maturin develop --release"
            ) from e

        self.db_path = db_path
        self.compression = compression

    @staticmethod
    def _cp_key(checkpoint_ns: str, checkpoint_id: str) -> str:
        return f"{_CP_PREFIX}{_SEP}{checkpoint_ns}{_SEP}{checkpoint_id}"

    @staticmethod
    def _wr_key(checkpoint_ns: str, checkpoint_id: str) -> str:
        return f"{_WR_PREFIX}{_SEP}{checkpoint_ns}{_SEP}{checkpoint_id}"

    @staticmethod
    def _parse_cp_key(key: str) -> Optional[Tuple[str, str]]:
        parts = key.split(_SEP, 2)
        if len(parts) != 3 or parts[0] != _CP_PREFIX:
            return None
        return (parts[1], parts[2])

    def _load_thread_index(self) -> List[str]:
        raw = self._checkpointer.get(_THREAD_INDEX_THREAD_ID, _THREAD_INDEX_KEY)
        if not raw:
            return []
        threads = raw.get("channel_values", {}).get("threads", [])
        return list(threads)

    def _save_thread_index(self, threads: List[str]) -> None:
        self._checkpointer.put(
            _THREAD_INDEX_THREAD_ID,
            _THREAD_INDEX_KEY,
            {"channel_values": {"threads": threads}},
        )

    def _register_thread(self, thread_id: str) -> None:
        threads = self._load_thread_index()
        if thread_id not in threads:
            threads.append(thread_id)
            self._save_thread_index(threads)

    def _unregister_thread(self, thread_id: str) -> None:
        threads = self._load_thread_index()
        if thread_id in threads:
            threads.remove(thread_id)
            self._save_thread_index(threads)

    def _load_writes_raw(
        self, thread_id: str, checkpoint_ns: str, checkpoint_id: str
    ) -> Dict[Tuple[str, int], Tuple[str, str, Tuple[str, bytes], str]]:
        raw = self._checkpointer.get(
            thread_id, self._wr_key(checkpoint_ns, checkpoint_id)
        )
        if not raw:
            return {}
        writes = raw.get("channel_values", {}).get("writes", {})
        return dict(writes)

    def _load_pending_writes(
        self, thread_id: str, checkpoint_ns: str, checkpoint_id: str
    ) -> List[Tuple[str, str, Any]]:
        writes_dict = self._load_writes_raw(thread_id, checkpoint_ns, checkpoint_id)
        return [
            (task_id, channel, self.serde.loads_typed(value_typed))
            for task_id, channel, value_typed, _ in writes_dict.values()
        ]

    def _build_tuple(
        self,
        thread_id: str,
        checkpoint_ns: str,
        checkpoint_id: str,
        stored_values: Dict[str, Any],
        config_override: Optional[Dict[str, Any]] = None,
    ) -> CheckpointTuple:
        checkpoint: Checkpoint = self.serde.loads_typed(stored_values["checkpoint"])
        metadata: CheckpointMetadata = self.serde.loads_typed(stored_values["metadata"])
        parent_checkpoint_id: Optional[str] = stored_values.get("parent_checkpoint_id")
        pending_writes = self._load_pending_writes(
            thread_id, checkpoint_ns, checkpoint_id
        )

        config = (
            config_override
            if config_override is not None
            else {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": checkpoint_id,
                }
            }
        )
        parent_config: Optional[Dict[str, Any]] = (
            {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": parent_checkpoint_id,
                }
            }
            if parent_checkpoint_id
            else None
        )

        return CheckpointTuple(
            config=config,
            checkpoint=checkpoint,
            metadata=metadata,
            parent_config=parent_config,
            pending_writes=pending_writes,
        )

    def get_tuple(self, config: Dict[str, Any]) -> Optional[CheckpointTuple]:
        """Fetch a checkpoint tuple matching ``config`` (or latest if no ``checkpoint_id``)."""
        configurable = config["configurable"]
        thread_id: str = configurable["thread_id"]
        checkpoint_ns: str = configurable.get("checkpoint_ns", "")
        checkpoint_id: Optional[str] = get_checkpoint_id(config)

        if checkpoint_id:
            raw = self._checkpointer.get(
                thread_id, self._cp_key(checkpoint_ns, checkpoint_id)
            )
            if not raw:
                return None
            return self._build_tuple(
                thread_id,
                checkpoint_ns,
                checkpoint_id,
                raw["channel_values"],
                config_override=config,
            )

        # No checkpoint_id specified: find latest checkpoint_id for this namespace.
        keys: List[str] = self._checkpointer.list_checkpoints(thread_id)
        matching_ids: List[str] = []
        for key in keys:
            parsed = self._parse_cp_key(key)
            if parsed is not None and parsed[0] == checkpoint_ns:
                matching_ids.append(parsed[1])

        if not matching_ids:
            return None

        latest_id = max(matching_ids)
        raw = self._checkpointer.get(thread_id, self._cp_key(checkpoint_ns, latest_id))
        if not raw:
            return None

        return self._build_tuple(
            thread_id,
            checkpoint_ns,
            latest_id,
            raw["channel_values"],
        )

    def list(
        self,
        config: Optional[Dict[str, Any]],
        *,
        filter: Optional[Dict[str, Any]] = None,
        before: Optional[Dict[str, Any]] = None,
        limit: Optional[int] = None,
    ) -> Iterator[CheckpointTuple]:
        """List checkpoints matching optional ``config``, ``filter``, ``before``, and ``limit``."""
        if config is not None:
            configurable = config["configurable"]
            thread_ids: List[str] = [configurable["thread_id"]]
            config_checkpoint_ns: Optional[str] = configurable.get("checkpoint_ns")
            config_checkpoint_id: Optional[str] = get_checkpoint_id(config)
        else:
            thread_ids = self._load_thread_index()
            config_checkpoint_ns = None
            config_checkpoint_id = None

        before_checkpoint_id: Optional[str] = (
            get_checkpoint_id(before) if before else None
        )
        remaining = limit

        for thread_id in thread_ids:
            keys: List[str] = self._checkpointer.list_checkpoints(thread_id)
            by_ns: Dict[str, List[str]] = {}
            for key in keys:
                parsed = self._parse_cp_key(key)
                if parsed is None:
                    continue
                ns, cp_id = parsed
                if config_checkpoint_ns is not None and ns != config_checkpoint_ns:
                    continue
                by_ns.setdefault(ns, []).append(cp_id)

            for ns, cp_ids in by_ns.items():
                for cp_id in sorted(cp_ids, reverse=True):
                    if config_checkpoint_id and cp_id != config_checkpoint_id:
                        continue
                    if before_checkpoint_id and cp_id >= before_checkpoint_id:
                        continue

                    raw = self._checkpointer.get(thread_id, self._cp_key(ns, cp_id))
                    if not raw:
                        continue
                    stored_values = raw["channel_values"]
                    metadata = self.serde.loads_typed(stored_values["metadata"])

                    if filter and not all(
                        query_value == metadata.get(query_key)
                        for query_key, query_value in filter.items()
                    ):
                        continue

                    if remaining is not None and remaining <= 0:
                        return
                    if remaining is not None:
                        remaining -= 1

                    yield self._build_tuple(thread_id, ns, cp_id, stored_values)

    def put(
        self,
        config: Dict[str, Any],
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> Dict[str, Any]:
        """Persist a checkpoint and return the updated config with ``checkpoint_id``."""
        configurable = config["configurable"]
        thread_id: str = configurable["thread_id"]
        checkpoint_ns: str = configurable.get("checkpoint_ns", "")
        parent_checkpoint_id: Optional[str] = configurable.get("checkpoint_id")
        checkpoint_id: str = checkpoint["id"]

        stored_values: Dict[str, Any] = {
            "checkpoint": self.serde.dumps_typed(checkpoint),
            "metadata": self.serde.dumps_typed(
                get_checkpoint_metadata(config, metadata)
            ),
            "parent_checkpoint_id": parent_checkpoint_id,
            "checkpoint_ns": checkpoint_ns,
            "checkpoint_id": checkpoint_id,
        }

        self._checkpointer.put(
            thread_id,
            self._cp_key(checkpoint_ns, checkpoint_id),
            {"channel_values": stored_values},
        )
        self._register_thread(thread_id)

        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }

    def put_writes(
        self,
        config: Dict[str, Any],
        writes: Sequence[Tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        """Persist intermediate writes associated with a checkpoint."""
        configurable = config["configurable"]
        thread_id: str = configurable["thread_id"]
        checkpoint_ns: str = configurable.get("checkpoint_ns", "")
        checkpoint_id: str = configurable["checkpoint_id"]

        existing = self._load_writes_raw(thread_id, checkpoint_ns, checkpoint_id)
        for idx, (channel, value) in enumerate(writes):
            write_idx = WRITES_IDX_MAP.get(channel, idx)
            inner_key = (task_id, write_idx)
            if write_idx >= 0 and inner_key in existing:
                continue
            existing[inner_key] = (
                task_id,
                channel,
                self.serde.dumps_typed(value),
                task_path,
            )

        self._checkpointer.put(
            thread_id,
            self._wr_key(checkpoint_ns, checkpoint_id),
            {"channel_values": {"writes": existing}},
        )

    def delete_thread(self, thread_id: str) -> None:
        """Delete all checkpoints and pending writes for ``thread_id``."""
        self._checkpointer.clear_thread(thread_id)
        self._unregister_thread(thread_id)

    async def aget_tuple(self, config: Dict[str, Any]) -> Optional[CheckpointTuple]:
        """Asynchronous version of ``get_tuple``."""
        return self.get_tuple(config)

    async def alist(
        self,
        config: Optional[Dict[str, Any]],
        *,
        filter: Optional[Dict[str, Any]] = None,
        before: Optional[Dict[str, Any]] = None,
        limit: Optional[int] = None,
    ) -> AsyncIterator[CheckpointTuple]:
        """Asynchronous version of ``list``."""
        for item in self.list(config, filter=filter, before=before, limit=limit):
            yield item

    async def aput(
        self,
        config: Dict[str, Any],
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> Dict[str, Any]:
        """Asynchronous version of ``put``."""
        return self.put(config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: Dict[str, Any],
        writes: Sequence[Tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        """Asynchronous version of ``put_writes``."""
        self.put_writes(config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        """Asynchronous version of ``delete_thread``."""
        self.delete_thread(thread_id)

    def get_next_version(
        self, current: Optional[Union[str, int]], channel: None
    ) -> str:
        """Generate a monotonically increasing string version ID."""
        if current is None:
            current_v = 0
        elif isinstance(current, int):
            current_v = current
        else:
            current_v = int(current.split(".")[0])
        next_v = current_v + 1
        next_h = random.random()
        return f"{next_v:032}.{next_h:016}"


__all__ = ["RustSqliteSaver"]
