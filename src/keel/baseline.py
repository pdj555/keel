"""Baselines and regression detection.

This is the headline feature. Run your suite, save it as a baseline, and on every
later run compare against it. keel tells you exactly what got worse: which checks
dropped, which cases newly fail, and whether the overall score regressed past a
threshold you set. Wire `Diff.ok` into CI and a bad change cannot ship quietly.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .report import Report


@dataclass
class Diff:
    threshold: float
    score_before: float
    score_after: float
    regressions: list[str] = field(default_factory=list)
    improvements: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """True if nothing regressed past the threshold. Use this as a CI gate."""
        return not self.regressions

    @property
    def score_delta(self) -> float:
        return self.score_after - self.score_before

    def summary(self) -> str:
        verdict = "OK" if self.ok else "REGRESSION"
        return (
            f"[{verdict}] score {self.score_before:.2f} -> {self.score_after:.2f} "
            f"({self.score_delta:+.2f}); {len(self.regressions)} regressions, "
            f"{len(self.improvements)} improvements"
        )

    def to_markdown(self) -> str:
        lines = [f"## keel diff ({'OK' if self.ok else 'REGRESSION'})", ""]
        lines.append(
            f"Overall score `{self.score_before:.2f}` -> `{self.score_after:.2f}` "
            f"(`{self.score_delta:+.2f}`), threshold `{self.threshold:.2f}`."
        )
        if self.regressions:
            lines += ["", "**Regressions**"]
            lines += [f"- {r}" for r in self.regressions]
        if self.improvements:
            lines += ["", "**Improvements**"]
            lines += [f"- {i}" for i in self.improvements]
        if self.ok and not self.improvements:
            lines += ["", "No material change."]
        return "\n".join(lines)


def _load(baseline: "Report | dict | str") -> dict[str, Any]:
    if isinstance(baseline, Report):
        return baseline.to_dict()
    if isinstance(baseline, str):
        with open(baseline) as f:
            return json.load(f)
    return baseline


def _index_rows(rows: list[dict[str, Any]], field: str) -> dict[tuple[str, int], dict[str, Any]]:
    """Match names in occurrence order without discarding duplicate rows."""
    indexed: dict[tuple[str, int], dict[str, Any]] = {}
    counts: dict[str, int] = {}
    for row in rows:
        name = row[field]
        occurrence = counts.get(name, 0)
        indexed[(name, occurrence)] = row
        counts[name] = occurrence + 1
    return indexed


def compare(baseline: "Report | dict | str", current: "Report | dict", threshold: float = 0.05) -> Diff:
    """Compare a new report against a baseline.

    A regression is a score drop greater than `threshold`, a pass becoming a
    failure, a falling check pass rate, new crashes, or a removed baseline case
    or check. Compare individual cases and their check outcomes as well as
    aggregates so one recovery cannot hide another regression. Improvements
    are the same score and pass signals in the good direction.
    """
    base = _load(baseline)
    curr = current.to_dict() if isinstance(current, Report) else current

    regressions: list[str] = []
    improvements: list[str] = []

    base_checks = base.get("by_check", {})
    curr_checks = curr.get("by_check", {})
    for name in base_checks:
        if name not in curr_checks:
            regressions.append(f"check `{name}` removed")
    for name, c in curr_checks.items():
        b = base_checks.get(name)
        if b is None:
            continue
        ds = c["score"] - b["score"]
        dp = c["pass_rate"] - b["pass_rate"]
        if ds < -threshold or dp < -1e-9:
            regressions.append(
                f"`{name}` pass {b['pass_rate']:.0%}->{c['pass_rate']:.0%}, "
                f"score {b['score']:.2f}->{c['score']:.2f}"
            )
        elif ds > threshold or dp > 1e-9:
            improvements.append(
                f"`{name}` pass {b['pass_rate']:.0%}->{c['pass_rate']:.0%}, "
                f"score {b['score']:.2f}->{c['score']:.2f}"
            )

    curr_cases = _index_rows(curr.get("cases", []), "label")
    for key, b in _index_rows(base.get("cases", []), "label").items():
        label = f"case `{key[0]}`"
        c = curr_cases.get(key)
        if c is None:
            regressions.append(f"{label} removed")
            continue

        ds = c["score"] - b["score"]
        detail = (
            f"{label} pass {b['passed']}->{c['passed']}, "
            f"score {b['score']:.2f}->{c['score']:.2f}"
        )
        if (b["passed"] and not c["passed"]) or ds < -threshold:
            regressions.append(detail)
        elif (c["passed"] and not b["passed"]) or ds > threshold:
            improvements.append(detail)

        curr_outcomes = _index_rows(c.get("outcomes", []), "name")
        for outcome_key, before in _index_rows(b.get("outcomes", []), "name").items():
            name = outcome_key[0]
            after = curr_outcomes.get(outcome_key)
            if after is None:
                # A globally removed check was already reported above.
                if name not in base_checks or name in curr_checks:
                    regressions.append(f"{label}: check `{name}` removed")
                continue
            ds = after["score"] - before["score"]
            detail = (
                f"{label}, check `{name}` pass {before['passed']}->{after['passed']}, "
                f"score {before['score']:.2f}->{after['score']:.2f}"
            )
            if (before["passed"] and not after["passed"]) or ds < -threshold:
                regressions.append(detail)
            elif (after["passed"] and not before["passed"]) or ds > threshold:
                improvements.append(detail)

    # overall score and crash regressions
    if curr.get("score", 0) - base.get("score", 0) < -threshold:
        regressions.append(
            f"overall score {base.get('score', 0):.2f}->{curr.get('score', 0):.2f}"
        )
    if curr.get("crashes", 0) > base.get("crashes", 0):
        regressions.append(
            f"crashes {base.get('crashes', 0)}->{curr.get('crashes', 0)}"
        )

    return Diff(
        threshold=threshold,
        score_before=base.get("score", 0.0),
        score_after=curr.get("score", 0.0),
        regressions=regressions,
        improvements=improvements,
    )
