"""Baselines and regression detection.

Save a run as a baseline; compare every later run against it. A regression is
reported per case, so a fix elsewhere can't hide a break.

With one run per case, a case regresses when it stops passing or its score
drops by more than `threshold`. With `trials`, a case regresses only when its
pass count drops significantly (exact tests, see `keel.stats`): an unchanged
sampled agent fails the gate with probability at most `alpha`. The baseline can
have more trials than the run. It is paid for once and judges every later run.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

from . import stats
from .report import Report

Row = dict[str, Any]

_EPS = 1e-9  # 0.95 - 1.0 is -0.05000000000000004; a drop of exactly the threshold isn't one


@dataclass
class Diff:
    """What changed between two runs. `compare` returns it.

    Attributes:
        threshold: The score drop allowed.
        score_before: Overall score of the baseline.
        score_after: Overall score of the new run.
        regressions: One line for each thing that got worse.
        improvements: One line for each thing that got better.
        alpha: The false-alarm rate allowed, or None without trials.
        added: Cases and checks the baseline does not have, so nothing compared them.

    Example:
        before = suite.evaluate(cases, agent)
        after = suite.evaluate(cases, lambda query: "Open Settings to reset password.")
        diff = keel.compare(before, after)
        diff.ok  # False
        diff.regressions  # ['cancel: on_topic broke']
    """

    threshold: float
    score_before: float
    score_after: float
    regressions: list[str] = field(default_factory=list)
    improvements: list[str] = field(default_factory=list)
    alpha: float | None = None
    added: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """True if nothing regressed. This is the gate."""
        return not self.regressions

    @property
    def score_delta(self) -> float:
        """Change in the overall score."""
        return self.score_after - self.score_before

    def to_dict(self) -> dict[str, Any]:
        """The verdict as plain data. `keel diff --json` prints this."""
        return {
            "ok": self.ok,
            "score_before": self.score_before,
            "score_after": self.score_after,
            "threshold": self.threshold,
            "alpha": self.alpha,
            "regressions": self.regressions,
            "improvements": self.improvements,
            "added": self.added,
        }

    def summary(self) -> str:
        """The verdict in one line, then one line per regression, then what was not compared."""

        def count(n: int, word: str) -> str:
            return f"{n} {word}" + ("" if n == 1 else "s")

        if self.ok:
            head = "OK: no regressions"
            if self.improvements:
                head += f", {count(len(self.improvements), 'improvement')}"
        else:
            head = f"FAIL: {count(len(self.regressions), 'regression')}"
        lines = [head] + [f"  {r}" for r in self.regressions]
        if self.added:
            lines.append(f"not in the baseline, so not compared: {some(self.added)}")
        return "\n".join(lines)

    def to_markdown(self) -> str:
        """The verdict, regressions and improvements as Markdown."""
        gate = (
            f"exact tests at family-wise alpha {self.alpha:g}"
            if self.alpha is not None
            else f"score threshold {self.threshold:g}"
        )
        lines = [
            f"## keel: {'OK' if self.ok else 'FAIL'}",
            "",
            f"Score {self.score_before:.2f} -> {self.score_after:.2f}; {gate}.",
        ]
        for title, items in (
            ("Regressions", self.regressions),
            ("Improvements", self.improvements),
            ("Not in the baseline, so not compared", self.added),
        ):
            if items:
                lines += ["", f"**{title}**", ""] + [f"- {i}" for i in items]
        return "\n".join(lines)


def some(items: list[str], most: int = 5) -> str:
    return ", ".join(items[:most]) + (f" and {len(items) - most} more" if len(items) > most else "")


def compare(
    baseline: Report | dict | str | os.PathLike[str],
    current: Report | dict,
    threshold: float = 0.05,
    *,
    alpha: float = 0.05,
) -> Diff:
    """Compare a run to a baseline, case by case.

    A removed case or check always counts as a regression. A gate that passes
    because the failing test was deleted is not a gate. A new one can't be
    compared until you update the baseline, so `Diff.added` names it.

    Args:
        baseline: A `Report`, its dict, or the path of a saved one.
        current: The run to judge.
        threshold: With one run per case, the score drop that counts as a
            regression.
        alpha: With trials, the most often an unchanged agent may fail the gate.

    Raises:
        ValueError: One run per case was compared to several, or there were too
            few to show that a case broke, or `alpha` is not between 0 and 1.

    Example:
        suite.evaluate(cases, agent).save("baseline.json")

        diff = keel.compare("baseline.json", suite.evaluate(cases, agent))
        assert diff.ok, diff.summary()
    """
    if not 0 < alpha < 1:
        raise ValueError(f"alpha must be between 0 and 1, got {alpha!r}")
    base = _load(baseline)
    curr = current.to_dict() if isinstance(current, Report) else current
    check_trials(trials_in(base), trials_in(curr), alpha)
    removed, added, pairs = _match(base, curr)
    sampled = any(row.get("trials", 1) > 1 for row in base.get("cases", []) + curr.get("cases", []))
    worse, better = (_by_count if sampled else _by_run)(pairs, threshold, alpha)
    return Diff(
        threshold=threshold,
        score_before=base.get("score", 0.0),
        score_after=curr.get("score", 0.0),
        regressions=removed + worse,
        improvements=better,
        alpha=alpha if sampled else None,
        added=added,
    )


def trials_in(run: Row) -> int:
    """Runs per case in a saved run."""
    return max((case.get("trials", 1) for case in run.get("cases", [])), default=1)


def _times(n: int) -> str:
    return "once" if n == 1 else f"{n} times"


def check_trials(before: int, after: int, alpha: float) -> None:
    """Refuse two runs that can't be compared. Beyond that, they need not be the same size."""
    if before != after and 1 in (before, after):
        # One run per case is compared on scores, several on pass counts.
        raise ValueError(
            f"the baseline ran each case {_times(before)} and this run {_times(after)}. "
            "One run can't be compared to several: change --trials, or save the baseline again"
        )
    check_power(min(before, after), alpha)


