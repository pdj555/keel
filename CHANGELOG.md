# Changelog

All notable changes to keel are documented here. Format loosely follows
[Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Added
- A baseline can have more trials than each run: `keel run --trials 50 --update-baseline` once, then `keel run --trials 10`. It was refused, so a better baseline meant paying for more runs on every build. In a simulated suite of 20 cases, a fall from 95% to 50% in one case now fails 66% of builds, up from 45%, for the same runs per build. The false-alarm limit has not changed.
- `baseline_trials` on `assert_no_regression`. It warns if the saved baseline has fewer.

### Changed
- A run whose `--trials` differs from the baseline's is compared, not refused. Fewer trials catch less. One run is still never compared to several.
- Saving a smaller baseline over a bigger one says so.
- `assert_no_regression` reads the baseline before it calls the agent, so one it can't use costs nothing.

## [0.5.0]

### Added
- keel names each case and check that is not in the baseline, because nothing compares it yet: in `keel run`, `keel diff`, their Markdown and JSON, `Diff.added`, and a warning from `assert_no_regression`.
- The Markdown report, and so the GitHub job summary, shows the answer behind each failure. `Report.failed_answers()` returns them.
- The Action needs no inputs. It runs `agent_suite.py` and compares it to the baseline beside it.
- A baseline path can be a `pathlib.Path`.

### Changed
- A run in which no case works is not saved as the baseline. A forgotten API key used to save one that any broken agent would pass.
- Saving a baseline names the cases that already fail in it, because nothing protects them.
- `assert_no_regression` fails in CI when there is no baseline. It used to save one there and pass, every time.
- Two trials are refused, because even a case that breaks completely can't be shown to have changed.
- With trials, a case that breaks in a steady suite is caught sooner. At 10 trials, a fall from 95% to 50% is caught 63% of the time, up from 45%. The false-alarm limit has not changed.
- A new case or check never fails the build. It could, in a small suite, by lowering the overall score.
- With `concurrency` above 1, checks run in threads, so they must be thread-safe.
- The Action exits 2, not 1, when the baseline is missing.

### Fixed
- A judge is not called when the agent crashed.
- keel always runs the suite file as it is now. An edit of the same size made within a second of the last run was missed, and the old agent was tested.
- A slow check, such as a judge, no longer holds up the other agent calls. Eight at once used to be judged one at a time, answers looked slow, and good ones were counted as timeouts.
- A check keeps the name you gave it. One that returned a `CheckOutcome`, as a judge does, was reported under the outcome's name, so two judges were merged into `llm_judge`. If your baseline has `llm_judge` in it, save it again.
- A judge's reply without a score from 0 to 1 is reported as that, with the reply. It looked like a score of 0.
- `not_contains` with nothing banned passes. It failed.
- A `|` or a line break in a check's detail no longer breaks the Markdown table.

## [0.4.0]

### Added
- `keel init` writes a starter suite.
- `keel run` needs no paths. It runs `agent_suite.py` and compares it to the baseline beside it, if there is one. `--update-baseline` saves that file.
- `keel run` shows the answer behind each failure, and counts finished runs on a terminal.
- `keel diff before.json after.json` compares two saved runs without calling the agent.
- `keel run --case NAME` runs one case and prints the whole answer, or the traceback.
- `keel run --save FILE` keeps a run, with or without a baseline.
- `keel run --json` and `keel diff --json`. Only the result goes to stdout; anything your suite prints goes to stderr.
- `keel run --require-baseline` fails when there is no baseline.
- A mistyped command or option says which one you meant.
- `Diff.to_dict()`.
- `timeout` on the GitHub Action.
- Python 3.14 and 3.15 are tested.
- Docs at [keel.pdj.dev/docs](https://keel.pdj.dev/docs). Every example in them runs in the tests.

### Changed
- `keel run` names each failed case and check. It used to print only the count.
- `keel demo` shows both runs, case by case.
- `--trials` defaults to what the baseline used, in the CLI and the Action.
- A trial count that does not match the baseline stops the run before the agent is called, not after.
- The overall score, and the test across all cases, are listed as regressions only when no single case explains them. What fails the gate has not changed.
- The Action runs Python 3.14 unless told otherwise.

### Fixed
- Exit 1 now always means a regression. A suite that raised, an unreadable baseline or mismatched trials also exited 1; they exit 2.
- An agent or check that calls `sys.exit(0)` fails its case. It used to end the run with exit 0, which passed the gate.
- A suite can import modules beside it and in the current directory. The `keel` command could import neither.
- Control codes in an agent's answer are not sent to the terminal.

## [0.3.0] - 2026-12-16

The PyPI upload failed, so this version installs from its tag.

### Added
- `trials`: run each case several times and compare pass counts with exact
  tests (Fisher per case, a stratified test across cases, Tarone's correction).
  On 20 cases passing 80 to 100% of the time, false alarms on an unchanged
  agent fall from 78% to 1.9%. `Report.pass_hat_k` reports pass^k.
- Async agents: `async def` agents are awaited. They used to be scored as an
  unawaited coroutine.
- `concurrency` and `timeout` on `Suite.evaluate`, `assert_no_regression` and
  `keel run`; `concurrency` on the Action. A timed-out run fails its case and
  can't stall the rest or keep the process alive. `Suite.aevaluate` for code
  already in an event loop.
- `keel demo` and `keel --version`. `uvx --from keel-evals keel demo` needs no
  clone, key or network.
- `keel.keyed_rows`: check extracted records by ID, values and context.
- `py.typed`.
- SECURITY.md. CI runs zizmor, pip-audit, ruff's security rules and pyright.
- Release workflow: Trusted Publishing with PEP 740 attestations, no token.

### Changed
- Diffs say what broke in one line per case: `reset: correct broke`.
- The LLM judge fences the answer under review as data and accepts only
  `<score>X</score>` or a bare number in 0..1. Other replies score 0.
- A check that returns NaN fails. An explicit `CheckOutcome(score=0.0)` on a
  pass stays 0.0; it used to read as 1.0.
- A crashed run never passes, even if every check passes on its empty output.
- `compare` rejects an `alpha` outside (0, 1) and a baseline whose trial count
  differs from the run's, which would silently weaken the test.
- A score drop of exactly `threshold` is not a regression.
- Every GitHub Action is pinned to a commit SHA. Version and SPDX license
  metadata are defined once.

### Removed
- `checks.within`, `checks.similarity` and `Report.to_html`. Write the check
  inline; `report.to_markdown()` remains.
- The judge no longer rescales 0..10 or 0..100 replies.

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
