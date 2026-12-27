"""keel command-line interface.

    keel init                                 # write a starter suite
    keel run suite.py                         # run it and name what failed
    keel run suite.py --baseline base.json    # compare; exit 1 on a regression
    keel run suite.py --case reset            # run one case and show the answer
    keel diff before.json after.json          # compare two saved runs
    keel demo                                 # see the gate catch a hidden regression

A suite file is any Python file that defines, at module level:
    suite  - a keel.Suite
    cases  - a list of keel.Case
    agent  - the callable under test

Exit code 1 always means a regression. Anything that stops keel from running
exits 2, so CI can tell a worse agent from a broken setup.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import sys
import textwrap
import traceback
from dataclasses import replace
from typing import Any

from . import __version__, demo
from .baseline import Diff, check_trials, compare, trials_in
from .core import Case
from .report import Report

EXIT_CODES = """\
exit codes:
  0  nothing regressed
  1  at least one case regressed
  2  keel could not run: a missing file, a broken suite, a mismatched baseline
"""

STARTER = """\
import keel


def agent(query):
    # Call your agent here and return its answer.
    answers = {
        "How do I reset my password?": "Open Settings and choose Reset password.",
        "How do I cancel my plan?": "Open Billing and choose Cancel plan.",
    }
    return answers[query]


suite = keel.Suite("my-agent")


@suite.check
def on_topic(case, result):
    return keel.contains(result.text, case.expected)


