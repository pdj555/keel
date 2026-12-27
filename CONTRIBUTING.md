# Contributing to keel

Thanks for looking. keel is small on purpose. The bar is: simple, dependency-light,
well-tested, and honest about what it does.

## Dev setup

```bash
git clone https://github.com/pdj555/keel && cd keel
pip install -e ".[dev]"
pytest
ruff check src tests examples && ruff format --check src tests examples
pyright src
```

## Docs

The site is in `docs/`. The Python and command-line pages are built from the code, so change a docstring or an option's help text, then run:

```bash
python docs/reference.py
cd docs && pnpm install && pnpm dev
```

`tests/test_docs.py` runs every example on the site and fails when a page no longer matches the code.

## Principles

- The core stays standard-library only. Integrations (model clients, embeddings)
  are optional extras the user brings, never hard dependencies.
- A check returns a bool, a 0..1 float, a `(passed, detail)` tuple, or a
  `CheckOutcome`. Keep that contract stable.
- A crashing agent must never crash the harness.
- Prefer clarity over cleverness. Someone should read a module top to bottom and
  understand it.

## Wanted

- A `pytest11` plugin wrapping `assert_no_regression`.
- Worked examples for LangGraph and the OpenAI Agents SDK.

## Pull requests

- Add or update tests for any behavior change. `pytest` must be green.
- Keep PRs focused. One idea per PR.
