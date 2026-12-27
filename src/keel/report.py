"""Report objects and rendering.

A Report aggregates per-case, per-check outcomes into something you can read,
print in CI, save as a baseline, and diff against a later run.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

from .core import Case, CheckOutcome, Result


def printable(text: str) -> str:
    """Agent output is untrusted: drop the control codes a terminal would act on."""
    return "".join(c if c.isprintable() or c in "\n\t" else " " for c in text)


def one_line(text: str, width: int = 160) -> str:
    text = " ".join(printable(text).split())
    return text[: width - 3] + "..." if len(text) > width else text or "(empty)"


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _quoted(answer: str) -> str:
    # A code span, so nothing the agent wrote is rendered as a link, an image or HTML.
    return "`" + _cell(one_line(answer)).replace("`", "'") + "`"


@dataclass
class CaseReport:
    """One run of one case. With trials, a case has several.

    Attributes:
        case: The case.
        result: What the agent did.
        outcomes: What each check decided.
        index: The case's position in the suite.
        trial: Which run of the case this is, from 0.

    Example:
        report = suite.evaluate(cases, agent)
        slow = [run.case.name for run in report.cases if run.result.latency_ms > 5000]
    """

    case: Case
    result: Result
    outcomes: list[CheckOutcome]
    index: int | None = None  # groups a case's trials
    trial: int = 0

    @property
    def passed(self) -> bool:
        """True if the agent did not crash and every check passed."""
        return not self.result.crashed and all(o.passed for o in self.outcomes)

    @property
    def score(self) -> float:
        """Weighted mean of the check scores."""
        total_w = sum(o.weight for o in self.outcomes) or 1.0
        return sum(o.score * o.weight for o in self.outcomes) / total_w


@dataclass
class Report:
    """Everything one evaluation produced. `Suite.evaluate` returns it.

    Attributes:
        suite: Name of the suite.
        cases: One `CaseReport` per run, in case order.

    Example:
        report = suite.evaluate(cases, agent)
        report.summary()  # 'my-agent: 2 of 2 cases pass (score 1.00)'
        report.failures()  # []
    """

    suite: str
    cases: list[CaseReport] = field(default_factory=list)

    def runs(self) -> list[tuple[str, list[CaseReport]]]:
        """Each case's label and its runs, in case order."""
        groups: dict[int, list[CaseReport]] = {}
        for pos, c in enumerate(self.cases):
            groups.setdefault(pos if c.index is None else c.index, []).append(c)
        return [(runs[0].case.label(i), runs) for i, runs in groups.items()]

    @property
    def trials(self) -> int:
        """Runs per case."""
        return max((len(runs) for _, runs in self.runs()), default=1)

    # ---- headline numbers -------------------------------------------------
    @property
    def n(self) -> int:
        """Number of cases, not runs."""
        return len(self.runs())

    @property
    def pass_hat_k(self) -> float:
        """Share of cases that passed every trial."""
        groups = self.runs()
        if not groups:
            return 0.0
        return sum(all(r.passed for r in runs) for _, runs in groups) / len(groups)

    @property
    def pass_rate(self) -> float:
        """Share of runs that passed."""
        if not self.cases:
            return 0.0
        return sum(1 for c in self.cases if c.passed) / len(self.cases)

    @property
    def score(self) -> float:
        """Mean score of every run."""
        if not self.cases:
            return 0.0
        return sum(c.score for c in self.cases) / len(self.cases)

    @property
    def crashes(self) -> int:
        """Number of runs that crashed."""
        return sum(1 for c in self.cases if c.result.crashed)

    def by_check(self) -> dict[str, dict[str, float]]:
        """Pass rate and mean score of each check, by name."""
        names: list[str] = []
        for c in self.cases:
            for o in c.outcomes:
                if o.name not in names:
                    names.append(o.name)
        out: dict[str, dict[str, float]] = {}
        for name in names:
            outs = [o for c in self.cases for o in c.outcomes if o.name == name]
            n = len(outs) or 1
            out[name] = {
                "pass_rate": sum(1 for o in outs if o.passed) / n,
                "score": sum(o.score for o in outs) / n,
            }
        return out

    def failures(self) -> list[tuple[str, str, str]]:
        """Case label, check name and detail for every failed check.

        With trials, there is one row per case and check, and the detail says how
        many trials failed.
        """
        rows = []
        for label, runs in self.runs():
            crash = next((r.result.error for r in runs if r.result.crashed), None)
            crash = "crashed: " + crash.splitlines()[-1] if crash else ""
            failed: dict[str, list[CheckOutcome]] = {}
            for r in runs:
                for o in r.outcomes:
                    if not o.passed:
                        failed.setdefault(o.name, []).append(o)
            if crash and not failed:
                failed["crash"] = []
            for name, outs in failed.items():
                detail = next((o.detail for o in outs if o.detail), crash)
                if len(runs) > 1:
                    count = len(outs) if outs else sum(r.result.crashed for r in runs)
                    detail = f"failed {count}/{len(runs)} trials" + (f"; {detail}" if detail else "")
                rows.append((label, name, detail))
        return rows

    def failed_answers(self) -> dict[str, str]:
        """The first answer that failed, by case label. A crash has no answer."""
        found: dict[str, str] = {}
        for label, runs in self.runs():
            for run in runs:
                if not run.passed and not run.result.crashed:
                    found.setdefault(label, run.result.text)
        return found

    # ---- rendering --------------------------------------------------------
    def summary(self) -> str:
        """The result in one line."""
        k = self.trials
        if k > 1:
            crashes = f", {self.crashes} crashed" if self.crashes else ""
            return (
                f"{self.suite}: {self.pass_rate:.0%} of runs pass ({self.n} cases x {k} trials, "
                f"pass^{k} {self.pass_hat_k:.0%}, score {self.score:.2f}{crashes})"
            )
        crashes = f", {self.crashes} crashed" if self.crashes else ""
        passed = sum(c.passed for c in self.cases)
        return f"{self.suite}: {passed} of {self.n} cases pass (score {self.score:.2f}{crashes})"

    def to_markdown(self) -> str:
        """The full report as Markdown."""
        lines = [f"# keel report: {self.suite}", ""]
        k = self.trials
        if k > 1:
            lines.append(
                f"**{self.pass_rate:.0%} of runs pass** | pass^{k} `{self.pass_hat_k:.0%}` | "
                f"mean score `{self.score:.2f}` | {self.n} cases x {k} trials | {self.crashes} crashes"
            )
        else:
            lines.append(
                f"**{self.pass_rate:.0%} of cases pass** | mean score "
                f"`{self.score:.2f}` | {self.n} cases | {self.crashes} crashes"
            )
        lines += ["", "## By check", "", "| check | pass rate | mean score |", "|---|---|---|"]
        for name, stats in self.by_check().items():
            lines.append(f"| {_cell(name)} | {stats['pass_rate']:.0%} | {stats['score']:.2f} |")
        fails = self.failures()
        if fails:
            answers = self.failed_answers()
            lines += ["", "## Failures", "", "| case | check | detail | answer |", "|---|---|---|---|"]
            for label, check, detail in fails:
                answer = _quoted(answers[label]) if label in answers else ""
                lines.append(f"| {_cell(label)} | {_cell(check)} | {_cell(detail[:120])} | {answer} |")
        else:
            lines += ["", "All checks passed."]
        return "\n".join(lines)

    # ---- serialization (for baselines) -----------------------------------
    def to_dict(self) -> dict[str, Any]:
        """Labels, pass counts and scores as plain data, without inputs or answers."""
        return {
            "suite": self.suite,
            "pass_rate": self.pass_rate,
            "score": self.score,
            "n": self.n,
            "crashes": self.crashes,
            "by_check": self.by_check(),
            "cases": [_case_row(label, runs) for label, runs in self.runs()],
        }

    def save(self, path: str | os.PathLike[str]) -> None:
        """Write `to_dict()` to a JSON file, to compare against later."""
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)


def _counted(row: dict[str, Any], passes: int, n: int) -> dict[str, Any]:
    # Single runs keep the original baseline format; trials add pass counts.
    return {**row, "trials": n, "passes": passes} if n > 1 else row


def _case_row(label: str, runs: list[CaseReport]) -> dict[str, Any]:
    n = len(runs)
    outcomes = []
    for outs in zip(*(r.outcomes for r in runs), strict=True):
        passes = sum(o.passed for o in outs)
        row = {"name": outs[0].name, "passed": passes == n, "score": sum(o.score for o in outs) / n}
        outcomes.append(_counted(row, passes, n))
    passes = sum(r.passed for r in runs)
    row = {"label": label, "passed": passes == n, "score": sum(r.score for r in runs) / n}
    crashes = sum(r.result.crashed for r in runs)
    if crashes:  # absent when zero, so clean baselines keep their shape
        row["crashes"] = crashes
    return {**_counted(row, passes, n), "outcomes": outcomes}