cases = [
    keel.Case("How do I reset my password?", name="reset", expected="reset password"),
    keel.Case("How do I cancel my plan?", name="cancel", expected="cancel plan"),
]
"""


class CannotRun(Exception):
    """Something other than the agent is wrong. Exits 2."""


# ---- commands -------------------------------------------------------------
def _init(args) -> int:
    if os.path.exists(args.path):
        raise CannotRun(f"{args.path} already exists")
    _make_folder(args.path)
    with open(args.path, "x", encoding="utf-8") as f:
        f.write(STARTER)
    print(f"created {args.path}")
    print(f"next: keel run {args.path} --baseline agent_baseline.json")
    return 0


def _run(args) -> int:
    exists = bool(args.baseline) and os.path.exists(args.baseline)
    if args.require_baseline and not exists:
        raise CannotRun(f"no baseline at {args.baseline}; create one from a good version and commit it")
    baseline = _read(args.baseline) if exists else None
    trials = args.trials or (trials_in(baseline) if baseline else 1)
    if args.update_baseline:
        baseline = None  # nothing to compare against; this run replaces it
    if baseline:
        check_trials(trials_in(baseline), trials)  # before paying for the run

    # With --json, whatever the suite or agent prints goes to stderr.
    with contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext():
        suite, cases, agent = _load_suite(args.path)
        if args.case:
            cases = _pick(cases, args.case)
        report = suite.evaluate(
            cases, agent, trials=trials, concurrency=args.concurrency, timeout=args.timeout
        )

    if args.save:
        _save(report, args.save)
    diff = None
    if baseline:
        diff = compare(baseline, report, threshold=args.threshold, alpha=args.alpha)
    elif args.baseline:
        _save(report, args.baseline)

    if args.json:
        _print_json(report, diff)
    else:
        _print_report(report, args)
        if diff:
            print()
            print(diff.to_markdown() if args.markdown else diff.summary())
        elif args.baseline:
            print(f"baseline {'updated' if exists else 'created'}: {args.baseline}")
    return 0 if diff is None or diff.ok else 1


def _diff(args) -> int:
    diff = compare(_read(args.before), _read(args.after), threshold=args.threshold, alpha=args.alpha)
    if args.json:
        print(json.dumps(diff.to_dict(), indent=2))
    else:
        print(diff.to_markdown() if args.markdown else diff.summary())
    return 0 if diff.ok else 1


# ---- files ----------------------------------------------------------------
def _load_suite(path: str) -> tuple[Any, list[Case], Any]:
    if not os.path.isfile(path):
        raise CannotRun(f"suite file not found: {path}")
    spec = importlib.util.spec_from_file_location("keel_user_suite", path)
    if spec is None or spec.loader is None:
        raise CannotRun(f"{path} is not a Python file")
    # The suite can import what sits beside it, as `python suite.py` allows, and
    # what sits in the current directory, where the project usually is.
    for folder in (os.getcwd(), os.path.dirname(os.path.abspath(path))):
        if folder not in sys.path:
            sys.path.insert(0, folder)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["keel_user_suite"] = mod
    try:
        spec.loader.exec_module(mod)
    except (Exception, SystemExit) as exc:
        frames = exc.__traceback__  # start at the suite's own code, not keel's
        while frames and frames.tb_frame.f_code.co_filename != spec.origin:
            frames = frames.tb_next
        traceback.print_exception(type(exc), exc, frames)
        raise CannotRun(f"{path} did not load") from None

    missing = [name for name in ("suite", "cases", "agent") if not hasattr(mod, name)]
    if missing:
        raise CannotRun(f"{path} must define {' and '.join(missing)} at module level")
    cases = list(mod.cases)
    if not cases:
        raise CannotRun(f"{path} has no cases")
    return mod.suite, cases, mod.agent


def _pick(cases: list[Case], names: list[str]) -> list[Case]:
    labels = [case.label(i) for i, case in enumerate(cases)]
    unknown = [name for name in names if name not in labels]
    if unknown:
        raise CannotRun(f"no case named {', '.join(unknown)}; this suite has {', '.join(labels)}")
    # An unnamed case is labeled by position, so pin the label before the rest are dropped.
    return [replace(case, name=label) for case, label in zip(cases, labels, strict=True) if label in names]


def _read(path: str) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            run = json.load(f)
    except OSError as exc:
        raise CannotRun(f"could not read {path}: {exc.strerror}") from None
    except ValueError:
        run = None
    if not isinstance(run, dict) or "cases" not in run:
        raise CannotRun(f"{path} is not a saved keel run")
    return run


def _make_folder(path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)


def _save(report: Report, path: str) -> None:
    _make_folder(path)
    report.save(path)


# ---- output ---------------------------------------------------------------
def _print_report(report: Report, args) -> None:
    print(report.summary())
    if args.markdown:
        print()
        print(report.to_markdown())
    else:
        for label, check, detail in report.failures():
            print("  " + _failure(label, check, detail))
    if args.case:
        for run in report.cases:
            print(f"\n{run.case.name}")
            print(textwrap.indent(run.result.error or run.result.text, "  "))


def _failure(label: str, check: str, detail: str) -> str:
    detail = " ".join(detail.split())
    if check == "crash":
        return f"{label}: {detail}"
    if not detail.startswith("failed "):  # with trials the detail already says how many failed
        detail = f"failed: {detail}" if detail else "failed"
    return f"{label}: {check} {detail}"


def _print_json(report: Report, diff: Diff | None) -> None:
    failures = [{"case": c, "check": k, "detail": d} for c, k, d in report.failures()]
    facts = {
        "ok": diff is None or diff.ok,
        "diff": diff.to_dict() if diff else None,
        "failures": failures,
        "run": report.to_dict(),
    }
    print(json.dumps(facts, indent=2))


# ---- arguments ------------------------------------------------------------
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


def _threshold(text: str) -> float:
    value = float(text)
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError("must be from 0 to 1")
    return value


def _alpha(text: str) -> float:
    value = float(text)
    if not 0 < value < 1:
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return value


def build_parser() -> argparse.ArgumentParser:
    """The whole command line. The docs build their CLI reference from it."""
    parser = argparse.ArgumentParser(prog="keel", description="Regression gate for LLM agents.")
    parser.add_argument("--version", action="version", version=f"keel {__version__}")
    commands = parser.add_subparsers(dest="cmd", title="commands", metavar="<command>")

    def command(name: str, text: str, run, epilog: str | None = EXIT_CODES) -> argparse.ArgumentParser:
        sub = commands.add_parser(
            name,
            help=text,
            description=text[0].upper() + text[1:] + ".",
            epilog=epilog,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        sub.set_defaults(run=run)
        return sub

    def gate_options(sub: argparse.ArgumentParser) -> None:
        sub.add_argument(
            "--threshold",
            type=_threshold,
            default=0.05,
            metavar="N",
            help="with one run per case, the score drop that counts as a regression (default: 0.05)",
        )
        sub.add_argument(
            "--alpha",
            type=_alpha,
            default=0.05,
            metavar="N",
            help="with trials, the most often an unchanged agent may fail the gate (default: 0.05)",
        )
        output = sub.add_mutually_exclusive_group()
        output.add_argument("--markdown", action="store_true", help="print the full report as Markdown")
        output.add_argument("--json", action="store_true", help="print the result as JSON and nothing else")

    init = command("init", "write a starter suite", _init, epilog=None)
    init.add_argument(
        "path", nargs="?", default="agent_suite.py", help="file to create (default: agent_suite.py)"
    )

    run = command("run", "run a suite, and compare it to a baseline if you give one", _run)
    run.add_argument("path", help="Python file that defines suite, cases and agent")
    run.add_argument(
        "--baseline", metavar="FILE", help="saved run to compare against; created if it does not exist"
    )
    run.add_argument("--require-baseline", action="store_true", help="fail if the baseline does not exist")
    run.add_argument("--update-baseline", action="store_true", help="replace the baseline with this run")
    run.add_argument("--save", metavar="FILE", help="also save this run, for keel diff")
    run.add_argument(
        "--case",
        action="append",
        metavar="NAME",
        help="run only this case and print the agent's answer; repeat for more",
    )
    run.add_argument(
        "--trials",
        type=_positive,
        metavar="N",
        help="runs per case (default: what the baseline used, or 1)",
    )
    run.add_argument(
        "--concurrency", type=_positive, default=1, metavar="N", help="agent calls at once (default: 1)"
    )
    run.add_argument(
        "--timeout", type=_seconds, metavar="SECONDS", help="fail an agent call that takes longer than this"
    )
    gate_options(run)

    diff = command("diff", "compare two saved runs without calling the agent", _diff)
    diff.add_argument("before", help="saved run to compare against")
    diff.add_argument("after", help="saved run to judge")
    gate_options(diff)

    demo.add_arguments(command("demo", "see the gate catch a regression the average hides", demo.run))
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cmd is None:
        parser.print_help()
        return 2
    if args.cmd == "run":
        if not args.baseline and (args.require_baseline or args.update_baseline):
            parser.error("--require-baseline and --update-baseline need --baseline")
        if args.baseline and args.case:
            parser.error("--case runs part of the suite, so it can't be compared to a baseline")
    try:
        return args.run(args)
    except (CannotRun, ValueError) as exc:
        print(f"keel: {exc}", file=sys.stderr)
    except Exception:  # still not a regression
        traceback.print_exc()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
