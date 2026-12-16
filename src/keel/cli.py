"""keel command-line interface.

    keel run suite.py                         # evaluate and print a report
    keel run suite.py --markdown              # full markdown report
    keel run suite.py --baseline base.json    # compare; exit 1 on regression
    keel run suite.py --baseline base.json --update-baseline   # write baseline
    keel demo                                 # see the gate catch a hidden regression
    keel run suite.py --baseline base.json --trials 10          # sampled agent

A suite file is any Python file that defines, at module level:
    suite  - a keel.Suite
    cases  - a list of keel.Case
    agent  - the callable under test

Exit code is 1 on a regression so it drops straight into CI.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys

from . import __version__, demo
from .baseline import compare


def _load_module(path: str):
    if not os.path.exists(path):
        raise FileNotFoundError(f"suite file not found: {path}")
    spec = importlib.util.spec_from_file_location("keel_user_suite", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"could not load suite file: {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["keel_user_suite"] = mod
    spec.loader.exec_module(mod)
    return mod


def _require(mod, attr: str):
    if not hasattr(mod, attr):
        raise AttributeError(
            f"suite file must define '{attr}' at module level (found: "
            f"{', '.join(n for n in vars(mod) if not n.startswith('_')) or 'nothing'})"
        )
    return getattr(mod, attr)


def _run(args) -> int:
    mod = _load_module(args.path)
    suite = _require(mod, "suite")
    cases = _require(mod, "cases")
    agent = _require(mod, "agent")

    report = suite.evaluate(
        cases, agent, trials=args.trials, concurrency=args.concurrency, timeout=args.timeout
    )
    print(report.summary())
    if args.markdown:
        print()
        print(report.to_markdown())

    if not args.baseline:
        return 0

    if args.update_baseline or not os.path.exists(args.baseline):
        report.save(args.baseline)
        verb = "updated" if args.update_baseline else "created"
        print(f"baseline {verb}: {args.baseline}")
        return 0

    diff = compare(args.baseline, report, threshold=args.threshold, alpha=args.alpha)
    print()
    print(diff.to_markdown() if args.markdown else diff.summary())
    return 0 if diff.ok else 1


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def _seconds(text: str) -> float:
    value = float(text)
    if not value > 0:
        raise argparse.ArgumentTypeError("must be a positive number of seconds")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="keel", description="Regression gate for LLM agents.")
    parser.add_argument("--version", action="version", version=f"keel {__version__}")
    sub = parser.add_subparsers(dest="cmd")

    run = sub.add_parser("run", help="evaluate a suite file")
    run.add_argument("path", help="path to a Python file defining suite, cases, agent")
    run.add_argument("--baseline", help="baseline JSON to compare against (or create)")
    run.add_argument(
        "--update-baseline",
        action="store_true",
        help="write the current run as the new baseline",
    )
    run.add_argument("--threshold", type=float, default=0.05, help="regression threshold")
    run.add_argument("--trials", type=_positive, default=1, help="runs per case; compare pass counts exactly")
    run.add_argument("--alpha", type=float, default=0.05, help="false-alarm rate allowed with --trials")
    run.add_argument("--concurrency", type=_positive, default=1, help="agent calls in flight at once")
    run.add_argument("--timeout", type=_seconds, help="seconds before an agent call counts as a crash")
    run.add_argument("--markdown", action="store_true", help="print full markdown report")

    demo_parser = sub.add_parser("demo", help="see the gate catch a regression an unchanged average hides")
    demo.add_arguments(demo_parser)

    args = parser.parse_args(argv)
    if args.cmd == "demo":
        return demo.run(args)
    if args.cmd != "run":
        parser.print_help()
        return 2
    try:
        return _run(args)
    except (FileNotFoundError, ImportError, AttributeError) as exc:
        print(f"keel: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
