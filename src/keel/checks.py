"""Composable check helpers.

These are small, honest predicates you use *inside* your own checks. keel does
not try to guess what "correct" means for your agent. You write a check function
that takes (case, result) and returns a bool, a float score in 0..1, or a
CheckOutcome. These helpers make the common cases one-liners.

Example:

    @suite.check
    def answers(case, result):
        return contains(result.text, case.expected)

    @suite.check(name="no_pii_leak")
    def safe(case, result):
        return not_contains(result.text, ["ssn", "password"])
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Iterable


def contains(text: str, needles: Iterable[str] | str, *, all_required: bool = False) -> bool:
    """True if `text` contains the needle(s), case-insensitive."""
    if isinstance(needles, str):
        needles = [needles]
    hay = (text or "").lower()
    hits = [n.lower() in hay for n in needles if n]
    if not hits:
        return True
    return all(hits) if all_required else any(hits)


def not_contains(text: str, banned: Iterable[str] | str) -> bool:
    """True if `text` contains none of the banned strings. Good for safety checks."""
    return not contains(text, banned, all_required=False)


def regex(text: str, pattern: str, flags: int = re.IGNORECASE) -> bool:
    """True if `pattern` matches anywhere in `text`."""
    return re.search(pattern, text or "", flags) is not None


def is_json(text: str) -> bool:
    """True if `text` parses as JSON. Common requirement for tool-calling agents."""
    try:
        json.loads(text)
        return True
    except (ValueError, TypeError):
        return False


def within(value: float, limit: float) -> bool:
    """True if value <= limit. Handy for latency or token budgets."""
    return value <= limit


def similarity(a: str, b: str) -> float:
    """Cheap token-overlap similarity in 0..1 (Jaccard over words).

    Not a semantic score. It is a dependency-free proxy useful for regression
    detection: if an answer drifts far from a known-good reference, the overlap
    drops. Swap in an embedding score when you want real semantics.
    """
    sa = set((a or "").lower().split())
    sb = set((b or "").lower().split())
    if not sa and not sb:
        return 1.0
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)

def keyed_rows(
    rows: object,
    expected: Mapping[str, Mapping[str, object]],
    *,
    key: str = "id",
) -> tuple[bool, str]:
    """Compare selected scalar fields by unique row ID, not by row position.

    Expected IDs must be non-empty strings. Expected fields should be JSON
    scalars; exact types deliberately distinguish, for example, 1 and true.
    Extra fields are allowed. Extra or duplicate rows are not.
    """
    if not isinstance(rows, list):
        return False, "expected a list of rows"
    seen: set[str] = set()
    for row in rows:
        identity = row.get(key) if isinstance(row, Mapping) else None
        if not isinstance(identity, str) or not identity:
            return False, "row is missing a non-empty string key"
        if identity in seen:
            return False, f"duplicate key: {identity}"
        if identity not in expected:
            return False, f"unexpected key: {identity}"
        seen.add(identity)
        for field, value in expected[identity].items():
            if field not in row or type(row[field]) is not type(value) or row[field] != value:
                return False, f"field {field} differs for {identity}"
    missing = set(expected) - seen
    if missing:
        return False, "missing keys: " + ", ".join(sorted(missing))
    return True, "all keyed rows match"
