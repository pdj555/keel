"""keel command-line interface.

    keel init                      # write agent_suite.py
    keel run --update-baseline     # run it and save the result as the baseline
    keel run                       # run it again and compare; exit 1 on a regression
    keel run --case reset          # run one case and show the answer
    keel diff before.json after.json    # compare two saved runs
    keel demo                      # see the gate catch a hidden regression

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
import difflib
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import textwrap
import time
import traceback
from dataclasses import replace
from typing import Any, NoReturn

from . import __version__, demo
from .baseline import NOTHING_WORKS, Diff, check_power, check_trials, compare, some, trials_in, unprotected
from .core import Case
from .report import Report, one_line, printable

SUITE = "agent_suite.py"

START = """\
start here:
  keel demo                   see it catch a failure the average hides
  keel init                   write agent_suite.py
  keel run --update-baseline  run it and save the baseline
  keel run                    run it again and compare

docs: https://keel.pdj.dev/docs"""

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
        raise CannotRun(f"{args.path} already exists. Run it with `{_run_command(args.path)}`")
    _make_folder(args.path)
    with open(args.path, "x", encoding="utf-8") as f:
        f.write(STARTER)
    print(f"created {args.path}")
    print(f"next: {_run_command(args.path)} --update-baseline")
    return 0


def _run_command(path: str) -> str:
    return "keel run" if path == SUITE else f"keel run {path}"


def _run(args) -> int:
    path = args.baseline or _baseline_beside(args.path)
    exists = os.path.exists(path) and not args.case  # one case is not compared
    if args.require_baseline and not exists:
        raise CannotRun(f"no baseline at {path}. Save one from a good version with --update-baseline")
    # Only a baseline you ask for is written. The one beside the suite is never created by surprise.
    saves = args.update_baseline or (args.baseline and not exists)
    baseline = _read(path) if exists else None
    held = trials_in(baseline) if baseline else 1
    trials = args.trials or held
    if args.update_baseline:
        baseline = None  # nothing to compare against; this run replaces it
    if baseline:  # say what is wrong before paying for the run
        if trials != held and 1 in (trials, held):
            raise CannotRun(
                f"{path} was saved with --trials {held}, not {trials}. "
                "Drop --trials to match it, or add --update-baseline to replace it"
            )
        check_trials(held, trials, args.alpha)
    elif saves:
        check_power(trials, args.alpha)

    # With --json, whatever the suite or agent prints goes to stderr.
    with contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext():
        suite, cases, agent = _load_suite(args.path)
        if args.case:
            cases = _pick(cases, args.case)
        with _progress(suite, len(cases) * trials):
            report = suite.evaluate(
                cases, agent, trials=trials, concurrency=args.concurrency, timeout=args.timeout
            )

    if args.save:
        _save(report, args.save)
    diff = None
    if baseline:
        diff = compare(baseline, report, threshold=args.threshold, alpha=args.alpha)
    failing = unprotected(report) if saves else []
    useless = saves and len(failing) == report.n
    if saves and not useless:
        _save(report, path)

    if args.json:
        _print_json(report, diff)
    else:
        _print_report(report, args)
        if diff and args.markdown:
            print("\n" + diff.to_markdown())
        elif diff:
            print(f"\ncompared to {path}")
            _print_verdict(diff)
            update = f"--trials {held} --update-baseline" if trials < held else "--update-baseline"
            if not diff.ok:
                print(f"next: fix the agent, or accept this run with {update}")
            elif diff.added:
                print(f"next: add it to the baseline with {update}")
        elif saves and not useless:
            smaller = f", from {held} trials to {trials}" if trials < held else ""
            print(f"baseline {'updated' if exists else 'created'}: {path}{smaller}")
            if failing:
                print(f"already failing, so not protected: {some(failing)}")
            print("next: commit it. Later runs are compared to it")
        elif not (saves or args.case or args.save or args.markdown):
            print("next: save this run as the baseline with --update-baseline")
    if useless:
        raise CannotRun(NOTHING_WORKS)
    return 0 if diff is None or diff.ok else 1


def _diff(args) -> int:
    diff = compare(_read(args.before), _read(args.after), threshold=args.threshold, alpha=args.alpha)
    if args.json:
        print(json.dumps(diff.to_dict(), indent=2))
    elif args.markdown:
        print(diff.to_markdown())
    else:
        _print_verdict(diff)
    return 0 if diff.ok else 1


# ---- files ----------------------------------------------------------------
def _baseline_beside(suite: str) -> str:
    """tests/agent_suite.py is compared to tests/agent_baseline.json."""
    return os.path.splitext(suite)[0].removesuffix("_suite") + "_baseline.json"


class _Uncached(importlib.machinery.SourceFileLoader):
    """Python's cached copy of a file misses an edit of the same size made within a second,
    and then the old agent is the one tested. This always compiles the file itself."""

    def get_code(self, fullname: str) -> Any:
        return self.source_to_code(self.get_data(self.path), self.path)


