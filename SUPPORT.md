# Support & Versioning Policy

This document describes how `fast-langgraph` is versioned, which versions of `fast-langgraph`, LangGraph, and Python are supported, and how deprecations are handled.

For security vulnerability reporting and backport scope, see [SECURITY.md](SECURITY.md).
For release history, see [CHANGELOG.md](CHANGELOG.md).

## Versioning Policy (SemVer for `0.x`)

`fast-langgraph` follows [Semantic Versioning 2.0.0](https://semver.org/). While the project is in `0.x` (pre-1.0):

- **Patch releases (`0.x.y`)**: Bug fixes, security patches, build/wheel fixes, and compatibility updates for new LangGraph patch releases. Patch releases do not introduce intentional breaking changes to the public Python API.
- **Minor releases (`0.x.0`)**: New features, performance or architectural changes, and potentially breaking changes to public APIs, shim behavior, or minimum supported Python/LangGraph versions. Any breaking changes are documented in [CHANGELOG.md](CHANGELOG.md).
- **Major release (`1.0.0`)**: Once `1.0.0` is released, breaking changes will only occur in major versions (`X.0.0`).

### Supported `fast-langgraph` Releases

Only the **latest `0.x.y` release** (and `main`) receives active bug fixes, compatibility updates, and security patches. Earlier `0.x` releases do not receive backports unless explicitly noted.

## Supported LangGraph Versions

Because `fast-langgraph`'s automatic shim (`fast_langgraph.shim.patch_langgraph()` / `FAST_LANGGRAPH_AUTO_PATCH=1`) patches internal LangGraph functions such as `apply_writes`, production deployments should pin both `fast-langgraph` and `langgraph` to a tested combination.

| `fast-langgraph` version | Status | Tested LangGraph versions | Supported Python versions |
|--------------------------|--------|---------------------------|---------------------------|
| `main` (next release) | Active development | `1.0.5`, `1.1.10` | `3.10` – `3.13` |
| `0.1.13` – `0.1.15` | Latest release (`0.1.15`) | `1.0.5`, `1.1.10` | `3.9` – `3.13` (3.9 dropped after `0.1.15`) |
| `0.1.0` – `0.1.12` | End of support | `1.0.x` | `3.9` – `3.13` |

- **Package metadata**: Optional extras in `pyproject.toml` declare `langgraph>=0.1.0` to avoid overly restrictive dependency resolution.
- **CI verification**: Compatibility against upstream LangGraph is checked with `scripts/test_compatibility.py`, which generates [COMPATIBILITY.md](COMPATIBILITY.md). Newer LangGraph releases beyond `1.1.10` (such as `1.2+` / `1.3.x`) are not yet covered by CI (tracked in [#15](https://github.com/neul-labs/fast-langgraph/issues/15)).
- **Standalone components**: Manual components (`RustSQLiteCheckpointer`, `@cached`, `langgraph_state_update`, `GraphProfiler`) do not monkey-patch LangGraph internals and are generally less sensitive to upstream LangGraph minor releases than the automatic shim.

## Python Version Support

`fast-langgraph` follows the official [Python release cycle and upstream EOL schedule](https://devguide.python.org/versions/):

- **Current minimum**: Python `3.10` (`requires-python = ">=3.10"` in `pyproject.toml`), tested on **Python 3.10, 3.11, 3.12, and 3.13** in CI.
- **EOL policy**: Support for a Python minor version may be dropped in the first release after it reaches upstream end of life (or if upstream CI runners or supported LangGraph versions drop it). Python 3.9 reached EOL in October 2025 and was dropped on `main` following `v0.1.15`.
- **New Python releases**: Support for newly released Python minor versions is added once PyO3, maturin, and LangGraph publish compatible wheels/releases.

## Deprecation Policy

When a public API, configuration option, or environment variable is deprecated:

1. **Warning**: The deprecated interface emits a Python `DeprecationWarning` pointing to the replacement (where applicable).
2. **Documentation**: The deprecation and migration path are recorded under `### Deprecated` in [CHANGELOG.md](CHANGELOG.md).
3. **Notice period**:
   - **During `0.x`**: Deprecated features remain available for at least **one minor release** and **30 days** before removal, unless an urgent security issue or an upstream LangGraph internal change makes keeping the interface infeasible.
   - **From `1.0.0` onward**: Deprecated features remain available until the next major release, with at least **90 days** of notice.
