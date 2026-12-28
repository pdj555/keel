"""Every example in the docs runs, and everything built from the code is current.

Each page runs in its own empty folder. A code block with a title is written to
that file. A console block runs its commands and must print exactly what the page
shows. Other Python blocks run in order. `{/* run: ... */}` is a step the page
describes in words.
"""

import ast
import asyncio
import functools
import importlib.util
import inspect
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import keel
from keel.cli import STARTER

ROOT = Path(__file__).parent.parent
PAGES = sorted((ROOT / "docs" / "src" / "content").glob("*.mdx"))
BLOCK = re.compile(r"^```(\w+)(.*)\n([\s\S]*?)^```$|^\{/\* run: (.+) \*/\}$", re.M)


def shell(script, folder):
    # Put this Python's keel and pytest first, and nothing from the repository's own checkout.
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "KEEL_UPDATE_BASELINE", "CI")}
    env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env["PATH"]
    done = subprocess.run(
        ["bash", "-c", script],  # noqa: S607
        cwd=folder,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return done.returncode, done.stdout


def console(body, folder):
    """Run a block's commands in one shell, so `echo $?` sees the command before it."""
    commands = [line[2:] for line in body.splitlines() if line.startswith("$ ")]
    script = ""
    for c in commands:
        quoted = "'" + c.replace("'", "'\\''") + "'"
        script += f"printf '$ %s\\n' {quoted}; (exit ${{s:-0}})\n{c}\ns=$?\n"
    return shell(script, folder)[1]


def names():
    """What a page's Python blocks may use without defining: a suite, and stand-ins for your code."""
    scope = {}
    exec(STARTER, scope)  # noqa: S102

    def grade(prompt):
        return "<score>0.9</score>"

    message = SimpleNamespace(text="Open Settings and choose Reset password.")
    return {
        **scope,
        "graph": SimpleNamespace(invoke=lambda state: {"messages": [*state["messages"], message]}),
        "MODEL": "any",
        "PROMPT": "Be brief.",
        "my_client": SimpleNamespace(complete=grade),
        "search": lambda query: "Open Settings and choose Reset password.",
    }


@pytest.fixture
def no_network(monkeypatch):
    """Providers build without a key or an SDK, and answer without a network."""
    for name in ("anthropic", "openai", "xai", "openrouter"):
        real = getattr(keel.providers, name)
        fake = functools.wraps(real)(lambda *a, **k: lambda prompt: "<score>0.9</score>")
        monkeypatch.setattr(keel.providers, name, fake)
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=lambda: SimpleNamespace()))


def run_example(example, scope):
    """Run a docstring's example. An expression with a comment beside it must have that value."""
    checked = 0
    for node in ast.parse(example).body:
        source = ast.get_source_segment(example, node)
        _, _, shown = example.splitlines()[node.end_lineno - 1].partition(source.splitlines()[-1] + "  # ")
        if isinstance(node, ast.Expr) and shown:
            assert repr(eval(source, scope)) == shown, source  # noqa: S307
            checked += 1
        else:
            exec(compile(ast.Module([node], []), "example", "exec"), scope)  # noqa: S102
    return checked


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.stem)
def test_examples_run_as_shown(page, tmp_path, no_network):
    scope = names()
    for language, meta, body, step in BLOCK.findall(page.read_text(encoding="utf-8")):
        title = re.search(r'title="([^"]+)"', meta)
        if step:
            code, out = shell(step, tmp_path)
            assert code in (0, 1), f"{step}\n{out}"
        elif title:
            target = tmp_path / title[1]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body)
        elif language == "console":
            assert console(body, tmp_path).rstrip() == body.rstrip()
        elif language == "python":
            exec(compile(body, page.name, "exec"), scope)  # noqa: S102
    # Whatever the page built last must still be a working suite.
    evaluate = scope["suite"].aevaluate(scope["cases"][:1], scope["agent"])
    report = asyncio.run(evaluate)
    assert not report.crashes, report.failures()


def test_starter_on_the_page_is_the_one_init_writes():
    assert STARTER in (ROOT / "docs/src/content/start.mdx").read_text(encoding="utf-8")


def test_keel_commands_in_shell_blocks_parse():
    for page in PAGES:
        for language, _, body, _ in BLOCK.findall(page.read_text(encoding="utf-8")):
            if language == "bash":
                for line in body.splitlines():
                    if line.startswith("keel "):
                        keel.cli.build_parser().parse_args(line.split()[1:])


def test_reference_matches_the_code():
    spec = importlib.util.spec_from_file_location("reference", ROOT / "docs" / "reference.py")
    reference = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reference)
    assert reference.OUT.read_text(encoding="utf-8") == reference.build(), "run: python docs/reference.py"


def test_every_public_name_and_argument_is_documented(tmp_path, monkeypatch, no_network):
    monkeypatch.chdir(tmp_path)  # an example saves a file
    spec = importlib.util.spec_from_file_location("reference", ROOT / "docs" / "reference.py")
    reference = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reference)
    checked = 0
    for section in reference.python():
        for entry in section["entries"]:
            assert entry["text"], entry["name"]
            for member in entry.get("members", []):
                assert member["text"], f"{entry['name']}.{member['name']}"
                checked += run_example(member.get("example", ""), {**names(), "json": json})
            obj = keel
            for part in entry["name"].split("."):
                obj = getattr(obj, part)
            checked += run_example(entry.get("example", ""), {**names(), "json": json})
            documented = set(entry.get("about", {}))
            if documented:
                assert documented == set(inspect.signature(obj).parameters), entry["name"]
    assert checked >= 15  # the results beside the examples were compared, not skipped


def test_rates_run_from_the_one_file_the_docs_link_to(tmp_path):
    # Readers open rates.py on GitHub and run it with only keel installed.
    (tmp_path / "rates.py").write_bytes((ROOT / "docs" / "rates.py").read_bytes())
    script = "import sys, rates; assert 'pytest' not in sys.modules"
    script += "; print([rates.failures('nothing changed', *size, range(100)) for size in rates.SIZES])"
    code, out = shell(f'python -c "{script}"', tmp_path)
    assert code == 0, out
    one, *several = json.loads(out)
    assert one > 70 and max(several) <= 5


def test_the_action_is_shown_at_this_version():
    found = []
    for file in [ROOT / "README.md", *PAGES]:
        found += re.findall(r"keel@v([\d.]+\d)", file.read_text(encoding="utf-8"))
    assert found and set(found) == {keel.__version__}
