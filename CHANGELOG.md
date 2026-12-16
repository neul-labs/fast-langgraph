# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
See [SUPPORT.md](SUPPORT.md) for the versioning, LangGraph/Python compatibility, and deprecation policy.

## [Unreleased]

### Added

- CI dependency and licence auditing using `cargo deny` for Rust crates and `pip-audit` for locked Python dependencies ([#42](https://github.com/neul-labs/fast-langgraph/pull/42)).
- Repository governance documents: `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `SUPPORT.md`, and `CHANGELOG.md`.
- Expanded MkDocs documentation site under `documentation/`.

### Changed

- Standardized README and package metadata to the canonical Neul Labs identity and updated MkDocs navigation.
- Corrected README performance and LangGraph compatibility statements to reflect currently tested versions (LangGraph `1.0.5` and `1.1.10`) while benchmarks and CI coverage are updated ([#13](https://github.com/neul-labs/fast-langgraph/issues/13), [#15](https://github.com/neul-labs/fast-langgraph/issues/15)).
- Updated locked Python dependencies including `langgraph-checkpoint` (`2.1.2` -> `4.1.1`, [#11](https://github.com/neul-labs/fast-langgraph/pull/11)), `pymdown-extensions` (`10.21.2` -> `10.21.3`, [#9](https://github.com/neul-labs/fast-langgraph/pull/9)), and `idna` (`3.13` -> `3.15`, [#8](https://github.com/neul-labs/fast-langgraph/pull/8)).

### Removed

- Dropped Python 3.9 support following its upstream end of life; minimum required Python version is now `>=3.10`.

## [0.1.15] - 2026-05-06

### Security

- Updated `uv.lock` and dependency pins with security patches:
  - `langchain-core` serialization injection fix (CRITICAL).
  - `langgraph-checkpoint` `4.0.3` `JsonPlusSerializer` RCE fix (HIGH).
  - `orjson` `3.11.9` deeply nested JSON recursion fix (HIGH).
  - `urllib3` decompression-bomb bypass fix (MEDIUM).
  - `pygments` `2.19.2` -> `2.20.0` ReDoS fix in GUID regex (LOW).

## [0.1.14] - 2026-05-06

### Changed

- Bumped Rust `bytes` crate from `1.10.1` to `1.11.1`.

### Fixed

- Added PyO3 `generate-import-lib` feature in `Cargo.toml` to resolve Windows abi3 wheel build failures.

## [0.1.13] - 2026-05-06

### Changed

- Updated core Rust modules (`src/core/`, `src/checkpoint.rs`, `src/python.rs`) and streamlined shim tests.
- Added automated git tagging on version bumps in CI workflows.

### Fixed

- Added `__repr__` to `_CachedWrapper` to fix `test_decorator_repr`.
- Fixed Rust formatting and Python `mypy` CI checks (including `.venv` exclusion and `--no-site-packages`).
- Fixed Windows wheel build by enabling PyO3's `generate-import-lib` feature.

## [0.1.12] - 2026-01-05

*Note: Versions `0.1.3` through `0.1.11` were not published as tagged GitHub releases; `v0.1.12` directly follows `v0.1.2`.*

### Added

- Added MkDocs documentation site (`documentation/`) covering installation, quickstart, user guides, API reference, architecture, benchmarks, and contributing.

### Changed

- Switched package version in `pyproject.toml` to dynamic versioning sourced from `Cargo.toml`.

## [0.1.2] - 2025-12-10

### Fixed

- Fixed macOS wheel build configuration in the release publish workflow.

## [0.1.0] - 2025-12-10

### Added

- Initial release of `fast-langgraph` with pre-built wheels for Linux, macOS, and Windows.
- Rust-backed SQLite checkpointer (`RustSQLiteCheckpointer`).
- LLM and function response caching (`@cached`).
- Fast state merging (`langgraph_state_update`) and channel implementations.
- Graph performance profiler (`GraphProfiler`).
- Automatic LangGraph acceleration shim (`fast_langgraph.shim.patch_langgraph()` and `FAST_LANGGRAPH_AUTO_PATCH=1`) for executor caching and `apply_writes`.
- LangGraph compatibility test harness (`scripts/test_compatibility.py`) and compatibility report (`COMPATIBILITY.md`).

[Unreleased]: https://github.com/neul-labs/fast-langgraph/compare/v0.1.15...HEAD
[0.1.15]: https://github.com/neul-labs/fast-langgraph/compare/v0.1.14...v0.1.15
[0.1.14]: https://github.com/neul-labs/fast-langgraph/compare/v0.1.13...v0.1.14
[0.1.13]: https://github.com/neul-labs/fast-langgraph/compare/v0.1.12...v0.1.13
[0.1.12]: https://github.com/neul-labs/fast-langgraph/compare/v0.1.2...v0.1.12
[0.1.2]: https://github.com/neul-labs/fast-langgraph/compare/v0.1.0...v0.1.2
[0.1.0]: https://github.com/neul-labs/fast-langgraph/releases/tag/v0.1.0
