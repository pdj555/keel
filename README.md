# keel

**A regression gate for LLM agents. It fails the build when one case breaks, even if the average doesn't move.**

```console
$ python examples/hidden_regression.py
Baseline pass rate: 50%
Current pass rate:  50%
Regression gate: FAIL
- case `password-reset` pass True->False, score 1.00->0.00
- case `password-reset`, check `on_topic` pass True->False, score 1.00->0.00
$ echo $?
1
```

Same pass rate before and after. A dashboard of averages calls that a wash: one
case got fixed, password reset quietly broke. keel compares every case and every
check against a committed baseline, so the broken one blocks the merge. That run
needs no API key and no network. Try it:

```bash
git clone https://github.com/pdj555/keel && cd keel
pip install .
python examples/hidden_regression.py   # exits 1: the gate caught the regression
```

Your agent works in the demo. Then you change a prompt, bump a model version, or
refactor a tool, and three weeks later support is on fire and nobody knows which
change did it. Define what "working" means as checks, snapshot it as a baseline,
and gate every change on it.

- **Any agent.** Your agent is any Python callable. LangGraph, the OpenAI Agents SDK, a raw loop.
- **Zero dependencies.** The core is the standard library.
- **Judges from four vendors.** Claude, GPT, Grok and anything on OpenRouter, alone or as a median panel.
- **One line of CI.** A pytest assertion, a CLI that exits non-zero, or a GitHub Action.

```bash
pip install "git+https://github.com/pdj555/keel"         # import keel; zero dependencies
pip install "keel-evals[all] @ git+https://github.com/pdj555/keel"   # plus Anthropic and OpenAI SDKs
```

## Quickstart

```python
import keel

suite = keel.Suite("support-agent")

@suite.check
def on_topic(case, result):
    return keel.contains(result.text, case.expected)

@suite.check(name="no_tool_errors")
def clean(case, result):
    return result.tool_errors == 0

@suite.check(name="not_a_punt", weight=2)
def specific(case, result):
    return keel.not_contains(result.text, ["probably", "let me check"])

cases = [
    keel.Case("reset my password", expected="reset password"),
    keel.Case("cancel my plan", expected="cancel plan"),
]

report = suite.evaluate(cases, my_agent)
print(report.summary())

# lock in today's behavior
report.save("baseline.json")

# later, gate every change against it
diff = keel.compare("baseline.json", suite.evaluate(cases, my_agent))
assert diff.ok, diff.summary()      # drop this line into CI
```

## What a regression looks like

From `examples/quickstart.py`, where v2 of the agent quietly drops its
knowledge-base lookup (output trimmed):

```
support-agent: 100% cases pass (3 cases, score 1.00, 0 crashes)

--- ship a 'small' refactor (agent_v2) and re-check ---

support-agent: 0% cases pass (3 cases, score 0.00, 0 crashes)

## keel diff (REGRESSION)

Overall score `1.00` -> `0.00` (`-1.00`), threshold `0.05`.

**Regressions**
- `on_topic` pass 100%->0%, score 1.00->0.00
- `no_tool_errors` pass 100%->0%, score 1.00->0.00
- `not_a_punt` pass 100%->0%, score 1.00->0.00
- case `case[0]` pass True->False, score 1.00->0.00
...

CI would FAIL here. The refactor regressed the agent.
```

## Sampled agents

At temperature above zero the same input gets different answers, so one run
against one run is a coin toss. On 20 cases that each pass 80 to 100% of the
time, a single-run gate fails an unchanged agent 80% of the time. Run each case
more than once:

```python
report = suite.evaluate(cases, agent, trials=10)
```

keel then compares pass counts. A case fails the gate only when its drop is
significant under Fisher's exact test, and an exact stratified test across all
cases catches a drop spread too thin to show in any one case. Tarone's
correction holds the chance that an unchanged agent fails the gate at or below
`alpha` (default 0.05), however many cases you have. A crash counts as a failed
run. The summary adds pass^k, the share of cases that passed every trial.

On that agent with `trials=10`, false alarms fall to 1.5% and a 15-point drop
across every case is caught 99% of the time. With `trials=20`, one case falling
from 95% to 30% is caught every time. `tests/test_trials.py` replays these
seeded runs. In CI: `assert_no_regression(..., trials=10)`,
`keel run suite.py --trials 10`, or `trials: 10` in the Action.

## How it works

Three plain objects, nothing magic:

- **`Case`** is one input, optionally with an `expected`.
- **`Result`** is what the agent produced, plus a trace: `output`, `steps`,
  `latency_ms`, `tokens`, `tool_errors`, and `crashed`.
- **`Recorder`** is a handle you pass into your agent so it can log tool and LLM
  calls. Use it and keel sees inside the agent. Ignore it and keel still measures
  output, latency, and crashes.

You write **checks**: any function `(case, result) -> bool | float | CheckOutcome`.
keel runs your agent over the cases, applies the checks, and rolls everything into
a weighted **`Report`** you can print, render to markdown or HTML, save, and diff.

