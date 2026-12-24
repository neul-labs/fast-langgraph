# CLAUDE.md

This file provides guidance to Claude Code when working in this repository.

## Project overview

Fast LangGraph is a Rust/Python implementation of selected LangGraph components. It provides an automatic acceleration shim and explicit APIs for using Rust-backed functionality.

The repository contains the Rust extension in `src/` and its Python integration package in `fast_langgraph/`. The implementation is maintained in this repository; there is no required checkout at a developer-specific local path.

## Architecture

### Rust implementation

- `src/lib.rs`: extension entry point and module exports.
- `src/python.rs`: PyO3 bindings exposed to Python.
- `src/core/`: core graph building blocks, including channels, edges, executor, nodes and state.
- `src/pregel.rs`, `src/pregel_loop.rs`, `src/pregel_node.rs` and `src/pregel_algo.rs`: Pregel execution components.
- `src/channel_manager.rs`, `src/channels.rs` and `src/fast_channels.rs`: channel implementations and management.
- `src/checkpoint.rs`, `src/checkpoint_sqlite.rs` and `src/rust_checkpoint.rs`: checkpointing implementations.
- `src/executor.rs`, `src/function_cache.rs` and `src/llm_cache.rs`: execution and caching components.
- `src/graph.rs`, `src/hybrid.rs`, `src/state_merge.rs`, `src/send.rs` and `src/stream_output.rs`: graph, hybrid integration, state updates, send operations and stream output.

### Python integration

- `fast_langgraph/__init__.py`: package exports.
- `fast_langgraph/shim.py`: automatic integration with LangGraph.
- `fast_langgraph/accelerator.py`: Python-facing acceleration helpers.
- `fast_langgraph/optimizations.py`: optimization entry points.
- `fast_langgraph/executor_cache.py` and `fast_langgraph/cache_decorator.py`: caching helpers.
- `fast_langgraph/algo_shims.py`: algorithm integration shims.
- `fast_langgraph/checkpoint_wrapper.py`: checkpoint integration.
- `fast_langgraph/profiler.py`: profiling utilities.

The pure Rust core modules are under `src/core/`. Do not refer contributors to a local `~/rust-pregel` checkout.

## Development setup

Install the project dependencies:

```bash
uv sync --all-extras
```

Build and install the Python extension into the active environment:

```bash
uv run maturin develop
```

Build the Rust crate:

```bash
cargo build
```

## Tests

Run the Rust test suite:

```bash
cargo test
```

Run Rust tests without the default features:

```bash
cargo test --no-default-features
```

Run the Python tests:

```bash
uv run pytest tests/
```

Run the integration-marked tests:

```bash
uv run pytest -m integration
```

Run the compatibility script:

```bash
uv run python scripts/test_compatibility.py --keep
```

Some tests require a built extension, optional dependencies, or external services. Check the relevant test markers and fixtures before interpreting a failure as a regression.

## Formatting and linting

Format Rust code:

```bash
cargo fmt --check
```

Run Rust lint checks:

```bash
cargo clippy -- -D warnings
```

Run Python lint checks:

```bash
uv run ruff check fast_langgraph/ tests/ examples/
```

## Acceleration modes

### Automatic acceleration

The shim can be enabled with the environment variable:

```bash
export FAST_LANGGRAPH_AUTO_PATCH=1
```

Or invoked explicitly:

```python
import fast_langgraph

fast_langgraph.shim.patch_langgraph()
```

The shim applies supported function-level integrations. Direct class patching for `CompiledStateGraph` is disabled because of PyO3 and Python type-checking compatibility constraints. Consult the implementation and current tests before changing patch behavior.

### Explicit APIs

The package also exposes Rust-backed helpers and caching/checkpointing APIs for direct use. Check `fast_langgraph/__init__.py` and the relevant module documentation for the current public names and supported behavior.

## Performance claims

Do not add fixed speedup, latency, or memory-reduction figures to documentation unless they are supported by reproducible benchmark results for the stated workload and environment. Performance varies with graph shape, dependencies, hardware and configuration. Use the benchmark scripts and report the exact setup when discussing measurements.

## Testing strategy

The repository uses Rust unit tests, Python package and integration tests, compatibility tests and benchmark scripts. For a change, run the narrowest relevant tests first, then the broader suite when practical. Report commands that were actually run and their outcomes; do not imply that unrun checks passed.