def check_power(trials: int, alpha: float) -> None:
    fewest = stats.fewest_trials(alpha)
    if 1 < trials < fewest:
        # Even a case that goes from always passing to never passing would not fail the gate.
        raise ValueError(f"{trials} trials are too few to show that a case broke. Use {fewest} or more")


def unprotected(report: Report) -> list[str]:
    """The cases that already do as badly as they can. Against this run, nothing they do is worse."""
    return [
        label for label, runs in report.runs() if all(run.result.crashed or run.score == 0 for run in runs)
    ]


NOTHING_WORKS = "not saved as the baseline: no case works, so a broken agent could never do worse"


def _load(baseline: Report | dict | str | os.PathLike[str]) -> Row:
    if isinstance(baseline, Report):
        return baseline.to_dict()
    if isinstance(baseline, (str, os.PathLike)):
        with open(baseline, encoding="utf-8") as f:
            return json.load(f)
    return baseline


def _index(rows: list[Row], key: str) -> dict[tuple[str, int], Row]:
    """Key rows by name and occurrence, so duplicate names still pair up in order."""
    out: dict[tuple[str, int], Row] = {}
    seen: dict[str, int] = {}
    for row in rows:
        name = row[key]
        out[(name, seen.get(name, 0))] = row
        seen[name] = seen.get(name, 0) + 1
    return out


def _match(base: Row, curr: Row) -> tuple[list[str], list[str], list[tuple[str, Row, Row]]]:
    """What was removed, what was added, and the (label, before, after) pairs both runs have."""
    base_checks, curr_checks = base.get("by_check", {}), curr.get("by_check", {})
    gone = {name for name in base_checks if name not in curr_checks}
    removed = [f"check {name}: removed" for name in base_checks if name in gone]
    pairs = []
    before, after = _index(base.get("cases", []), "label"), _index(curr.get("cases", []), "label")
    added = [label for label, n in after if (label, n) not in before]
    added += [f"check {name}" for name in curr_checks if name not in base_checks]
    for key, b in before.items():
        c = after.get(key)
        if c is None:
            removed.append(f"{key[0]}: removed")
            continue
        had, has = _index(b.get("outcomes", []), "name"), _index(c.get("outcomes", []), "name")
        removed += [
            f"{key[0]}: check {name} removed" for name, n in had if (name, n) not in has and name not in gone
        ]
        new = [name for name, n in has if (name, n) not in had]
        added += [f"{key[0]}: check {name}" for name in new if name in base_checks]
        pairs.append((key[0], b, _without_new_checks(c, [has[k] for k in has if k in had]) if new else c))
    return removed, added, pairs


def _without_new_checks(row: Row, shared: list[Row]) -> Row:
    """The case's pass count on the checks the baseline also has.

    A saved run doesn't say which trials a new check failed, so this is the most
    that can have passed the others. A new check never fails the gate.
    """
    n = row.get("trials", 1)
    if n == 1:  # one run per case is compared check by check
        return row
    passes = min([n - row.get("crashes", 0)] + [_counts(o)[0] for o in shared])
    return {**row, "passes": passes, "passed": passes == n}


