# Changelog

All notable changes to Fast-LangGraph are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Documentation
- Added a LangGraph Server setup example for enabling automatic acceleration and checking patch status.
- Documented `states_equal`, `get_state_diff` and `merge_many_dicts` in the state operations guide and the API reference ([#127](https://github.com/neul-labs/fast-langgraph/issues/127)).
- Updated `CLAUDE.md` to describe the in-repository Rust/Python layout and remove developer-specific paths and unsupported performance figures.
### Security
- Documented that pickle-backed cache and checkpoint data must only be loaded from trusted sources.

### Fixed
- `RustFunctionCache`, `RustTTLCache` and `RustLLMCache` now evict the least recently used entry. A cache with `max_size=0` stores no entries ([#97](https://github.com/neul-labs/fast-langgraph/issues/97)).
- SQLite checkpoints now store the codec per row, so a checkpoint written with `compression="zstd"` reads back correctly from a checkpointer opened without compression. A failed decompression now raises an error naming the codec instead of a confusing MessagePack `Deserialization error`. A failed compression on write raises an error and leaves the existing row unchanged, instead of storing uncompressed bytes under the requested codec ([#100](https://github.com/neul-labs/fast-langgraph/issues/100)).
- `enable_all_optimizations(verbose=False)` is now silent and patches the LangChain executor once via `shim.patch_langgraph(verbose=verbose)`; `patch_langchain_executor()` now takes `verbose: bool = False` ([#72](https://github.com/neul-labs/fast-langgraph/issues/72)).
- Wildcard imports work without the Rust extension, and accessing a Rust-only export explains how to install the extension (#116).
- `RustCheckpointSaver` now follows LangGraph's checkpoint saver contract, so it works with `graph.compile(checkpointer=...)`: `put` accepts `new_versions`, metadata and pending writes are kept, `get` returns the latest checkpoint, and the async methods are implemented. It passes LangGraph's checkpoint conformance suite ([#61](https://github.com/neul-labs/fast-langgraph/pull/61)).
- `@cached` now caches `None` results ([#24](https://github.com/neul-labs/fast-langgraph/pull/24)).
- `patch_langgraph()` no longer prints hard-coded speed-up figures; it only lists the patches it applied ([#62](https://github.com/neul-labs/fast-langgraph/pull/62)).
- `@cached` works on methods; the instance is part of the cache key. A cached callable stored as a class attribute is now bound to the instance too, like a plain function; use `staticmethod` to avoid that ([#118](https://github.com/neul-labs/fast-langgraph/pull/118)).
- `@cached` no longer stores the result of a call that changes its arguments, which could return a stale result later ([#118](https://github.com/neul-labs/fast-langgraph/pull/118)).
- `RustSQLiteLLMCache.contains` now ignores entries older than `max_age_seconds`, so it agrees with `get` ([#106](https://github.com/neul-labs/fast-langgraph/issues/106)).
- `apply_writes_batch` now raises `TypeError` for a write that is not a dictionary, naming its index and type. It used to skip the write, so `(channel, value)` tuples were ignored without an error ([#85](https://github.com/neul-labs/fast-langgraph/issues/85)).

### Added
- `GraphProfiler` accepts an optional OpenTelemetry tracer for run and node spans ([#102](https://github.com/neul-labs/fast-langgraph/issues/102)).
- Tests for LangGraph's Functional API (`@entrypoint`, `@task`) with `RustCheckpointSaver`, with and without the shim ([#125](https://github.com/neul-labs/fast-langgraph/issues/125)).

### Changed
- `RustCheckpointSaver.list()` now reuses the checkpoint record read for metadata filtering instead of fetching it twice ([#104](https://github.com/neul-labs/fast-langgraph/issues/104)).
- Documented executor pool reuse and cleanup in FastAPI and prefork workers (#128).
- Test `RustCheckpointSaver` against `InMemorySaver` for subgraph state, history, interrupt and resume, and verify thread deletion across namespaces ([#111](https://github.com/neul-labs/fast-langgraph/issues/111)).
- CI also tests against the latest LangGraph 1.3.x, alongside the version locked in `uv.lock` ([#63](https://github.com/neul-labs/fast-langgraph/pull/63)).
- CI audits Python and Rust dependencies for advisories and licences ([#42](https://github.com/neul-labs/fast-langgraph/pull/42)).
- `langgraph-checkpoint` updated from 2.1.2 to 4.1.1 ([#11](https://github.com/neul-labs/fast-langgraph/pull/11)).

### Deprecated
- `LANGGRAPH_RS_AUTO_PATCH` is deprecated in favor of `FAST_LANGGRAPH_AUTO_PATCH` and now emits a `DeprecationWarning` when set without the new variable ([#105](https://github.com/neul-labs/fast-langgraph/issues/105)).

### Removed
- Python 3.9 support (end of life).

## [0.1.15] - 2026-05-07

### Security
- Updated locked dependencies with security patches, including `langchain-core` 0.3.85 and `pygments` 2.20.0.

## [0.1.14] - 2026-05-07

### Fixed
- Windows wheels build with PyO3's `generate-import-lib` feature.

### Security
- Updated the `bytes` crate to 1.11.1.

## [0.1.13] - 2026-05-06

### Fixed
- Windows wheel build.
- `repr()` of functions wrapped with `@cached`.
- Type-checking and formatting issues reported by CI.

## [0.1.12] - 2026-01-02

### Added
- Documentation site.

### Changed
- The package version is read from `Cargo.toml` (dynamic version).

## [0.1.2] - 2025-12-10

### Fixed
- macOS build.

## [0.1.0] - 2025-12-10

### Added
- First release: Rust-backed checkpointing, optimized state updates, executor reuse and LLM response caching for LangGraph, with automatic acceleration through a shim and explicit APIs for manual use.

[Unreleased]: https://github.com/neul-labs/fast-langgraph/compare/v0.1.15...HEAD
[0.1.15]: https://github.com/neul-labs/fast-langgraph/compare/v0.1.14...v0.1.15
[0.1.14]: https://github.com/neul-labs/fast-langgraph/compare/v0.1.13...v0.1.14
[0.1.13]: https://github.com/neul-labs/fast-langgraph/compare/v0.1.12...v0.1.13
[0.1.12]: https://github.com/neul-labs/fast-langgraph/compare/v0.1.2...v0.1.12
[0.1.2]: https://github.com/neul-labs/fast-langgraph/compare/v0.1.0...v0.1.2
[0.1.0]: https://github.com/neul-labs/fast-langgraph/releases/tag/v0.1.0
