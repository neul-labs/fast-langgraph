"""
LangGraph checkpoint savers backed by the Rust checkpoint stores.

Two ``langgraph.checkpoint.base.BaseCheckpointSaver`` classes, for
``graph.compile(checkpointer=...)``:

* ``RustSqliteSaver(path)`` keeps records in a SQLite file through the Rust
  ``RustSQLiteCheckpointer`` store.
* ``RustCheckpointSaver()`` keeps records in the in-memory Rust
  ``RustCheckpointer`` store.

``RustSQLiteCheckpointer`` and ``RustCheckpointer`` themselves are low-level
key/value stores, not LangGraph savers; use these classes with LangGraph.

How it stores data:

* Checkpoints, metadata and pending writes are serialized with the saver's
  ``serde`` (LangGraph's ``JsonPlusSerializer`` by default), so any state that
  LangGraph's own savers can hold round-trips here too.
* The Rust store is used as a keyed record store: each record lives under a
  "bucket" (the Rust ``thread_id`` argument) and an item id (the Rust
  ``checkpoint_id`` argument). Buckets hold the thread index, the namespaces
  of a thread, the checkpoints of a namespace, and the pending writes of a
  checkpoint.
* The Rust store pickles what it is given. The saver only hands it tuples of
  strings and bytes, but loading a store from an untrusted source is unsafe,
  as with any pickle-based format.

The async methods (``aget_tuple``, ``alist``, ``aput``, ``aput_writes``,
``adelete_thread``) call the sync ones directly, as LangGraph's
``InMemorySaver`` does.
"""

from __future__ import annotations

import json
import random
import threading
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any, Dict, List, Tuple

from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_id,
    get_checkpoint_metadata,
)

# Bumped if the record layout ever changes, so old and new records never mix.
_LAYOUT = "fast-langgraph/saver/v1"


def _bucket(*parts: str) -> str:
    return json.dumps([_LAYOUT, *parts])