def _load_suite(path: str) -> tuple[Any, list[Case], Any]:
    if path == SUITE and not os.path.exists(path):
        raise CannotRun(f"no {SUITE} here. Write one with `keel init`, or name yours: `keel run my_suite.py`")
    if not os.path.isfile(path):
        raise CannotRun(f"suite file not found: {path}")
    spec = importlib.util.spec_from_file_location("keel_user_suite", path)
    if spec is None or spec.origin is None:
        raise CannotRun(f"{path} is not a Python file")
    # The suite can import what sits beside it, as `python suite.py` allows, and
    # what sits in the current directory, where the project usually is.
    for folder in (os.getcwd(), os.path.dirname(os.path.abspath(path))):
        if folder not in sys.path:
            sys.path.insert(0, folder)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["keel_user_suite"] = mod
    try:
        _Uncached(spec.name, spec.origin).exec_module(mod)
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
        answers = {} if args.case else report.failed_answers()  # with --case the whole answer follows
        failures = _failures(report)
        for i, (label, check, detail) in enumerate(failures):
            print("  " + _failure(label, check, detail))
            last = i + 1 == len(failures) or failures[i + 1][0] != label
            if last and label in answers:
                print("    answer: " + one_line(answers[label]))
    if args.case:
        for run in report.cases:
            print(f"\n{run.case.name}")
            print(textwrap.indent(printable(run.result.error or run.result.text), "  "))


def _print_verdict(diff: Diff) -> None:
    head, _, rest = diff.summary().partition("\n")
    if _is_terminal(sys.stdout) and "NO_COLOR" not in os.environ:
        head = f"\033[1;{32 if diff.ok else 31}m{head}\033[0m"
    print(head + ("\n" + rest if rest else ""))


def _is_terminal(stream) -> bool:
    legacy = os.name == "nt" and "WT_SESSION" not in os.environ  # an old Windows console prints the codes
    return stream.isatty() and os.environ.get("TERM") != "dumb" and not legacy


@contextlib.contextmanager
def _progress(suite: Any, total: int):
    """Count finished runs on stderr, for a person watching a terminal."""
    if not _is_terminal(sys.stderr):
        yield
        return
    done, shown = 0, time.monotonic()  # a run that ends at once shows nothing

    def count() -> None:
        nonlocal done, shown
        done += 1
        if time.monotonic() - shown > 0.2:
            shown = time.monotonic()
            print(f"\r\033[K{done} of {total}", end="", file=sys.stderr, flush=True)

    suite._on_run = count
    try:
        yield
    finally:
        suite._on_run = None
        print("\r\033[K", end="", file=sys.stderr, flush=True)


def _failures(report: Report) -> list[tuple[str, str, str]]:
    """`report.failures()`, with one row for a crash. Its checks judged an empty answer."""
    crashed = {}
    for label, runs in report.runs():
        if len(runs) == 1 and runs[0].result.error:
            crashed[label] = "crashed: " + runs[0].result.error.splitlines()[-1]
    rows = [(c, "crash", crashed[c]) if c in crashed else (c, k, d) for c, k, d in report.failures()]
    return list(dict.fromkeys(rows))


def _failure(label: str, check: str, detail: str) -> str:
    detail = " ".join(detail.split())
    if check == "crash":
        return f"{label}: {detail}"
    if not detail.startswith("failed "):  # with trials the detail already says how many failed
        detail = f"failed: {detail}" if detail else "failed"
    return f"{label}: {check} {detail}"


def _print_json(report: Report, diff: Diff | None) -> None:
    answers = report.failed_answers()
    failures = [
        {"case": c, "check": k, "detail": d, "answer": answers.get(c)} for c, k, d in report.failures()
    ]
    facts = {
        "ok": diff is None or diff.ok,
        "diff": diff.to_dict() if diff else None,
        "failures": failures,
        "run": report.to_dict(),
    }
    print(json.dumps(facts, indent=2))


# ---- arguments ------------------------------------------------------------
class _Help(argparse.RawDescriptionHelpFormatter):
    def _format_action(self, action: argparse.Action) -> str:
        text = super()._format_action(action)
        if isinstance(action, argparse._SubParsersAction):
            # Drop the line that says only "<command>", and the indent the list has because of it.
            text = textwrap.indent(textwrap.dedent(text.split("\n", 1)[1]), "  ")
        return text


class _Parser(argparse.ArgumentParser):
    """Says what is wrong in one line, and what you may have meant."""

    examples: tuple[tuple[str, str], ...] = ()

    def error(self, message: str) -> NoReturn:
        self.exit(2, f"{self.prog}: {message}\nsee `{self.prog} --help`\n")

    def unknown(self, kind: str, word: str, known: list[str]) -> NoReturn:
        close = difflib.get_close_matches(word, known, 1)
        if close:
            self.exit(2, f"{self.prog}: no {kind} {word}. Did you mean {close[0]}?\n")
        self.error(f"no {kind} {word}")


