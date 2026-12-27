# keel

A regression gate for LLM agents. It fails the build when one case breaks, even if the average holds.

```console
$ uvx --from keel-evals keel demo
Two versions of a scripted agent, run on the same two cases.

                  before  after
  password-reset  passes  fails
  cancel-plan     fails   passes
  pass rate       50%     50%

The average did not move. keel compares each case:

FAIL: 1 regression
  password-reset: on_topic broke
next: try it on your agent with `keel init`
```

It needs no key, and no model runs.

## Start

```bash
pip install keel-evals
```

```bash
keel init                   # write agent_suite.py
keel run --update-baseline  # run it and save the baseline
keel run                    # run it again and compare
```

`agent_suite.py` holds three things: your agent, the checks and the cases.

```python
import keel
from my_app import agent  # any function that takes the input and returns an answer

suite = keel.Suite("support-agent")


@suite.check
def on_topic(case, result):
    return keel.contains(result.text, case.expected)


cases = [
    keel.Case("How do I reset my password?", name="reset", expected="reset password"),
    keel.Case("How do I cancel my plan?", name="cancel", expected="cancel plan"),
]
```

The build fails if a check that passed now fails, a score drops, the agent crashes, or a case is removed.

## In CI

```yaml
- uses: actions/checkout@v7
- uses: pdj555/keel@v0.4.0
  with:
    suite: agent_suite.py
    baseline: agent_baseline.json
```

Or call [`keel.assert_no_regression`](https://keel.pdj.dev/docs/ci#pytest) from pytest.

## Agents that vary

A model can answer the same question two ways, and one unlucky answer looks like a regression. `keel run --trials 10` runs each case ten times and compares how often it passed. Over 2,000 simulations of 20 cases, an agent that had not changed failed the build 77% of the time with one run per case, and 2% with ten. [Run them yourself](https://github.com/pdj555/keel/blob/main/docs/rates.py).

## Docs

- [Your first gate](https://keel.pdj.dev/docs/start)
- [Write a suite](https://keel.pdj.dev/docs/suites)
- [What fails the build](https://keel.pdj.dev/docs/baselines)
- [Agents that vary](https://keel.pdj.dev/docs/trials)
- [Grade with a model](https://keel.pdj.dev/docs/judges)
- [Block the merge](https://keel.pdj.dev/docs/ci)
- [Command line](https://keel.pdj.dev/docs/cli) and [Python](https://keel.pdj.dev/docs/python) reference

Your suite is trusted code, and the agent's output is not. See [SECURITY.md](https://github.com/pdj555/keel/blob/main/SECURITY.md).

MIT license.
