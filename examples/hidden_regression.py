"""Synthetic work sample: an unchanged average hides a new agent failure.

Run with Python 3.10+. Exit 1 is expected: the regression gate blocks the change.
No model, network access, API key, or third-party dependency is needed.

The demo ships inside the package, so `keel demo` runs the same thing without
a clone. This file stays for anyone following the repository walkthrough.
"""

from keel.demo import evidence, main

__all__ = ["evidence", "main"]

if __name__ == "__main__":
    raise SystemExit(main())