def _number(kind: type, ok, says: str):
    def parse(text: str):
        try:
            value = kind(text)
        except ValueError:
            value = None
        if value is None or not ok(value):
            raise argparse.ArgumentTypeError(f"must be {says}, not {text!r}")
        return value

    return parse


_positive = _number(int, lambda n: n >= 1, "a whole number above 0")
_seconds = _number(float, lambda n: n > 0, "a number of seconds above 0")
_threshold = _number(float, lambda n: 0 <= n <= 1, "from 0 to 1")
_alpha = _number(float, lambda n: 0 < n < 1, "between 0 and 1")


def build_parser() -> _Parser:
    """The whole command line. The docs build their CLI reference from it."""
    parser = _Parser(
        prog="keel",
        description="Fail the build when one case breaks, even if the average holds.",
        epilog=START,
        formatter_class=_Help,
    )
    parser.add_argument("--version", action="version", version=f"keel {__version__}")
    commands = parser.add_subparsers(dest="cmd", title="commands", metavar="<command>")

    def command(name: str, text: str, run, *examples: tuple[str, str], codes: str = EXIT_CODES) -> _Parser:
        width = max((len(line) for line, _ in examples), default=0)
        shown = "".join(f"  {line:<{width}}  {what}\n" for line, what in examples)
        sub = commands.add_parser(
            name,
            help=text,
            description=text[0].upper() + text[1:] + ".",
            epilog="\n".join(filter(None, [shown and f"examples:\n{shown}", codes])),
            formatter_class=_Help,
        )
        sub.examples = examples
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

    init = command(
        "init",
        "write a starter suite",
        _init,
        ("keel init", f"write {SUITE}"),
        ("keel init tests/support_suite.py", "write it somewhere else"),
        codes="",
    )
    init.add_argument("path", nargs="?", default=SUITE, help=f"file to create (default: {SUITE})")

    run = command(
        "run",
        "run a suite, and compare it to its baseline",
        _run,
        ("keel run --update-baseline", "run the suite and save the baseline"),
        ("keel run", "run it again and compare"),
        ("keel run --case reset", "run one case and show the whole answer"),
        ("keel run --trials 50 --update-baseline", "save a baseline of 50 runs per case"),
        ("keel run --trials 10 --concurrency 8", "run each case ten times, eight at once"),
        ("keel run --require-baseline", "in CI, fail if there is no baseline"),
    )
    run.add_argument(
        "path",
        nargs="?",
        default=SUITE,
        help=f"Python file that defines suite, cases and agent (default: {SUITE})",
    )
    run.add_argument(
        "--baseline",
        metavar="FILE",
        help="saved run to compare to (default: the one beside the suite, such as agent_baseline.json); "
        "created if you name one that does not exist",
    )
    run.add_argument("--require-baseline", action="store_true", help="fail if there is no baseline")
    run.add_argument("--update-baseline", action="store_true", help="save this run as the baseline")
    run.add_argument("--save", metavar="FILE", help="also save this run, for keel diff")
    run.add_argument(
        "--case",
        action="append",
        metavar="NAME",
        help="run only this case and print the whole answer; repeat for more",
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

    diff = command(
        "diff",
        "compare two saved runs without calling the agent",
        _diff,
        ("keel run --save before.json", "save a run on one version"),
        ("keel run --save after.json", "save a run on another"),
        ("keel diff before.json after.json", "compare them"),
    )
    diff.add_argument("before", help="saved run to compare to")
    diff.add_argument("after", help="saved run to judge")
    gate_options(diff)

    demo.add_arguments(command("demo", "see the gate catch a regression the average hides", demo.run))
    return parser


def _parse(parser: _Parser, argv: list[str]) -> argparse.Namespace:
    commands = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction)).choices
    if argv and not argv[0].startswith("-") and argv[0] not in commands:
        parser.unknown("command", argv[0], list(commands))
    args, extra = parser.parse_known_args(argv)
    if extra:
        sub = commands.get(args.cmd, parser)
        if extra[0].startswith("-"):
            sub.unknown("option", extra[0].split("=")[0], list(sub._option_string_actions))
        sub.error(f"unexpected argument {extra[0]}")
    if args.cmd == "run" and args.case and (args.baseline or args.require_baseline or args.update_baseline):
        commands["run"].error("--case runs part of the suite, so it can't be used with a baseline")
    return args


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # an answer may hold what this terminal can't encode
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="backslashreplace")
    parser = build_parser()
    args = _parse(parser, sys.argv[1:] if argv is None else argv)
    if args.cmd is None:
        parser.print_help()
        return 2
    try:
        return args.run(args)
    except (CannotRun, ValueError) as exc:
        print(f"keel: {exc}", file=sys.stderr)
    except KeyboardInterrupt:
        print("keel: stopped", file=sys.stderr)
        return 130
    except Exception:  # still not a regression
        traceback.print_exc()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
