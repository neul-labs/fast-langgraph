# Contributing

Thanks for your interest in contributing. This project is part of an active development portfolio; APIs and behavior may change between releases. Issues and PRs are welcome.

## Reporting issues

When opening an issue, please include:

- The version (or commit) you're on
- Your platform / language runtime version
- A minimal reproduction
- What you expected vs. what happened

If you have a fix or workaround, mention it — even partial information helps.

## Pull requests

1. **Fork** the repository and create a feature branch from `main`.
2. **Make focused changes**: keep each PR scoped to one logical change.
3. **Add tests** for new behavior or bug fixes when there's a reasonable place to put them.
4. **Run existing tests** locally and ensure they pass.
5. **Write a clear commit message** that explains *why* the change is needed, not just *what* changed.
6. **Open a PR** with a description that covers motivation, approach, and any tradeoffs.

Smaller, well-described PRs are merged faster than large multi-purpose ones.

## Code style

- Match the existing style in the file you're editing.
- If the repo has a formatter or linter configured (`rustfmt`, `black`, `prettier`, etc.), run it before pushing.
- Add type annotations where the language supports them.
- Avoid drive-by reformatting unrelated code in the same PR.

## Tests

- Add tests for new behavior when there's a reasonable place to put them.
- Update tests that the change breaks rather than deleting them; if behavior is genuinely deprecated, document why in the PR.

## Dependency audits

CI checks both halves of the project for vulnerabilities and licence problems:
`cargo deny check` for the Rust crate and `pip-audit` for the locked Python
dependencies. Both fail on any advisory that isn't listed as a known exception.

```bash
# Rust
cargo install cargo-deny
cargo deny check

# Python
uv sync --all-extras
uv export --frozen --all-extras --no-emit-project --no-hashes -o requirements-audit.txt
uvx pip-audit -r requirements-audit.txt
```

Known advisories live in `deny.toml` (`[advisories] ignore`) and
`.github/pip-audit-ignore.txt`, each with a one-line reason it can't be fixed
yet. Delete the entry when the fix lands — that is what keeps the job honest.

## Documentation

- Update the README or docs site (`documentation/`) when public behavior changes.
- New features that are reachable from the public API need at least a one-paragraph note.

## Areas that need help

- Documentation polish and missing examples
- Test coverage on edge cases
- Platform-specific bug reports
- Real-world usage notes

## Code of conduct

- Be respectful and constructive.
- Focus on technical merit.
- Help others learn and improve.
- Don't tolerate harassment.

## Questions

Open an issue tagged `question` if you're unsure about:

- Whether a contribution is in scope
- How to set up the development environment
- Architecture or design decisions
- Whether a feature is planned

For anything else, open an issue or start a thread in [Discussions](https://github.com/neul-labs/fast-langgraph/discussions). Security reports go through [private vulnerability reporting](https://github.com/neul-labs/fast-langgraph/security/advisories/new) (see `SECURITY.md`).

## Releasing

1. Move the `[Unreleased]` entries in `CHANGELOG.md` into a new `## [X.Y.Z] - YYYY-MM-DD` section, update the compare links at the bottom, and bump the version in `Cargo.toml`.
2. Tag `vX.Y.Z` and push the tag (`git tag vX.Y.Z && git push origin vX.Y.Z`).
3. The publish workflow builds the wheels, publishes to PyPI and creates the GitHub Release with that `CHANGELOG.md` section as its notes. If the section is missing, the run stops before PyPI and the release.

## Finding work and getting help

- All open work is on the Neul Labs roadmap board: https://github.com/orgs/neul-labs/projects/1. Each item has a priority (P0 is most urgent) and a size (S is under two hours, M about a day, L several days).
- `good first issue` marks small, self-contained work. `help wanted` means the maintainers would welcome a contribution. `agent-ready` issues name the files involved and have "Done when" criteria, so they suit a coding agent.
- To claim an issue, comment "I'd like to take this". It is yours for 7 days; if there is no pull request or update by then, it is released for someone else. Link it from your pull request with `Fixes #N`.
- Good first issues: https://github.com/neul-labs/fast-langgraph/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22
- We aim to review pull requests within a few days. Small, focused PRs with a test are merged fastest.
- Merged contributions count towards your public contributor profile at [neul-labs/talent](https://github.com/neul-labs/talent).
- Build, test and lint commands for this repository are in `CLAUDE.md`.
- Ask questions in the Q&A category of this repository's [Discussions](https://github.com/neul-labs/fast-langgraph/discussions).
- The organization-wide [contributing guide](https://github.com/neul-labs/.github/blob/main/CONTRIBUTING.md) and [code of conduct](https://github.com/neul-labs/.github/blob/main/CODE_OF_CONDUCT.md) also apply.
- If you'd like ongoing guidance while you contribute, see the [Open Source Mentorship Programme](https://github.com/orgs/neul-labs/discussions/1).
