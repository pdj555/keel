"""Write docs/src/reference.json: everything on the site that comes from the code.

    python docs/reference.py

The Python and command-line pages, the comparison on the home page, the rules on
the baselines page and the squares on the trials page are all built from this file.
Each verdict in it is keel's own output. tests/test_docs.py fails when it is stale.
"""

from __future__ import annotations

import argparse
import inspect
import json
import re
import textwrap
from pathlib import Path

import keel
from keel.cli import EXIT_CODES, STARTER, build_parser

OUT = Path(__file__).parent / "src" / "reference.json"

# What the Python page lists, in reading order. Every public name must be here.
SECTIONS = [
    ("Run", "", ["Suite", "Case"]),
    ("Inside a check", "", ["Result", "Recorder", "Step", "CheckOutcome"]),
    (
        "Ready-made checks",
        "Call these inside your own check and return what they return.",
        ["contains", "not_contains", "regex", "is_json", "keyed_rows"],
    ),
    ("Results", "", ["Report", "CaseReport"]),
    ("Compare two runs", "", ["compare", "Diff", "assert_no_regression"]),
    ("Judges", "", ["llm_judge", "parse_score"]),
    (
        "Providers",
        "Each returns a `Model`, a function that takes a prompt and returns the reply. "
        "They need the vendor's package, which `keel-evals[all]` installs.",
        [
            "providers.anthropic",
            "providers.openai",
            "providers.xai",
            "providers.openrouter",
            "providers.panel",
            "providers.ProviderError",
        ],
    ),
]


# ---- Python ---------------------------------------------------------------
def _doc(obj) -> dict:
    """Split a docstring into its text and its Args, Attributes, Returns, Raises and Example."""
    parts = re.split(r"^(Args|Attributes|Returns|Raises|Example):\n", inspect.getdoc(obj) or "", flags=re.M)
    out: dict = {"text": [" ".join(p.split()) for p in parts[0].split("\n\n") if p.strip()]}
    for title, body in zip(parts[1::2], parts[2::2], strict=True):
        body = textwrap.dedent(body).strip()
        if title == "Returns":
            out["returns"] = " ".join(body.split())
        elif title == "Example":
            out["example"] = body
        else:
            items = re.findall(r"^(\w+): (.+(?:\n +.+)*)", body, flags=re.M)
            out["raises" if title == "Raises" else "about"] = {k: " ".join(v.split()) for k, v in items}
    return out


def _signature(name: str, obj) -> str:
    signature = inspect.signature(obj)
    parts, star = [], False
    for p in signature.parameters.values():
        if p.name == "self":
            continue
        if p.kind is p.KEYWORD_ONLY and not star:
            parts.append("*")
        star = star or p.kind in (p.KEYWORD_ONLY, p.VAR_POSITIONAL)
        text = ("*" if p.kind is p.VAR_POSITIONAL else "") + p.name
        typed = p.annotation is not p.empty
        text += f": {p.annotation}" if typed else ""
        if p.default is not p.empty:
            default = json.dumps(p.default) if isinstance(p.default, str) else repr(p.default)
            default = "..." if default in ("<factory>", "nan") else default
            text += (" = " if typed else "=") + default
        parts.append(text)
    returns = signature.return_annotation
    end = f" -> {returns}" if returns not in (signature.empty, None, "None") else ""
    line = f"{name}({', '.join(parts)}){end}"
    if len(line) <= 72:
        return line
    return f"{name}(\n" + "".join(f"    {part},\n" for part in parts) + f"){end}"


def _entry(path: str) -> dict:
    obj = keel
    for part in path.split("."):
        obj = getattr(obj, part)
    entry = {"name": path, "id": path.lower().replace(".", "-"), **_doc(obj)}
    if not inspect.isclass(obj):
        return {**entry, "signature": _signature(f"keel.{path}", obj)}
    if issubclass(obj, Exception):
        return {**entry, "signature": f"class keel.{path}"}
    entry["signature"] = _signature(f"keel.{path}", obj)
    members = []
    for name, member in vars(obj).items():
        if name.startswith("_"):
            continue
        if isinstance(member, property):
            kind = member.fget.__annotations__["return"]
            members.append({"name": name, "signature": f"{name}: {kind}", **_doc(member)})
        elif inspect.isfunction(member):
            sig = _signature(name, member)
            sig = "await " + sig if inspect.iscoroutinefunction(member) else sig
            members.append({"name": name, "signature": sig, **_doc(member)})
    return {**entry, "members": members}


def python() -> list[dict]:
    listed = {name.split(".")[0] for _, _, names in SECTIONS for name in names}
    missing = set(keel.__all__) - listed - {"__version__"}
    if missing:
        raise SystemExit(f"add {sorted(missing)} to SECTIONS")
    return [
        {
            "title": title,
            "id": title.lower().replace(" ", "-"),
            "about": about,
            "entries": [_entry(n) for n in names],
        }
        for title, about, names in SECTIONS
    ]