class _RustStoreSaver(BaseCheckpointSaver):  # type: ignore[type-arg,misc]
    """A LangGraph saver that keeps every record in a Rust checkpoint store.

    ``store`` must offer the methods shared by ``RustCheckpointer`` and
    ``RustSQLiteCheckpointer``: ``put(bucket, item_id, dict)``,
    ``get(bucket, item_id)``, ``list_checkpoints(bucket)``,
    ``delete(bucket, item_id)`` and ``clear_thread(bucket)``.
    """

    def __init__(self, store: Any, *, serde: Any = None) -> None:
        super().__init__(serde=serde)
        self._store = store
        # The in-memory Rust store takes `&mut self`; one lock keeps a saver
        # shared between threads (sync graphs run nodes in a thread pool) safe.
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # Record store helpers
    # ------------------------------------------------------------------

    def _write(self, bucket: str, item_id: str, record: Any) -> None:
        self._store.put(bucket, item_id, {"channel_values": {"r": record}})

    def _read(self, bucket: str, item_id: str) -> Any:
        data = self._store.get(bucket, item_id)
        if data is None:
            return None
        return data["channel_values"]["r"]

    def _ids(self, bucket: str) -> List[str]:
        return list(self._store.list_checkpoints(bucket))

    def _pending_writes(
        self, thread_id: str, checkpoint_ns: str, checkpoint_id: str
    ) -> List[Tuple[str, str, Any]]:
        bucket = _bucket("writes", thread_id, checkpoint_ns, checkpoint_id)
        records = [self._read(bucket, item_id) for item_id in self._ids(bucket)]
        # LangGraph applies a super-step's writes in (task_path, task_id, idx)
        # order (`writes_sort_key`), so return them in that order.
        records = sorted(
            (r for r in records if r is not None),
            key=lambda r: (r[3], r[0], r[4]),
        )
        return [
            (task_id, channel, self.serde.loads_typed(value))
            for task_id, channel, value, _path, _idx in records
        ]

    def _load(
        self,
        thread_id: str,
        checkpoint_ns: str,
        checkpoint_id: str,
        config: Dict[str, Any] | None = None,
        metadata: Dict[str, Any] | None = None,
    ) -> CheckpointTuple | None:
        record = self._read(
            _bucket("checkpoints", thread_id, checkpoint_ns), checkpoint_id
        )
        if record is None:
            return None
        checkpoint_typed, metadata_typed, parent_checkpoint_id = record
        return CheckpointTuple(
            config=config
            or {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": checkpoint_id,
                }
            },
            checkpoint=self.serde.loads_typed(checkpoint_typed),
            metadata=(
                metadata
                if metadata is not None
                else self.serde.loads_typed(metadata_typed)
            ),
            parent_config=(
                {
                    "configurable": {
                        "thread_id": thread_id,
                        "checkpoint_ns": checkpoint_ns,
                        "checkpoint_id": parent_checkpoint_id,
                    }
                }
                if parent_checkpoint_id
                else None
            ),
            pending_writes=self._pending_writes(
                thread_id, checkpoint_ns, checkpoint_id
            ),
        )

    # ------------------------------------------------------------------
    # BaseCheckpointSaver contract
    # ------------------------------------------------------------------

    def get_tuple(self, config: Dict[str, Any]) -> CheckpointTuple | None:
        """Return the checkpoint named in ``config``, or the thread's latest."""
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
        with self._lock:
            checkpoint_id = get_checkpoint_id(config)
            if checkpoint_id:
                return self._load(thread_id, checkpoint_ns, checkpoint_id, config)
            ids = self._ids(_bucket("checkpoints", thread_id, checkpoint_ns))
            if not ids:
                return None
            # Checkpoint ids are UUIDv6, which sort by creation time, so the
            # largest id is the latest checkpoint (as in InMemorySaver).
            return self._load(thread_id, checkpoint_ns, max(ids))

    def list(
        self,
        config: Dict[str, Any] | None,
        *,
        filter: Dict[str, Any] | None = None,
        before: Dict[str, Any] | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        """List checkpoints, newest first within each thread and namespace."""
        with self._lock:
            results = self._list(config, filter=filter, before=before, limit=limit)
        yield from results

    def _list(
        self,
        config: Dict[str, Any] | None,
        *,
        filter: Dict[str, Any] | None,
        before: Dict[str, Any] | None,
        limit: int | None,
    ) -> List[CheckpointTuple]:
        if config:
            thread_ids = [str(config["configurable"]["thread_id"])]
            config_ns = config["configurable"].get("checkpoint_ns")
            config_checkpoint_id = get_checkpoint_id(config)
        else:
            thread_ids = sorted(self._ids(_bucket("threads")))
            config_ns = None
            config_checkpoint_id = None
        before_id = get_checkpoint_id(before) if before else None

        results: List[CheckpointTuple] = []
        for thread_id in thread_ids:
            namespaces = sorted(self._ids(_bucket("namespaces", thread_id)))
            for checkpoint_ns in namespaces:
                if config_ns is not None and checkpoint_ns != config_ns:
                    continue
                bucket = _bucket("checkpoints", thread_id, checkpoint_ns)
                for checkpoint_id in sorted(self._ids(bucket), reverse=True):
                    if config_checkpoint_id and checkpoint_id != config_checkpoint_id:
                        continue
                    if before_id and checkpoint_id >= before_id:
                        continue
                    record = self._read(bucket, checkpoint_id)
                    if record is None:
                        continue
                    metadata = self.serde.loads_typed(record[1])
                    if filter and not all(
                        metadata.get(key) == value for key, value in filter.items()
                    ):
                        continue
                    if limit is not None and len(results) >= limit:
                        return results
                    loaded = self._load(
                        thread_id, checkpoint_ns, checkpoint_id, metadata=metadata
                    )
                    if loaded is not None:
                        results.append(loaded)
        return results

    def put(
        self,
        config: Dict[str, Any],
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> Dict[str, Any]:
        """Store a checkpoint and its metadata; return the config that names it."""
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
        checkpoint_id = checkpoint["id"]
        record = (
            self.serde.dumps_typed(dict(checkpoint)),
            self.serde.dumps_typed(get_checkpoint_metadata(config, metadata)),
            config["configurable"].get("checkpoint_id"),  # parent
        )
        with self._lock:
            self._write(_bucket("threads"), thread_id, None)
            self._write(_bucket("namespaces", thread_id), checkpoint_ns, None)
            self._write(
                _bucket("checkpoints", thread_id, checkpoint_ns), checkpoint_id, record
            )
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
        """Store the pending writes a task made against a checkpoint."""
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
        checkpoint_id = config["configurable"]["checkpoint_id"]
        bucket = _bucket("writes", thread_id, checkpoint_ns, checkpoint_id)
        with self._lock:
            existing = set(self._ids(bucket))
            for idx, (channel, value) in enumerate(writes):
                write_idx = WRITES_IDX_MAP.get(channel, idx)
                item_id = json.dumps([task_id, write_idx])
                # Regular writes are stored once per (task, idx); special
                # writes (errors, interrupts, resumes) replace earlier ones.
                if write_idx >= 0 and item_id in existing:
                    continue
                self._write(
                    bucket,
                    item_id,
                    (
                        task_id,
                        channel,
                        self.serde.dumps_typed(value),
                        task_path,
                        write_idx,
                    ),
                )

    def delete_thread(self, thread_id: str) -> None:
        """Delete every checkpoint and pending write of a thread."""
        thread_id = str(thread_id)
        with self._lock:
            ns_bucket = _bucket("namespaces", thread_id)
            for checkpoint_ns in self._ids(ns_bucket):
                bucket = _bucket("checkpoints", thread_id, checkpoint_ns)
                for checkpoint_id in self._ids(bucket):
                    self._store.clear_thread(
                        _bucket("writes", thread_id, checkpoint_ns, checkpoint_id)
                    )
                self._store.clear_thread(bucket)
            self._store.clear_thread(ns_bucket)
            self._store.delete(_bucket("threads"), thread_id)

    def get_next_version(self, current: Any | None, channel: Any = None) -> str:
        """Return a version string that sorts after ``current``.

        Same scheme as LangGraph's ``InMemorySaver``.
        """
        if current is None:
            current_v = 0
        elif isinstance(current, int):
            current_v = current
        else:
            current_v = int(str(current).split(".")[0])
        return f"{current_v + 1:032}.{random.random():016}"

    async def aget_tuple(self, config: Dict[str, Any]) -> CheckpointTuple | None:
        return self.get_tuple(config)

    async def alist(
        self,
        config: Dict[str, Any] | None,
        *,
        filter: Dict[str, Any] | None = None,
        before: Dict[str, Any] | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        for item in self.list(config, filter=filter, before=before, limit=limit):
            yield item

    async def aput(
        self,
        config: Dict[str, Any],
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> Dict[str, Any]:
        return self.put(config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: Dict[str, Any],
        writes: Sequence[Tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        self.put_writes(config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        self.delete_thread(thread_id)


class RustCheckpointSaver(_RustStoreSaver):
    """LangGraph checkpoint saver that keeps checkpoints in the in-memory Rust store.

    Data lives only as long as the saver object, like LangGraph's
    ``InMemorySaver``.

    Example::

        from fast_langgraph.checkpoint_wrapper import RustCheckpointSaver

        graph = builder.compile(checkpointer=RustCheckpointSaver())
        graph.invoke(inputs, {"configurable": {"thread_id": "1"}})
    """

    def __init__(self, *, serde: Any = None) -> None:
        try:
            from .fast_langgraph import RustCheckpointer
        except ImportError as e:
            raise ImportError(
                "RustCheckpointer not available. "
                "Build the Rust extension with: uv run maturin develop --release"
            ) from e
        super().__init__(RustCheckpointer(), serde=serde)


class RustSqliteSaver(_RustStoreSaver):
    """LangGraph checkpoint saver that keeps checkpoints in a SQLite file.

    Storage goes through the Rust ``RustSQLiteCheckpointer``. The database
    survives restarts, so a thread can be resumed by a new process.

    Args:
        path: SQLite database file. ``":memory:"`` keeps everything in memory
            for the life of the saver (it uses the in-memory Rust store, since
            the SQLite store opens a new connection for every call).
        compression: Optional ``"zstd"`` (or ``"lz4"`` if the extension was
            built with that feature) to compress stored records.
        serde: Optional LangGraph serializer; defaults to ``JsonPlusSerializer``.

    Example::

        from fast_langgraph import RustSqliteSaver

        graph = builder.compile(checkpointer=RustSqliteSaver("state.db"))
        graph.invoke(inputs, {"configurable": {"thread_id": "1"}})
    """

    def __init__(
        self,
        path: str,
        *,
        compression: str | None = None,
        serde: Any = None,
    ) -> None:
        try:
            from .fast_langgraph import RustCheckpointer, RustSQLiteCheckpointer
        except ImportError as e:
            raise ImportError(
                "RustSQLiteCheckpointer not available. "
                "Build the Rust extension with: uv run maturin develop --release"
            ) from e
        path = str(path)
        self.path = path
        store = (
            RustCheckpointer()
            if path == ":memory:"
            else RustSQLiteCheckpointer(path, compression)
        )
        super().__init__(store, serde=serde)