def _counts(row: Row) -> tuple[int, int]:
    """(passes, trials); a single-run row counts 0 or 1."""
    n = row.get("trials", 1)
    return row.get("passes", n if row["passed"] else 0), n


def _rate(row: Row) -> str:
    k, n = _counts(row)
    return f"{k}/{n}"


def _checks(b: Row, c: Row, worse: bool) -> list[str]:
    """Checks whose pass count moved in one direction within a case."""
    after = _index(c.get("outcomes", []), "name")
    moved = []
    for key, o in _index(b.get("outcomes", []), "name").items():
        o2 = after.get(key)
        if o2 is None:
            continue
        (kb, nb), (ka, na) = _counts(o), _counts(o2)
        if (ka * nb < kb * na) if worse else (ka * nb > kb * na):
            moved.append(f"{key[0]} {ka}/{na}")
    if worse and c.get("crashes"):
        moved.append("crashed")
    return moved


def _by_run(pairs: list[tuple[str, Row, Row]], threshold: float, alpha: float) -> tuple[list[str], list[str]]:
    """One run per case: a check that stops passing regresses, and so does a
    score drop past `threshold`, even inside a case that was already failing."""
    worse, better = [], []
    for label, b, c in pairs:
        broke, fixed, down, up = [], [], [], []
        before, after = _index(b.get("outcomes", []), "name"), _index(c.get("outcomes", []), "name")
        for key, o in before.items():
            o2 = after.get(key)
            if o2 is None:
                continue
            ds = o2["score"] - o["score"]
            moved = f"{key[0]} {o['score']:.2f} -> {o2['score']:.2f}"
            if o["passed"] and not o2["passed"]:
                broke.append(key[0])
            elif o2["passed"] and not o["passed"]:
                fixed.append(key[0])
            elif ds < -threshold - _EPS:
                down.append(moved)
            elif ds > threshold + _EPS:
                up.append(moved)
        notes_w = ([f"{', '.join(broke)} broke"] if broke else []) + down
        if c.get("crashes") and not b.get("crashes"):
            notes_w = ["crashed"]  # checks on a crashed run's empty output are noise
        notes_b = ([f"{', '.join(fixed)} fixed"] if fixed else []) + up
        # With the same checks, only new weights can move the case's score further than any check's.
        # A new check moves it too, but nothing compares that one yet.
        ds = c["score"] - b["score"] if before.keys() == after.keys() else 0.0
        score = f"score {b['score']:.2f} -> {c['score']:.2f}"
        if notes_w or ds < -threshold - _EPS:
            worse.append(f"{label}: " + "; ".join(notes_w or [score]))
        if notes_b or (ds > threshold + _EPS and not notes_w):
            better.append(f"{label}: " + "; ".join(notes_b or [score]))
    return worse, better


def _by_count(
    pairs: list[tuple[str, Row, Row]], threshold: float, alpha: float
) -> tuple[list[str], list[str]]:
    """Trials: a case regresses only on a significant drop in its pass count.

    One exact test per case, plus one across all cases for a drop spread thin.
    Tarone's correction keeps the family-wise false-alarm rate at most alpha.
    """
    strata = [stats.stratum(_counts(b), _counts(c)) for _, b, c in pairs]
    tests: list[tuple[list[stats.Stratum], str | None, Row | None, Row | None]] = [
        ([s], label, b, c) for s, (label, b, c) in zip(strata, pairs, strict=True)
    ]
    # With one case that varied, the test across all cases is that case's test again. Running
    # both would halve the level for nothing, and miss a case that broke in a steady suite.
    if sum(0 < k < total for _, _, k, total in strata) > 1:
        tests.append((strata, None, None, None))

    def significant(worse: bool) -> list[str]:
        results = [stats.tail(group, lower=worse) for group, *_ in tests]
        level = stats.tarone([p_min for _, p_min in results], alpha)
        found = []
        for (group, label, b, c), (p, _) in zip(tests, results, strict=True):
            if p > level:
                continue
            if b is None or c is None:
                if found:  # a case already says so
                    continue
                kb = sum(k - x for x, _, k, _ in group)
                nb = sum(t - n for _, n, _, t in group)
                ka, na = sum(s[0] for s in group), sum(s[1] for s in group)
                found.append(f"all cases: {kb}/{nb} -> {ka}/{na}, p={p:.2g}")
            else:
                notes = _checks(b, c, worse)
                line = f"{label}: {_rate(b)} -> {_rate(c)}, p={p:.2g}"
                found.append(line + (f" ({', '.join(notes)})" if notes else ""))
        return found

    return significant(True), significant(False)
