# Automatic Acceleration

The shim provides transparent acceleration without any code changes to your LangGraph application.

## Enabling Automatic Acceleration

### Option 1: Environment Variable (Recommended for Production)

```bash
export FAST_LANGGRAPH_AUTO_PATCH=1
python your_app.py
```

### Option 2: Explicit Call at Startup

```python
import fast_langgraph
fast_langgraph.shim.patch_langgraph()

# Your existing LangGraph code now runs faster
from langgraph.graph import StateGraph
# ...
```

!!! tip "Import Order Matters"
    Call `patch_langgraph()` before importing LangGraph components to ensure all patches are applied correctly.

## LangGraph Server

LangGraph Server loads the graph module named in `langgraph.json`. Put the
auto-patch setting in the environment file referenced by that config, and make
`import fast_langgraph` the first import in the graph module. This lets the
package apply its patches before the module imports LangGraph components.

For example, this project uses `src/agent.py` as the `agent` graph:

`langgraph.json`:

```json
{
  "dependencies": ["."],
  "graphs": {
    "agent": "./src/agent.py:graph"
  },
  "env": ".env"
}
```

`.env`:

```dotenv
FAST_LANGGRAPH_AUTO_PATCH=1
```

`src/agent.py`:

```python
import fast_langgraph

from typing import TypedDict

fast_langgraph.shim.print_status()

from langgraph.graph import END, START, StateGraph


class State(TypedDict):
    message: str


def respond(state: State) -> State:
    return {"message": state["message"]}


builder = StateGraph(State)
builder.add_node("respond", respond)
builder.add_edge(START, "respond")
builder.add_edge("respond", END)
graph = builder.compile()
```

Start the server from the project directory with `langgraph dev`. The graph
module prints the status during server startup, so the server log should
include output like:

```text
Fast LangGraph Acceleration Status
========================================

Automatic (transparent patching):
  ✓ executor_cache
  ✓ apply_writes

Manual (explicit usage required):
  ✓ rust_checkpointer: available
  ✓ rust_cache: available

Summary: All automatic acceleration enabled (2 patches), 2 manual components available
```

