# Changelog

All notable changes to keel are documented here. Format loosely follows
[Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

## [0.3.0] - 2026-12-16

First release on PyPI: `pip install keel-evals`.

### Added
- `keel demo`: the hidden-regression demo ships inside the package, so
  `uvx --from keel-evals keel demo` shows the gate catching a regression with no
  clone, key or network. Exits 1. `--json` prints the evidence.
- `keel --version`.
- `keel.keyed_rows`: check extracted records by ID against expected values and
  their context (for example, the filing date a number came from).
- Release workflow: builds once, checks the metadata, installs the wheel into a
  clean environment and runs the demo, then publishes to PyPI by Trusted
  Publishing with signed attestations. No stored token.

### Changed
- The GitHub Action verifies consumer outcomes and never overwrites caller files.
- Version is defined once, in `keel/__init__.py`. License metadata is SPDX.

### Added
- `trials`: run each case several times (`Suite.evaluate`, `assert_no_regression`,
  `keel run --trials`, Action input). Reports with trials are compared on pass
  counts: Fisher's exact test per case, an exact stratified test across cases,
  and Tarone's correction so an unchanged agent fails the gate at most `alpha`
  of the time. On 20 cases passing 80 to 100% of the time, false alarms drop
  from 80% to 1.5%.
- `Report.pass_hat_k`: the share of cases that passed every trial.

### Changed
- A crashed run never passes, even if every check passes on its empty output.

## [0.2.0] - 2026-12-07

### Added
- `keel.providers`: judge models for Anthropic (Messages API, server-side refusal
  fallbacks on by default), OpenAI, xAI and OpenRouter (Responses API). Each
  raises on a refusal, an incomplete response or an empty answer, so the judge
  check fails instead of scoring a non-answer. SDKs load only when used; core
  stays dependency-free.
- `keel.providers.panel(...)`: median score across several judges, so one
  model's quirks stop deciding pass/fail.
- `action.yml`: reusable composite GitHub Action. Fails on a missing baseline,
  writes the markdown report to the job summary, exposes a `passed` output.

### Changed
- Distribution renamed to `keel-evals`; `keel` on PyPI belongs to an unrelated
  project. The import name stays `keel`.

### Fixed
- Baseline comparisons detect individual case and check regressions even when
  recoveries elsewhere keep aggregate scores unchanged.
- Removed baseline cases and checks fail the regression gate.

## [0.1.0] - 2026-06-05

First public release.

### Added
- Core model: `Case`, `Result`, `Step`, `Recorder`, `CheckOutcome`.
- `Suite` with decorator-based checks, weighted scoring, framework-agnostic agent
  execution, and crash isolation.
- Composable check helpers: `contains`, `not_contains`, `regex`, `is_json`,
  `within`, `similarity`.
- `Report` with summary, per-check rollup, failures, markdown and HTML rendering,
  and JSON serialization.
- Baselines and regression detection: `Report.save`, `compare`, `Diff` with a CI
  `ok` gate.
- LLM-as-judge checks via `llm_judge` (bring your own model callable).
- `assert_no_regression` drop-in CI gate for pytest.
- `keel` CLI (`keel run suite.py --baseline ...`) and `python -m keel`.
- Example GitHub Action workflow.
