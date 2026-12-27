# keel

A regression gate for LLM agents. It fails the build when one case breaks, even if the average holds.

```console
$ uvx --from https://github.com/pdj555/keel/archive/v0.4.0.tar.gz keel demo
Pass rate: 50% before, 50% after
FAIL: 1 regression
  password-reset: on_topic broke
$ echo $?
1
```

Same pass rate before and after. One case got fixed and password reset broke. keel compares every case and every check against a committed baseline, so the broken one blocks the merge. No API key, no network, no clone.

```bash
# zero dependencies
pip install "keel-evals @ https://github.com/pdj555/keel/archive/v0.4.0.tar.gz"

# plus the Anthropic and OpenAI SDKs for judges
pip install "keel-evals[all] @ https://github.com/pdj555/keel/archive/v0.4.0.tar.gz"
```

[Read the docs](https://keel.pdj.dev), or start with `keel init`.

## Use

```python
import keel

suite = keel.Suite("support-agent")

@suite.check
def on_topic(case, result):
    return keel.contains(result.text, case.expected)

@suite.check(name="no_tool_errors")
def clean(case, result):
    return result.tool_errors == 0

cases = [
    keel.Case("reset my password", expected="reset password", name="reset"),
    keel.Case("cancel my plan", expected="cancel plan", name="cancel"),
]

report = suite.evaluate(cases, my_agent)
report.save("baseline.json")                     # today's behavior

diff = keel.compare("baseline.json", suite.evaluate(cases, my_agent))
assert diff.ok, diff.summary()
```

An agent is any callable: a function, an `async def`, a LangGraph graph behind a function. A check is any `(case, result) -> bool | float | CheckOutcome`. An agent that raises or times out fails its case with the error attached; it never crashes the run.

To see inside the agent, accept a second argument and log to it:

```python
def my_agent(query, rec):
    rec.llm(tokens=resp.usage.total_tokens)
    rec.tool("search", ok=True, ms=120)
    return answer
```

## Sampled agents

At temperature above zero, one run against one run is a coin toss. Run each case several times and keel compares pass counts with exact tests: Fisher's per case, a stratified test pooled across cases, and Tarone's correction so the chance an unchanged agent fails stays under `alpha` (default 0.05).

```python
report = suite.evaluate(cases, agent, trials=10)
```

On 20 cases that each pass 80 to 100% of the time:

| | false alarms on an unchanged agent | catches |
|---|---|---|
| one run each | 77% | |
| `trials=10` | 2.1% | a 15-point drop across every case, 98% of the time |
| `trials=20` | 2.2% | one case falling from 95% to 30%, 99% of the time |

These come from 2,000 seeded simulations in [`docs/rates.py`](https://github.com/pdj555/keel/blob/main/docs/rates.py), and [`tests/test_trials.py`](https://github.com/pdj555/keel/blob/main/tests/test_trials.py) checks smaller ones on every change.

## Speed

Calls run one at a time by default, which is safe for agents that are not thread-safe. Raise `concurrency` when yours is, or is async. Set `timeout` so a hung call counts as a crash instead of stalling CI.

```python
report = suite.evaluate(cases, agent, trials=10, concurrency=16, timeout=60)
```

40 cases at 250 ms each: 10.0 s at `concurrency=1`, 1.25 s at 8, 0.25 s at 40.

## Judges

For qualities a string match can't see, grade with a model. keel makes no network calls of its own; bring any `model(prompt) -> text`, or a built-in adapter:

```python
judge = keel.llm_judge(keel.providers.anthropic(), rubric="correct and specific", passing=0.7)

@suite.check(name="quality")
def quality(case, result):
    return judge(case, result)
```

`keel.providers.panel(anthropic(), openai(), xai())` takes the median of several vendors. `openrouter("provider/model")` reaches the rest. The answer under review is fenced as data, and the grader must reply with `<score>0.8</score>` or a bare number in 0..1; anything else, a refusal or an error, scores 0. Pin model ids in CI.

## CI

pytest:

```python
def test_agent_does_not_regress():
    keel.assert_no_regression(suite, cases, agent, "tests/agent_baseline.json", trials=10)
```

The first run writes the baseline. Accept an intended change with `KEEL_UPDATE_BASELINE=1 pytest`.

CLI:

```bash
keel init                                              # write a starter suite
keel run suite.py --baseline baseline.json --trials 10 # save a baseline, then compare to it
keel run suite.py --case reset                         # run one case and show the answer
keel diff before.json after.json                       # compare two saved runs
```

Exit 1 always means a regression. A broken suite or a missing file exits 2. Use `--require-baseline` in CI so a mistyped path fails instead of starting over, and `--json` for a result another program can read.

GitHub Action, which refuses to run without a committed baseline and writes the report to the job summary:

```yaml
- uses: actions/checkout@v6
- uses: pdj555/keel@v0.4.0
  with:
    suite: tests/agent_suite.py
    baseline: tests/agent_baseline.json
```

A removed case or check fails the gate, as does any check that went from pass to fail, whatever the average did. Name cases if they may be reordered; unnamed cases match by position.

## Security

Your suite is trusted code; agent output is not. See [SECURITY.md](https://github.com/pdj555/keel/blob/main/SECURITY.md).

## License

MIT