# ---- command line ---------------------------------------------------------
def command_line() -> dict:
    subparsers = next(a for a in build_parser()._actions if isinstance(a, argparse._SubParsersAction))
    commands = []
    for name, parser in subparsers.choices.items():
        options, words = [], [f"keel {name}"]
        for action in parser._actions:
            if isinstance(action, argparse._HelpAction):
                continue
            value = action.metavar if action.option_strings else action.dest
            if not action.option_strings:
                words.append(f"[{value}]" if action.nargs == "?" else f"<{value}>")
            flag = " ".join(filter(None, [*action.option_strings, value if action.nargs != 0 else None]))
            options.append({"flag": flag, "help": action.help})
        if any(o["flag"].startswith("--") for o in options):
            words.append("[options]")
        commands.append(
            {
                "name": name,
                "usage": " ".join(words),
                "about": parser.description,
                "examples": parser.examples,
                "options": options,
            }
        )
    codes = [line.split(None, 1) for line in EXIT_CODES.splitlines()[1:]]
    return {"commands": commands, "exit_codes": codes}


def action() -> list[dict]:
    """The GitHub Action's inputs, from action.yml."""
    text = (Path(__file__).parent.parent / "action.yml").read_text(encoding="utf-8")
    block = text.split("\ninputs:\n")[1].split("\noutputs:\n")[0]
    inputs = []
    for name, body in re.findall(r"^  ([\w-]+):\n((?:    .+\n?)+)", block, flags=re.M):
        fields = dict(re.findall(r"^    (\w+): (.+)$", body, flags=re.M))
        default = "required" if fields.get("required") == "true" else fields["default"].strip('"')
        inputs.append({"name": name, "about": fields["description"], "default": default})
    return inputs


# ---- verdicts -------------------------------------------------------------
def saved(cases: dict[str, float | None], trials: int = 1) -> dict:
    """A real run in which each named case gets the given score, or crashes on None."""
    suite = keel.Suite("s")

    @suite.check
    def on_topic(case, result):
        return keel.CheckOutcome("on_topic", result.output >= 0.7, result.output)

    def agent(name):
        if cases[name] is None:
            raise TimeoutError("no answer")
        return cases[name]

    return suite.evaluate([keel.Case(name, name=name) for name in cases], agent, trials=trials).to_dict()


def halves() -> list[dict]:
    """The home page: one baseline, and every way the next run can go."""
    before = {"password-reset": 1.0, "cancel-plan": 0.0}
    states = []
    for reset in (0.0, 1.0):
        for cancel in (0.0, 1.0):
            now = {"password-reset": reset, "cancel-plan": cancel}
            diff = keel.compare(saved(before), saved(now))
            rate = saved(now)["pass_rate"]
            states.append({"now": now, "rate": rate, "ok": diff.ok, "says": diff.summary()})
    return states


def rules() -> list[dict]:
    """The baselines page: what fails the build and what does not."""
    # Nine steady cases, so one case's change does not also move the overall score far.
    steady = {f"steady-{i}": 1.0 for i in range(9)}
    changes = [
        ("A check that passed now fails", {"reset": 0.9}, {"reset": 0.6}),
        ("A score drops by more than 0.05", {"reset": 1.0}, {"reset": 0.9}),
        ("A score drops by 0.05 or less", {"reset": 1.0}, {"reset": 0.96}),
        ("The agent crashes", {"reset": 1.0}, {"reset": None}),
        ("A case is removed", {"reset": 1.0}, {}),
        ("A case that failed still fails", {"reset": 0.0}, {"reset": 0.0}),
        ("A case is added and fails", {}, {"reset": 0.6}),
    ]
    rows = []
    for what, before, now in changes:
        diff = keel.compare(saved({**before, **steady}), saved({**now, **steady}))
        rows.append(
            {
                "what": what,
                "before": before.get("reset", "absent"),
                "now": now.get("reset", "absent"),
                "ok": diff.ok,
                "says": diff.regressions,
            }
        )
    return rows


def _counts(passes: list[int], n: int) -> dict:
    """A saved run whose cases passed the given number of `n` trials."""
    rows = [
        {
            "label": f"c{i}",
            "passed": k == n,
            "score": k / n,
            "trials": n,
            "passes": k,
            "outcomes": [],
        }
        for i, k in enumerate(passes)
    ]
    return {"score": sum(passes) / n / len(passes), "by_check": {}, "cases": rows}


def falls(trials: tuple[int, ...] = (3, 5, 10, 20)) -> list[dict]:
    """The trials page: for each baseline count, the most passes that still fail the build.

    The case sits in a suite with nine others that always pass. None means no fall is enough.
    """
    squares = []
    for n in trials:
        rest = [n] * 9
        fails = [
            [a for a in range(n + 1) if not keel.compare(_counts([b, *rest], n), _counts([a, *rest], n)).ok]
            for b in range(n + 1)
        ]
        # Every smaller count fails too, so the largest one says it all.
        assert all(row == list(range(len(row))) for row in fails)  # noqa: S101
        squares.append({"trials": n, "most": [max(row, default=None) for row in fails]})
    return squares


def build() -> str:
    facts = {
        "version": keel.__version__,
        "starter": STARTER,
        "halves": halves(),
        "rules": rules(),
        "falls": falls(),
        "cli": command_line(),
        "action": action(),
        "python": python(),
    }
    return json.dumps(facts, indent=1) + "\n"


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUT}")
