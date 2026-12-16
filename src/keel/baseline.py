"""Baselines and regression detection.

This is the headline feature. Run your suite, save it as a baseline, and on every
later run compare against it. keel tells you exactly what got worse: which checks
dropped, which cases newly fail, and whether the overall score regressed past a
threshold you set. Wire `Diff.ok` into CI and a bad change cannot ship quietly.

Reports run with `trials` are compared on pass counts with exact tests instead
(see `keel.stats`), so a sampled agent's bad draw does not fail the build.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from . import stats
from .report import Report


@dataclass
class Diff:
    threshold: float
    score_before: float
    score_after: float
    regressions: list[str] = field(default_factory=list)
    improvements: list[str] = field(default_factory=list)
    alpha: float | None = None  # set when trials were compared on pass counts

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
        gate = (
            f"family-wise alpha `{self.alpha:.2f}`" if self.alpha is not None
            else f"threshold `{self.threshold:.2f}`"
        )
        lines.append(
            f"Overall score `{self.score_before:.2f}` -> `{self.score_after:.2f}` "
            f"(`{self.score_delta:+.2f}`), {gate}."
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


def compare(
    baseline: "Report | dict | str",
    current: "Report | dict",
    threshold: float = 0.05,
    *,
    alpha: float = 0.05,
) -> Diff:
    """Compare a new report against a baseline.

    A regression is a score drop greater than `threshold`, a pass becoming a
    failure, a falling check pass rate, new crashes, or a removed baseline case
    or check. Compare individual cases and their check outcomes as well as
    aggregates so one recovery cannot hide another regression. Improvements
    are the same score and pass signals in the good direction.

    If either report ran cases more than once (`trials`), a case regresses only
    when its pass count drops significantly, and so does the whole run when a
    drop is spread across cases. The chance that an unchanged agent fails the
    gate is at most `alpha`. Removed cases and checks still always fail it.
    """
    base = _load(baseline)
    curr = current.to_dict() if isinstance(current, Report) else current
    if any(row.get("trials", 1) > 1 for row in base.get("cases", []) + curr.get("cases", [])):
        return _compare_trials(base, curr, threshold, alpha)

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


def _counts(row: dict[str, Any]) -> tuple[int, int]:
    """(passes, trials) for a case or outcome row; single-run rows count 0 or 1."""
    n = row.get("trials", 1)
    return row.get("passes", n if row["passed"] else 0), n


def _moved(before: dict[str, Any], after: dict[str, Any], worse: bool) -> str:
    """Pass counts of one case or outcome, before -> after, if they moved that way."""
    (kb, nb), (ka, na) = _counts(before), _counts(after)
    if (ka * nb < kb * na) if worse else (ka * nb > kb * na):
        return f"{kb}/{nb}->{ka}/{na}"
    return ""


def _compare_trials(base: dict[str, Any], curr: dict[str, Any], threshold: float, alpha: float) -> Diff:
    regressions: list[str] = []
    base_checks, curr_checks = base.get("by_check", {}), curr.get("by_check", {})
    regressions += [f"check `{name}` removed" for name in base_checks if name not in curr_checks]

    pairs: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    curr_cases = _index_rows(curr.get("cases", []), "label")
    for key, b in _index_rows(base.get("cases", []), "label").items():
        c = curr_cases.get(key)
        if c is None:
            regressions.append(f"case `{key[0]}` removed")
            continue
        after = _index_rows(c.get("outcomes", []), "name")
        for (name, n) in _index_rows(b.get("outcomes", []), "name"):
            if (name, n) not in after and (name not in base_checks or name in curr_checks):
                regressions.append(f"case `{key[0]}`: check `{name}` removed")
        pairs.append((key[0], b, c))

    # One exact test per case, plus one across all cases for a drop spread thin.
    strata = [stats.stratum(_counts(b), _counts(c)) for _, b, c in pairs]
    tests = [([s], label, b, c) for s, (label, b, c) in zip(strata, pairs)]
    if len(pairs) > 1:
        tests.append((strata, None, None, None))

    def significant(worse: bool) -> list[str]:
        results = [stats.tail(t[0], lower=worse) for t in tests]
        level = stats.tarone([p_min for _, p_min in results], alpha)
        found = []
        for (group, label, b, c), (p, _) in zip(tests, results):
            if p > level:
                continue
            if label is None:
                kb, nb = sum(k - x for x, _, k, _ in group), sum(t - n for _, n, _, t in group)
                ka, na = sum(x for x, *_ in group), sum(n for _, n, *_ in group)
                found.append(f"all cases pass {kb}/{nb}->{ka}/{na} (p={p:.2g})")
                continue
            checks = [
                f"`{o['name']}` {moved}"
                for o, o2 in zip(b.get("outcomes", []), c.get("outcomes", []))
                if o["name"] == o2["name"] and (moved := _moved(o, o2, worse))
            ]
            found.append(
                f"case `{label}` pass {_moved(b, c, worse)} (p={p:.2g})"
                + (": " + ", ".join(checks) if checks else "")
            )
        return found

    return Diff(
        threshold=threshold,
        score_before=base.get("score", 0.0),
        score_after=curr.get("score", 0.0),
        regressions=regressions + significant(worse=True),
        improvements=significant(worse=False),
        alpha=alpha,
    )
