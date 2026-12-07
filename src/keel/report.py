"""Report objects and rendering.

A Report aggregates per-case, per-check outcomes into something you can read,
print in CI, save as a baseline, and diff against a later run.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .core import Case, CheckOutcome, Result


@dataclass
class CaseReport:
    case: Case
    result: Result
    outcomes: list[CheckOutcome]

    @property
    def passed(self) -> bool:
        return all(o.passed for o in self.outcomes)

    @property
    def score(self) -> float:
        total_w = sum(o.weight for o in self.outcomes) or 1.0
        return sum(o.score * o.weight for o in self.outcomes) / total_w


@dataclass
class Report:
    suite: str
    cases: list[CaseReport] = field(default_factory=list)

    # ---- headline numbers -------------------------------------------------
    @property
    def n(self) -> int:
        return len(self.cases)

    @property
    def pass_rate(self) -> float:
        if not self.cases:
            return 0.0
        return sum(1 for c in self.cases if c.passed) / self.n

    @property
    def score(self) -> float:
        if not self.cases:
            return 0.0
        return sum(c.score for c in self.cases) / self.n

    @property
    def crashes(self) -> int:
        return sum(1 for c in self.cases if c.result.crashed)

    def by_check(self) -> dict[str, dict[str, float]]:
        """Per-check pass rate and mean score across all cases."""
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
        """(case label, check name, detail) for every failed check."""
        rows = []
        for i, c in enumerate(self.cases):
            for o in c.outcomes:
                if not o.passed:
                    detail = o.detail or ("crashed: " + (c.result.error or "").splitlines()[-1] if c.result.crashed else "")
                    rows.append((c.case.label(i), o.name, detail))
        return rows

    # ---- rendering --------------------------------------------------------
    def summary(self) -> str:
        line = (
            f"{self.suite}: {self.pass_rate:.0%} cases pass "
            f"({self.n} cases, score {self.score:.2f}, {self.crashes} crashes)"
        )
        return line

    def to_markdown(self) -> str:
        lines = [f"# keel report: {self.suite}", ""]
        lines.append(
            f"**{self.pass_rate:.0%} of cases pass** | mean score "
            f"`{self.score:.2f}` | {self.n} cases | {self.crashes} crashes"
        )
        lines += ["", "## By check", "", "| check | pass rate | mean score |", "|---|---|---|"]
        for name, stats in self.by_check().items():
            lines.append(f"| {name} | {stats['pass_rate']:.0%} | {stats['score']:.2f} |")
        fails = self.failures()
        if fails:
            lines += ["", "## Failures", "", "| case | check | detail |", "|---|---|---|"]
            for label, check, detail in fails:
                lines.append(f"| {label} | {check} | {detail[:120]} |")
        else:
            lines += ["", "All checks passed."]
        return "\n".join(lines)

    def to_html(self) -> str:
        rows = "".join(
            f"<tr><td>{n}</td><td>{s['pass_rate']:.0%}</td><td>{s['score']:.2f}</td></tr>"
            for n, s in self.by_check().items()
        )
        return (
            "<table border='1' cellpadding='6' style='border-collapse:collapse'>"
            f"<caption>{self.suite}: {self.pass_rate:.0%} pass, score {self.score:.2f}</caption>"
            "<tr><th>check</th><th>pass rate</th><th>mean score</th></tr>"
            f"{rows}</table>"
        )

    # ---- serialization (for baselines) -----------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "suite": self.suite,
            "pass_rate": self.pass_rate,
            "score": self.score,
            "n": self.n,
            "crashes": self.crashes,
            "by_check": self.by_check(),
            "cases": [
                {
                    "label": c.case.label(i),
                    "passed": c.passed,
                    "score": c.score,
                    "outcomes": [
                        {"name": o.name, "passed": o.passed, "score": o.score}
                        for o in c.outcomes
                    ],
                }
                for i, c in enumerate(self.cases)
            ],
        }

    def save(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)
