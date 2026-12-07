"""Direct tests for the public check helpers in keel.checks.

Until this file, the helpers were only exercised indirectly through Suite
checks: coverage showed regex, is_json, within, and similarity with no
direct tests at all. These tests pin the documented contracts from
checks.py's docstrings and the README quickstart.
"""

import re

import keel
from keel.checks import contains, is_json, not_contains, regex, similarity, within


# ---- contains ------------------------------------------------------------


def test_contains_single_needle_is_case_insensitive():
    assert contains("Go to Settings to reset your password", "RESET")
    assert not contains("Go to Settings", "billing")


def test_contains_any_needle_by_default():
    assert contains("open billing and choose cancel", ["reset", "cancel"])
    assert not contains("open billing", ["reset", "cancel"])


def test_contains_all_required_needs_every_needle():
    text = "reset your password from settings"
    assert contains(text, ["reset", "settings"], all_required=True)
    assert not contains(text, ["reset", "billing"], all_required=True)
    # the same input passes without all_required because one needle hits
    assert contains(text, ["reset", "billing"])


def test_contains_tolerates_empty_text_and_needles():
    assert not contains("", "reset")
    assert not contains(None, "reset")
    # no usable needles means nothing was required, so the check passes
    assert contains("anything", [])
    assert contains("anything", ["", ""])
    # empty needles are ignored when a real needle is present
    assert contains("reset it", ["", "reset"])
    assert not contains("leave it", ["", "reset"])


# ---- not_contains ----------------------------------------------------------


def test_not_contains_flags_banned_strings_case_insensitively():
    assert not_contains("your answer is ready", ["ssn", "password"])
    assert not not_contains("never share your Password", ["password"])
    assert not not_contains("the ssn field", "ssn")
    assert not_contains("clean output", "ssn")


# ---- regex -------------------------------------------------------------------


def test_regex_matches_anywhere_case_insensitively_by_default():
    assert regex("Order #12345 shipped", r"#\d+")
    assert regex("ERROR: tool failed", r"error:")
    assert not regex("all good", r"error:")


def test_regex_respects_explicit_flags_and_empty_text():
    assert not regex("ERROR: tool failed", r"error:", flags=0)
    assert regex("ERROR: tool failed", r"error:", flags=re.IGNORECASE)
    assert not regex("", r"error:")
    assert not regex(None, r"error:")


# ---- is_json -------------------------------------------------------------------


def test_is_json_accepts_objects_arrays_and_scalars():
    assert is_json('{"tool": "search", "ok": true}')
    assert is_json("[1, 2, 3]")
    assert is_json('"plain string"')
    assert is_json("42")


def test_is_json_rejects_non_json():
    assert not is_json("not json at all")
    assert not is_json("{unquoted: true}")
    assert not is_json("")
    assert not is_json(None)


# ---- within -------------------------------------------------------------------


def test_within_is_inclusive_of_the_limit():
    assert within(120, 500)
    assert within(500, 500)
    assert not within(501, 500)
    assert within(0.25, 0.25)
    assert not within(0.26, 0.25)


# ---- similarity -------------------------------------------------------------------


def test_similarity_identical_and_disjoint_text():
    assert similarity("the agent reset the password", "the agent reset the password") == 1.0
    assert similarity("alpha beta", "gamma delta") == 0.0


def test_similarity_empty_inputs():
    assert similarity("", "") == 1.0
    assert similarity(None, None) == 1.0
    assert similarity("something", "") == 0.0
    assert similarity("", "something") == 0.0


def test_similarity_is_jaccard_over_lowercased_word_sets():
    # intersection {the, quick, fox} = 3, union {the, quick, brown, red, fox} = 5
    assert similarity("the quick brown fox", "the quick red fox") == 3 / 5
    # case and repeated words do not change the word sets
    assert similarity("Reset reset RESET", "reset") == 1.0


def test_helpers_are_exported_at_package_top_level():
    assert keel.contains is contains
    assert keel.not_contains is not_contains
    assert keel.regex is regex
    assert keel.is_json is is_json
    assert keel.within is within
    assert keel.similarity is similarity