A crashing agent never crashes the harness. An exception becomes a failing
`Result` with the traceback attached, which is exactly the signal you want.

## Validate extracted records

Use a case's expected rows to check the values **and** their context. For
example, a number from the wrong filing date is not interchangeable with the
number for the filing you asked for.

```python
@suite.check
def record_evidence(case, result):
    return keel.keyed_rows(result.output, case.expected, key="id")
```

Here `case.expected` is a mapping such as
`{"revenue": {"value": 95061955, "filing": "2026-11-27"}}`. Order does not
matter; duplicate, missing or unknown IDs and mismatched selected fields do.
This does not verify source authenticity. See [the offline example](examples/keyed_evidence.py).

## Works with your stack

keel does not care what is inside the callable. Wrap a LangChain chain, a
LangGraph graph, a raw OpenAI or Anthropic loop, or a CrewAI crew:

```python
def my_agent(query, rec):
    rec.llm(tokens=resp.usage.total_tokens)
    for call in tool_calls:
        rec.tool(call.name, ok=call.succeeded, ms=call.ms)
    return final_answer
```

## Subjective quality: LLM-as-judge

Some qualities are not string matches: helpfulness, tone, instruction-following.
For those, have a model grade the output. keel ships no API client and makes no
network calls. You bring any callable `model(prompt) -> text`:

```python
judge = keel.llm_judge(my_model, rubric="helpful and correct, not evasive", passing=0.7)

@suite.check(name="quality")
def quality(case, result):
    return judge(case, result)
```

Or use a ready-made judge. Each adapter loads its official SDK only when built:

```python
judge = keel.llm_judge(keel.providers.anthropic(), rubric="correct and specific")

# Three vendors, median score: one model's quirks stop deciding pass/fail.
panel = keel.providers.panel(
    keel.providers.anthropic(),                 # claude-opus-5-5, ANTHROPIC_API_KEY
    keel.providers.openai(),                    # gpt-6-luna, OPENAI_API_KEY
    keel.providers.xai(),                       # grok-4.7, XAI_API_KEY
)
judge = keel.llm_judge(panel, rubric="correct and specific")
```

`keel.providers.openrouter("provider/model")` reaches anything on OpenRouter. A
refusal, an incomplete response, or an empty answer raises, so the check fails
rather than scoring a non-answer. The Anthropic adapter turns on server-side
refusal fallbacks by default (`fallbacks=False` to disable). Pin model ids in
CI: a judge that changes underneath you moves scores without a code change.

keel builds the grading prompt, parses the score (tolerating 0..1, 0..10, and
0..100 scales), and a grader error fails the check instead of passing silently.

## Drop it into CI

One line in your existing pytest suite and a regression can no longer merge:

```python
import keel
from my_app import suite, cases, agent

def test_agent_does_not_regress():
    keel.assert_no_regression(suite, cases, agent, "tests/agent_baseline.json")
```

First run writes the baseline and passes. After that it fails on regression and
prints the diff. Accept an intended improvement with `KEEL_UPDATE_BASELINE=1 pytest`.

Comparisons check each baseline case and its check outcomes, as well as aggregate
scores. A recovery elsewhere cannot hide a new failure. Removing a baseline case
or check also fails the gate; accept intentional removals by updating the baseline.
The score threshold applies to individual outcomes and cases too; a passing check
becoming a failure always counts, even below that threshold.

Give cases unique `name` values when they may be reordered. Unnamed cases use
positional labels (`case[0]`, `case[1]`, ...); repeated names match in occurrence
order. Aggregate-only baseline dictionaries still support aggregate comparisons,
but need case details to detect individual regressions.

Or use the CLI, which exits non-zero on regression:

```bash
keel run suite.py --baseline baseline.json --markdown
```

Or use the GitHub Action. It refuses to run without a committed baseline (a
missing one would make the gate pass vacuously), posts the report to the job
summary, and exposes a `passed` output. Use a reviewed commit SHA until a release tag exists:

```yaml
- uses: actions/checkout@v6
- uses: pdj555/keel@a09d7e6699ddad33c12363b997a6f3473f4dbfe321b5ad66c95777de0b3a2158
  with:
    suite: tests/agent_suite.py
    baseline: tests/agent_baseline.json
    extra-requirements: "-r requirements.txt"
```

## Why "keel"

A keel is the part of a ship that keeps it upright in rough water. Same idea here.
The model and the prompt are the sail. This is the thing that stops you from
capsizing in production.

## Roadmap

- Embedding-based semantic similarity check (optional extra)
- HTML report with per-case drill-down
- A native `pytest11` plugin wrapping `assert_no_regression`
- Examples for LangChain, LangGraph, and the OpenAI Agents SDK
- `within_latency(ms)` and `max_tokens(n)` check factories

Issues and PRs welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for good first issues.

## Built by

[Preston Jones](https://pdj.dev). keel is the tool I wanted while shipping agents
where a wrong action moves real money.

## License

MIT. See [LICENSE](LICENSE).
