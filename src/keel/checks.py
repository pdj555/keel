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
from collections.abc import Iterable, Mapping


def contains(text: str, needles: Iterable[str] | str, *, all_required: bool = False) -> bool:
    """True if the text contains the string, ignoring case.

    Args:
        text: The text to search.
        needles: A string, or several.
        all_required: With several, require every one instead of any one.

    Example:
        keel.contains("Open Settings", "settings")  # True
        keel.contains("Open Settings", ["settings", "billing"])  # True
        keel.contains("Open Settings", ["settings", "billing"], all_required=True)  # False
    """
    if isinstance(needles, str):
        needles = [needles]
    hay = (text or "").lower()
    hits = [n.lower() in hay for n in needles if n]
    if not hits:
        return True
    return all(hits) if all_required else any(hits)


def not_contains(text: str, banned: Iterable[str] | str) -> bool:
    """True if the text contains none of the banned strings, ignoring case.

    Args:
        text: The text to search.
        banned: A string, or several.

    Example:
        keel.not_contains("Open Settings", ["contact support", "not sure"])  # True
    """
    banned = [banned] if isinstance(banned, str) else banned
    hay = (text or "").lower()
    return not any(word.lower() in hay for word in banned if word)


def regex(text: str, pattern: str, flags: int = re.IGNORECASE) -> bool:
    r"""True if the pattern matches anywhere in the text. Ignores case by default.

    Args:
        text: The text to search.
        pattern: A regular expression.
        flags: Flags from `re`. Pass 0 to match case.

    Example:
        keel.regex("Order A-1042 is ready", r"[A-Z]-\d{4}")  # True
    """
    return re.search(pattern, text or "", flags) is not None


def is_json(text: str) -> bool:
    """True if the text parses as JSON.

    Example:
        keel.is_json('{"total": 40}')  # True
        keel.is_json("Total: 40")  # False
    """
    try:
        json.loads(text)
        return True
    except (ValueError, TypeError):
        return False


def keyed_rows(
    rows: object,
    expected: Mapping[str, Mapping[str, object]],
    *,
    key: str = "id",
) -> tuple[bool, str]:
    """Compare extracted rows to the expected ones by ID, whatever their order.

    Catches right values on the wrong row. Fields you did not list may differ.
    Missing, extra and duplicate rows fail. Types must match, so 1 is not true.

    Args:
        rows: A list of dicts, such as the agent's parsed output.
        expected: The fields each row must have, by ID.
        key: The field that holds the ID.

    Returns:
        Whether it passed, and why. Return it straight from a check.

    Example:
        expected = {"A-1": {"total": 40}, "A-2": {"total": 75}}
        swapped = [{"id": "A-1", "total": 75}, {"id": "A-2", "total": 40}]
        keel.keyed_rows(swapped, expected)  # (False, 'field total differs for A-1')

        @suite.check
        def right_rows(case, result):
            return keel.keyed_rows(json.loads(result.text), case.expected)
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
