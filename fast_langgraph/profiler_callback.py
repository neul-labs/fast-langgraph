"""Optional LangChain callbacks for GraphProfiler."""

import time
from contextlib import suppress
from threading import Lock
from typing import Any, Dict, Optional, Tuple
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

from .profiler import GraphProfiler


# CI checks without site packages, so the optional LangChain base is Any.
class ProfilerCallbackHandler(BaseCallbackHandler):  # type: ignore[misc]
    """Time graph roots and node tasks without counting nested runnables."""

    run_inline = True
    raise_error = False

    def __init__(self, profiler: GraphProfiler) -> None:
        self.profiler = profiler
        self._lock = Lock()
        # A missing node name denotes the outer graph.
        self._runs: Dict[UUID, Tuple[float, Optional[str]]] = {}

    def on_chain_start(
        self,
        serialized: Optional[Dict[str, Any]],
        inputs: Any,
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        metadata: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        with suppress(Exception), self._lock:
            name = None
            if parent_run_id is not None:
                if not metadata:
                    return
                node = metadata.get("langgraph_node")
                if not node or node != kwargs.get("name"):
                    return
                # LangGraph namespaces look like "parent:id|child:id".
                ns = metadata.get("langgraph_checkpoint_ns", "")
                path = [part.split(":", 1)[0] for part in ns.split("|") if part]
                if not path or path[-1] != node:
                    path.append(node)
                name = ":".join(path)
                parent = self._runs.get(parent_run_id)
                if parent and parent[1] == name:
                    return
            self._runs[run_id] = (time.perf_counter(), name)

    def _finish(self, run_id: UUID, error: bool) -> None:
        with suppress(Exception):
            with self._lock:
                run = self._runs.pop(run_id, None)
            if run is None:
                return
            start, name = run
            if name is None:
                self.profiler._record_run(start)
            else:
                self.profiler.node_profiler.record(
                    name, time.perf_counter() - start, error
                )

    def on_chain_end(self, outputs: Any, *, run_id: UUID, **kwargs: Any) -> None:
        self._finish(run_id, False)

    def on_chain_error(
        self, error: BaseException, *, run_id: UUID, **kwargs: Any
    ) -> None:
        self._finish(run_id, True)
