# Fast-LangGraph

[![CI](https://github.com/neul-labs/fast-langgraph/actions/workflows/ci.yml/badge.svg)](https://github.com/neul-labs/fast-langgraph/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/fast-langgraph)](https://pypi.org/project/fast-langgraph/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

**Rust accelerators for [LangGraph](https://github.com/langchain-ai/langgraph) — Rust-backed checkpointing, state updates and caching.** Drop-in components that move LangGraph's hot paths (checkpoint persistence, state merging, executor reuse and LLM response caching) into Rust.

> **Status:** Checkpoint and state-update speedups are being re-measured against LangGraph's own `InMemorySaver` and `SqliteSaver` on real checkpoints ([#13](https://github.com/neul-labs/fast-langgraph/issues/13)). The shim is tested with LangGraph 1.0.5 and 1.1.10; newer releases are not yet covered by CI ([#15](https://github.com/neul-labs/fast-langgraph/issues/15)).

**Links:** [Website](https://fast-langgraph.neullabs.com) · [Docs](https://docs.neullabs.com/fast-langgraph) · [GitHub](https://github.com/neul-labs/fast-langgraph)

## Why Fast-LangGraph?

LangGraph is great for building AI agents, but production workloads often hit performance bottlenecks:
- **Checkpoint serialization** - Python's deepcopy is slow for complex state
- **State management at scale** - High-frequency updates accumulate overhead
- **Repeated LLM calls** - Identical prompts waste API costs

Fast-LangGraph solves these by reimplementing critical paths in Rust while maintaining full API compatibility.

## Install

```bash
pip install fast-langgraph
```

or

```bash
uv add fast-langgraph
```

### Verifying Releases

Every tagged release ships with signed build provenance, signed SBOM attestations, and CycloneDX JSON SBOMs (`fast-langgraph-rust.cdx.json` and `fast-langgraph-python.cdx.json`) attached to the [GitHub Release](https://github.com/neul-labs/fast-langgraph/releases), alongside PEP 740 attestations on PyPI.

Verify any downloaded wheel or source archive with the GitHub CLI:

```bash
# Verify build provenance
gh attestation verify <file> --repo neul-labs/fast-langgraph

# Verify CycloneDX SBOM attestations
gh attestation verify <file> --repo neul-labs/fast-langgraph --predicate-type https://cyclonedx.org/bom
```

## Acceleration Modes

Fast-LangGraph offers two types of acceleration:

### Automatic Acceleration (via Shim)

Enable transparent acceleration with a single environment variable or function call. No code changes required to your existing LangGraph application.

```bash
# Option 1: Environment variable (recommended for production)
export FAST_LANGGRAPH_AUTO_PATCH=1
python your_app.py
```

```python
# Option 2: Explicit patching at startup
import fast_langgraph
fast_langgraph.shim.patch_langgraph()

# Your existing LangGraph code runs faster automatically
```

**What gets accelerated automatically:**

| Component | Description |
|-----------|-------------|
| Executor Caching | Reuses ThreadPoolExecutor across invocations |
| apply_writes | Rust-based channel batch updates |

Speedup figures for automatic mode are being re-measured on current LangGraph releases ([#13](https://github.com/neul-labs/fast-langgraph/issues/13)).

Check acceleration status:
```python
import fast_langgraph
fast_langgraph.shim.print_status()
```

### Manual Acceleration (Explicit Usage)

For maximum performance, use Rust components directly. These require small code changes but provide the largest speedups.

```python
from fast_langgraph import (
    RustSQLiteCheckpointer,  # Rust-backed SQLite checkpointing
    cached,                   # LLM response caching
    langgraph_state_update,   # Fast state merging
)
```

| Component | Speedup | When to Use |
|-----------|---------|-------------|
| `RustSQLiteCheckpointer` | Being re-measured ([#13](https://github.com/neul-labs/fast-langgraph/issues/13)) | State persistence |
| `@cached` decorator | **~10x** (simulated LLM calls, 90% hit rate) | Repeated LLM calls |
| `langgraph_state_update` | Being re-measured ([#13](https://github.com/neul-labs/fast-langgraph/issues/13)) | High-frequency state updates |

## Quick Start

### 1. Automatic Acceleration (Easiest)

```python
# At the top of your application
import fast_langgraph
fast_langgraph.shim.patch_langgraph()

# Rest of your code unchanged
from langgraph.graph import StateGraph
# ...
```

### 2. Fast Checkpointing (Biggest Impact)

Drop-in replacement for LangGraph's SQLite checkpointer:

```python
from fast_langgraph import RustSQLiteCheckpointer

# Rust-backed replacement for the default SQLite checkpointer
checkpointer = RustSQLiteCheckpointer("state.db")
graph = graph.compile(checkpointer=checkpointer)
```

### 3. LLM Response Caching

Cache LLM responses to avoid redundant API calls:

```python
from fast_langgraph import cached

@cached(max_size=1000)
def call_llm(prompt):
    return llm.invoke(prompt)

# First call: hits the API (~500ms)
response = call_llm("What is LangGraph?")

# Second identical call: returns from cache (~0.01ms)
response = call_llm("What is LangGraph?")

# Check cache statistics
print(call_llm.cache_stats())
# {'hits': 1, 'misses': 1, 'size': 1}
```

### 4. Optimized State Updates

Efficient state merging for high-frequency updates:

```python
from fast_langgraph import langgraph_state_update

new_state = langgraph_state_update(
    current_state,
    {"messages": [new_message]},
    append_keys=["messages"]
)
```

### 5. Performance Profiling

Find bottlenecks with minimal overhead:

```python
from fast_langgraph.profiler import GraphProfiler

profiler = GraphProfiler()

with profiler.profile_run():
    result = graph.invoke(input_data)

profiler.print_report()
```

## Performance

### Rust's Key Strengths

Checkpoint serialization, sustained state updates and end-to-end graph execution are being re-benchmarked against LangGraph's `InMemorySaver` and `SqliteSaver` on real checkpoint data, with dates and versions recorded ([#13](https://github.com/neul-labs/fast-langgraph/issues/13)). Earlier figures in [BENCHMARK.md](BENCHMARK.md) compared against `copy.deepcopy` and are no longer quoted here.

### All Features

| Feature | Performance | Use Case |
|---------|-------------|----------|
| LLM Response Caching | ~10x speedup (simulated LLM calls, 90% hit rate) | Repeated prompts, RAG |
| Function Caching | 1.6x speedup | Expensive computations |
| LangGraph State Update | 1.4 us/op | High-frequency updates |

> **Note**: Rust excels at complex state operations. For simple dict operations, Python's built-in dict (implemented in C) is already highly optimized. See [BENCHMARK.md](BENCHMARK.md) for detailed results.

## Requirements

- Python 3.10+
- Tested with LangGraph 1.0.5 and 1.1.10; newer releases are not yet covered by CI ([#15](https://github.com/neul-labs/fast-langgraph/issues/15))

## Documentation

Authoritative docs live under [`documentation/docs/`](documentation/docs/index.md) and power the MkDocs site.

- [Getting Started](documentation/docs/getting-started/quickstart.md) - Installation + first run
- [User Guide](documentation/docs/user-guide/overview.md) - Automatic/manual acceleration details
- [API Reference](documentation/docs/reference/api.md) - Python + Rust surface area
- [Architecture](documentation/docs/development/architecture.md) - Internal design + trade-offs
- [Contributing](documentation/docs/development/contributing.md) - Tooling, tests, and release flow

## Project Metadata

- **Maintainer:** Neul Labs (<contact@neullabs.com>)
- **Website:** https://fast-langgraph.neullabs.com
- **Documentation:** https://docs.neullabs.com/fast-langgraph
- **Repository:** https://github.com/neul-labs/fast-langgraph
- **License:** MIT

## Examples

See the [examples/](examples/) directory for complete working examples:
- `function_cache_example.py` - Caching patterns
- `profiler_example.py` - Performance analysis
- `state_merge_example.py` - State manipulation

## Contributing

Contributions welcome! See [documentation/docs/development/contributing.md](documentation/docs/development/contributing.md) for setup instructions.

## Part of the Neul Labs toolchain

Fast-LangGraph is part of the Neul Labs accelerators family. Explore the rest of the toolchain from [Neul Labs](https://www.neullabs.com):

| Project | What it does |
|---------|--------------|
| [fast-litellm](https://fast-litellm.neullabs.com) | Drop-in Rust acceleration for LiteLLM. |
| [fast-crewai](https://fast-crewai.neullabs.com) | Drop-in Rust acceleration for CrewAI. |
| [fast-axolotl](https://fast-axolotl.neullabs.com) | Rust extensions for Axolotl fine-tuning — streaming data loading, hashing and packing. |
| [fastagentic](https://fastagentic.neullabs.com) | Build agents with any framework; ship them with FastAgentic. |

## License

MIT
