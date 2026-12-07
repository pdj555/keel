# Contributing to keel

Thanks for looking. keel is small on purpose. The bar is: simple, dependency-light,
well-tested, and honest about what it does.

## Dev setup

```bash
git clone https://github.com/pdj555/keel
cd keel
pip install -e ".[dev]"
pytest
python examples/quickstart.py
```

## Principles

- The core stays standard-library only. Integrations (model clients, embeddings)
  are optional extras the user brings, never hard dependencies.
- A check returns a bool, a 0..1 float, a `(passed, detail)` tuple, or a
  `CheckOutcome`. Keep that contract stable.
- A crashing agent must never crash the harness.
- Prefer clarity over cleverness. Someone should read a module top to bottom and
  understand it.

## Good first issues

- `within_latency(ms)` and `max_tokens(n)` check factories in `checks.py`.
- Embedding-based semantic similarity check (optional extra).
- HTML report with per-case drill-down.
- A real pytest plugin (`pytest11` entry point) wrapping `assert_no_regression`.
- Adapters with examples for LangChain, LangGraph, and the OpenAI SDK.

## Pull requests

- Add or update tests for any behavior change. `pytest` must be green.
- Keep PRs focused. One idea per PR.