A ✓ next to `apply_writes` means the shim patched `langgraph.pregel._algo`, but the Pregel loop can still hold the original function (see [#96](https://github.com/neul-labs/fast-langgraph/issues/96)).

The exact status depends on installed dependencies and which integrations are
available. LangGraph Server provides its own checkpointer; `RustCheckpointSaver`
is intended for self-hosted runs where you manage checkpoint storage.

## What Gets Patched

When you enable the shim, these optimizations are applied automatically:

### 1. Thread Pool Executor Caching (2.3x speedup)

**What it does:** Reuses ThreadPoolExecutor instances across graph invocations instead of creating new ones each time.

**Technical details:**

- Patches `langchain_core.runnables.config.get_executor_for_config`
- Eliminates ~20ms overhead per graph invocation
- Executors are cached by `(max_workers, thread_name_prefix)`

**Impact:** This is the single biggest optimization for frequently-invoked graphs. If you call `graph.invoke()` many times, this alone provides 2-3x speedup.

### 2. apply_writes Acceleration (1.2x speedup)

**What it does:** Uses Rust's `FastChannelUpdater` for batch channel updates during Pregel execution.

**Technical details:**

- Patches `langgraph.pregel._algo.apply_writes`
- Batch processes channel writes instead of iterating in Python
- Falls back gracefully if Rust extension unavailable

**Impact:** Noticeable on graphs with many channels or complex state.

## Executor cache lifecycle

The first invocation that enters the patched executor context creates a pool in the current process. Later invocations with the same `max_concurrency` and thread name prefix reuse it, even after the graph call returns. With no limit configured, the cache uses 16 workers. For example, limits of 4 and 8 create two separate pools. The cache registers cleanup with `atexit`; a service can also close its pools explicitly after it has finished serving requests.

### FastAPI lifespan

In this example each worker applies the patch during startup. Import or construct graph components after patching so they see the patched functions.

```python
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fast_langgraph.executor_cache import shutdown_executor_cache
from fast_langgraph.shim import patch_langgraph


@asynccontextmanager
async def lifespan(app: FastAPI):
    patch_langgraph()
    try:
        yield
    finally:
        shutdown_executor_cache()


app = FastAPI(lifespan=lifespan)
```

### Forked workers

With Gunicorn preload or Celery prefork, keep the parent process free of active executor pools. Apply the patch and start graph work in each worker after the fork. A child inherits the parent's cache entries, but the parent's worker threads do not survive the fork. If an idle pool was initialized during preload, call `clear_executor_cache()` from `fast_langgraph.executor_cache` in the worker's post-fork hook before submitting graph work. The next invocation creates a worker-local pool.

## Checking Acceleration Status

### Human-Readable Status

```python
import fast_langgraph
fast_langgraph.shim.print_status()
```

Output:
```
Fast-LangGraph Acceleration Status
==================================
Automatic Acceleration:
  ✓ Executor caching: ENABLED (2.3x speedup)
  ✓ apply_writes: ENABLED (1.2x speedup)

Manual Components Available:
  ✓ RustSQLiteCheckpointer
  ✓ RustLLMCache
  ✓ RustTTLCache
```

### Programmatic Status

```python
import fast_langgraph

status = fast_langgraph.shim.get_patch_status()
print(status)
# {
#     'automatic': {'executor_cache': True, 'apply_writes': True},
#     'manual': {'rust_checkpointer': True, 'rust_cache': True},
#     'summary': 'All automatic acceleration enabled (2 patches), 2 manual components available'
# }
```

Use this for logging or conditional logic:

```python
status = fast_langgraph.shim.get_patch_status()
if status['automatic']['executor_cache']:
    print("Executor caching is active")
```

## Disabling Acceleration

```python
import fast_langgraph

# Unpatch algorithm functions
fast_langgraph.shim.unpatch_langgraph()
```

!!! warning "Executor Cache Cannot Be Disabled"
    Executor caching cannot be fully disabled without restarting the Python process. Shutting down the cache releases its pools. A later invocation can create them again while the patch is active.

## When to Use Automatic Acceleration

| Scenario | Recommendation |
|----------|----------------|
| Existing production app | Enable via environment variable |
| Quick performance boost | Enable with `patch_langgraph()` |
| Maximum control | Use [Manual Acceleration](manual-acceleration.md) instead |
| Debugging performance issues | Disable temporarily to isolate issues |

## Combining with Manual Acceleration

Automatic and manual acceleration work together:

```python
import fast_langgraph
from fast_langgraph import RustSQLiteCheckpointer, cached

# Enable automatic acceleration
fast_langgraph.shim.patch_langgraph()

# Add manual acceleration for even more speed
@cached(max_size=1000)
def call_llm(prompt):
    return llm.invoke(prompt)

checkpointer = RustSQLiteCheckpointer("state.db")
app = graph.compile(checkpointer=checkpointer)
```

This gives you:

- **2.3x** from executor caching (automatic)
- **1.2x** from apply_writes (automatic)
- **5-6x** from RustSQLiteCheckpointer (manual)
- **10x+** from LLM caching (manual)

## Troubleshooting

### Patches Not Applied

If `print_status()` shows patches as disabled:

1. Ensure you call `patch_langgraph()` before importing LangGraph
2. Check that LangGraph is installed: `pip install langgraph`
3. Verify the Rust extension loaded: `import fast_langgraph.fast_langgraph`

### Performance Not Improved

1. Use [GraphProfiler](profiling.md) to identify actual bottlenecks
2. Automatic acceleration helps most with:
   - Frequent `graph.invoke()` calls (executor caching)
   - Complex state with many channels (apply_writes)
3. For I/O-bound operations (LLM calls), use `@cached` instead

### Conflicts with Other Libraries

If you encounter issues with other libraries that patch LangGraph internals:

```python
# Apply fast_langgraph patches first
import fast_langgraph
fast_langgraph.shim.patch_langgraph()

# Then import other libraries
import other_library
```

## Next Steps

- [Manual Acceleration](manual-acceleration.md) - For maximum performance
- [Profiling](profiling.md) - To measure actual improvements
