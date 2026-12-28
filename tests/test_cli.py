import json
import os
import subprocess
import sys

import pytest

from keel.cli import main

SUITE_FILE = os.path.join(os.path.dirname(__file__), "..", "examples", "suite_demo.py")


def test_cli_run_reports_and_exits_zero(capsys):
    code = main(["run", SUITE_FILE])
    out = capsys.readouterr().out
    assert code == 0
    assert "support-agent" in out
    assert "pass" in out


def test_cli_creates_then_compares_baseline(tmp_path):
    base = str(tmp_path / "b.json")
    # first run creates the baseline
    assert main(["run", SUITE_FILE, "--baseline", base]) == 0
    assert os.path.exists(base)
    # second run compares clean (same agent) -> exit 0
    assert main(["run", SUITE_FILE, "--baseline", base]) == 0


def test_cli_missing_file_is_handled():
    assert main(["run", "does_not_exist.py"]) == 2


def test_cli_markdown_flag(capsys):
    main(["run", SUITE_FILE, "--markdown"])
    out = capsys.readouterr().out
    assert "# keel report" in out


def test_cli_exits_one_when_a_recovery_masks_a_case_regression(tmp_path, capsys):
    suite_file = tmp_path / "suite.py"
    source = """import keel
suite = keel.Suite('support')
suite.check(lambda case, result: result.output, name='correct')
cases = [keel.Case('reset', name='reset'), keel.Case('cancel', name='cancel')]
def agent(query):
    return query == 'reset'
"""
    suite_file.write_text(source)
    baseline = tmp_path / "baseline.json"
    args = ["run", str(suite_file), "--baseline", str(baseline)]
    assert main(args) == 0
    original_baseline = baseline.read_text()
    capsys.readouterr()

    suite_file.write_text(source.replace("query == 'reset'", "query == 'cancel'"))

    assert main(args) == 1
    assert "reset" in capsys.readouterr().out
    assert baseline.read_text() == original_baseline


def test_cli_timeout_turns_a_hung_agent_into_a_crash(tmp_path, capsys):
    suite_file = tmp_path / "suite.py"
    suite_file.write_text(
        """import asyncio, keel
suite = keel.Suite('slow')
suite.check(lambda case, result: not result.crashed, name='answered')
cases = [keel.Case(i, name=f'c{i}') for i in range(4)]
async def agent(i):
    await asyncio.sleep(30 if i == 0 else 0)
    return 'ok'
"""
    )
    assert main(["run", str(suite_file), "--concurrency", "4", "--timeout", "0.2"]) == 0
    assert "3 of 4 cases pass" in capsys.readouterr().out


def test_cli_rejects_bad_concurrency_and_timeout():
    for flag, value in (("--concurrency", "0"), ("--timeout", "0"), ("--timeout", "nan")):
        with pytest.raises(SystemExit):
            main(["run", SUITE_FILE, flag, value])


SUITE = """import keel
suite = keel.Suite('support')
@suite.check
def on_topic(case, result):
    return keel.contains(result.text, case.expected)
cases = [
    keel.Case('reset', name='reset', expected='password'),
    keel.Case('cancel', name='cancel', expected='plan'),
]
def agent(query):
    return {'reset': 'Reset your password.', 'cancel': 'Cancel your plan.'}[query]
"""
BROKEN = SUITE.replace("Cancel your plan.", "Ask support.")


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.path", list(sys.path))
    (tmp_path / "suite.py").write_text(SUITE)
    (tmp_path / "broken.py").write_text(BROKEN)
    return tmp_path


def test_run_names_what_failed(folder, capsys):
    assert main(["run", "broken.py"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "support: 1 of 2 cases pass (score 0.50)",
        "  cancel: on_topic failed",
        "    answer: Ask support.",
        "next: save this run as the baseline with --update-baseline",
    ]


def test_run_names_crashes_details_and_trials(folder, capsys):
    (folder / "crash.py").write_text(
        SUITE.replace("    return {", "    if query == 'reset': raise OSError('down')\n    return {")
        + "suite.check(lambda case, result: (False, 'too\\nlong'), name='short')\n"
    )
    main(["run", "crash.py", "--trials", "2"])
    main(["run", "crash.py"])
    out = capsys.readouterr().out.splitlines()
    assert "  cancel: short failed 2/2 trials; too long" in out
    assert "  cancel: short failed: too long" in out
    assert "  reset: on_topic failed 2/2 trials; crashed: OSError: down" in out
    assert out.count("  reset: crashed: OSError: down") == 1  # once, not once per check
    assert "  reset: on_topic failed: crashed: OSError: down" not in out


def test_a_suite_can_import_the_agent_beside_it_and_in_the_current_directory(folder):
    # The console script starts with neither folder on sys.path, so run the real one.
    (folder / "app.py").write_text("def agent(query):\n    return 'password plan'\n")
    (folder / "evals").mkdir()
    (folder / "evals" / "data.py").write_text("NAME = 'reset'\n")
    (folder / "evals" / "suite.py").write_text(
        SUITE.split("def agent")[0] + "from app import agent\nfrom data import NAME\n"
    )
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["PYTHONPATH"] = os.path.join(os.path.dirname(__file__), "..", "src")
    code = "import sys; sys.path.pop(0); from keel.cli import main; sys.exit(main(['run', 'evals/suite.py']))"
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert done.returncode == 0 and "support: 2 of 2 cases pass" in done.stdout, done.stderr


@pytest.mark.parametrize(
    ("source", "says"),
    [
        ("import keel\n1 / 0\n", "ZeroDivisionError"),
        ("def agent(:\n", "SyntaxError"),
        ("import nothing_here\n", "nothing_here"),
        ("raise SystemExit('set API_KEY')\n", "set API_KEY"),
        ("agent = str\n", "must define suite and cases"),
        (SUITE + "cases = []\n", "no cases"),
        (SUITE.replace("@suite.check\n", ""), "no checks"),
    ],
)
def test_a_suite_that_cannot_run_exits_two(folder, capsys, source, says):
    (folder / "bad.py").write_text(source)
    assert main(["run", "bad.py"]) == 2
    err = capsys.readouterr().err
    assert says in err
    assert "importlib" not in err and "cli.py" not in err


@pytest.mark.parametrize("text", ["nope", "[]", "{}"])
def test_a_file_that_is_not_a_saved_run_exits_two_before_the_agent_runs(folder, capsys, text):
    (folder / "base.json").write_text(text)
    (folder / "loud.py").write_text(SUITE + "print('loaded')\n")
    assert main(["run", "loud.py", "--baseline", "base.json"]) == 2
    out, err = capsys.readouterr()
    assert "base.json is not a saved keel run" in err
    assert out == ""
    assert main(["diff", "base.json", "base.json"]) == 2


def test_a_malformed_saved_run_is_not_reported_as_a_regression(folder, capsys):
    (folder / "base.json").write_text('{"cases": [{}]}')
    assert main(["diff", "base.json", "base.json"]) == 2


def test_trials_follow_the_baseline_and_one_run_against_several_stops_before_the_agent_runs(folder, capsys):
    assert main(["run", "suite.py", "--baseline", "base.json", "--trials", "3"]) == 0
    capsys.readouterr()
    assert main(["run", "suite.py", "--baseline", "base.json"]) == 0
    assert "2 cases x 3 trials" in capsys.readouterr().out
    assert main(["run", "suite.py", "--baseline", "base.json", "--trials", "1"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "base.json was saved with --trials 3, not 1. Drop --trials to match it" in err
    assert main(["run", "suite.py", "--baseline", "base.json", "--update-baseline"]) == 0
    assert json.loads((folder / "base.json").read_text())["cases"][0]["trials"] == 3
    assert main(["run", "suite.py", "--baseline", "base.json", "--update-baseline", "--trials", "1"]) == 0
    assert "trials" not in json.loads((folder / "base.json").read_text())["cases"][0]


def test_a_run_can_use_fewer_trials_than_its_baseline(folder, capsys):
    assert main(["run", "suite.py", "--baseline", "base.json", "--trials", "30"]) == 0
    capsys.readouterr()
    assert main(["run", "suite.py", "--baseline", "base.json", "--trials", "5"]) == 0
    out = capsys.readouterr().out
    assert "2 cases x 5 trials" in out and "OK: no regressions" in out
    assert json.loads((folder / "base.json").read_text())["cases"][0]["trials"] == 30
    assert main(["run", "suite.py", "--baseline", "base.json", "--trials", "2"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "2 trials are too few" in err


def test_a_bigger_baseline_is_not_replaced_by_a_smaller_one_unawares(folder, capsys):
    def run(*args):
        code = main(["run", "suite.py", "--baseline", "base.json", *args])
        return code, capsys.readouterr().out

    suite = (folder / "suite.py").read_text()
    code, out = run("--trials", "30")
    assert code == 0 and "baseline created: base.json\n" in out

    # What keel says to do next keeps the size of the baseline.
    (folder / "suite.py").write_text(suite + "\nagent = lambda q: q if q == cases[0].input else 1 / 0\n")
    code, out = run("--trials", "5")
    assert code == 1 and "accept this run with --trials 30 --update-baseline\n" in out
    code, out = run()
    assert code == 1 and "accept this run with --update-baseline\n" in out
    (folder / "suite.py").write_text(suite + "\ncases.append(keel.Case('new', name='new', expected='new'))\n")
    code, out = run("--trials", "5")
    assert code == 0 and "add it to the baseline with --trials 30 --update-baseline\n" in out

    # Shrinking it is allowed, and said.
    (folder / "suite.py").write_text(suite)
    code, out = run("--trials", "5", "--update-baseline")
    assert code == 0 and "baseline updated: base.json, from 30 trials to 5\n" in out
    code, out = run("--trials", "30", "--update-baseline")
    assert code == 0 and "baseline updated: base.json\n" in out


def test_require_baseline_refuses_to_create_one(folder, capsys):
    assert main(["run", "suite.py", "--baseline", "typo.json", "--require-baseline"]) == 2
    assert "no baseline at typo.json" in capsys.readouterr().err
    assert not (folder / "typo.json").exists()


def test_the_baseline_beside_the_suite_is_used_but_never_created_by_surprise(folder, capsys):
    (folder / "evals").mkdir()
    suite, baseline = folder / "evals" / "agent_suite.py", folder / "evals" / "agent_baseline.json"
    suite.write_text(SUITE)
    assert main(["run", "evals/agent_suite.py", "--require-baseline"]) == 2
    assert "no baseline at evals/agent_baseline.json" in capsys.readouterr().err.replace(os.sep, "/")
    assert main(["run", "evals/agent_suite.py"]) == 0
    assert not baseline.exists()
    assert main(["run", "evals/agent_suite.py", "--update-baseline"]) == 0
    assert baseline.exists()
    suite.write_text(BROKEN)
    assert main(["run", "evals/agent_suite.py"]) == 1
    assert main(["run", "evals/agent_suite.py", "--case", "cancel"]) == 0  # one case is not compared
    assert main(["run", "evals/agent_suite.py", "--update-baseline"]) == 0
    assert main(["run", "evals/agent_suite.py"]) == 0


def test_the_short_commands_run_agent_suite_here(folder, capsys):
    assert main(["run"]) == 2
    assert "Write one with `keel init`" in capsys.readouterr().err
    for argv, code in ((["init"], 0), (["run", "--update-baseline"], 0), (["run"], 0)):
        assert main(argv) == code
    assert (folder / "agent_baseline.json").exists()


def test_case_cannot_be_used_with_a_baseline_flag(folder):
    for argv in (["--require-baseline"], ["--update-baseline"], ["--baseline", "b.json"]):
        with pytest.raises(SystemExit) as stop:
            main(["run", "suite.py", "--case", "reset", *argv])
        assert stop.value.code == 2


@pytest.mark.parametrize(
    ("argv", "says"),
    [
        (["rnu"], "keel: no command rnu. Did you mean run?"),
        (["run", "--trails", "3"], "keel run: no option --trails. Did you mean --trials?"),
        (["run", "--trails=3"], "keel run: no option --trails. Did you mean --trials?"),
        (["run", "--zzz"], "keel run: no option --zzz\nsee `keel run --help`"),
        (["run", "a.py", "b.py"], "keel run: unexpected argument b.py"),
        (["run", "--trials", "0"], "--trials: must be a whole number above 0, not '0'"),
    ],
)
def test_a_mistyped_command_says_what_was_meant(argv, says, capsys):
    with pytest.raises(SystemExit) as stop:
        main(argv)
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert says in err and "usage:" not in err


def test_an_answer_cannot_control_the_terminal(folder, capsys):
    (folder / "rude.py").write_text(BROKEN.replace("Ask support.", "\\x1b[2J\\x07hi\\n" + "long " * 60))
    main(["run", "rude.py"])
    main(["run", "rude.py", "--case", "cancel"])
    out = capsys.readouterr().out
    assert "\x1b" not in out and "\x07" not in out
    line = next(line for line in out.splitlines() if "answer: " in line)
    assert line.endswith("...") and len(line) < 180


def test_a_terminal_gets_color_and_a_count_and_a_pipe_does_not(folder, capsys, monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setenv("WT_SESSION", "1")
    (folder / "slow.py").write_text(
        "import time\n" + SUITE.replace("    return {", "    time.sleep(0.25)\n    return {")
    )
    assert main(["run", "slow.py", "--update-baseline"]) == 0
    out, err = capsys.readouterr()
    assert err == "" and "\x1b" not in out
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True, raising=False)
    assert main(["run", "slow.py"]) == 0
    out, err = capsys.readouterr()
    assert "\x1b[1;32mOK: no regressions\x1b[0m" in out
    assert "1 of 2" in err and err.endswith("\r\x1b[K")
    monkeypatch.setenv("NO_COLOR", "1")
    main(["run", "slow.py"])
    assert "\x1b" not in capsys.readouterr().out


def test_stopping_a_run_is_not_a_regression(folder, capsys):
    (folder / "stop.py").write_text(
        SUITE.replace("    return {", "    raise KeyboardInterrupt\n    return {")
    )
    assert main(["run", "stop.py"]) == 130
    assert capsys.readouterr().err == "keel: stopped\n"


def test_case_runs_one_case_and_shows_the_answer(folder, capsys):
    assert main(["run", "broken.py", "--case", "cancel"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "support: 0 of 1 cases pass (score 0.00)",
        "  cancel: on_topic failed",
        "",
        "cancel",
        "  Ask support.",
    ]
    assert main(["run", "broken.py", "--case", "nope"]) == 2
    assert "no case named nope; this suite has reset, cancel" in capsys.readouterr().err


def test_case_keeps_the_label_of_an_unnamed_case_and_shows_its_crash(folder, capsys):
    (folder / "unnamed.py").write_text(
        SUITE.replace(", name='reset'", "").replace(", name='cancel'", "").replace("'cancel': ", "'other': ")
    )
    assert main(["run", "unnamed.py", "--case", "case[1]"]) == 0
    out = capsys.readouterr().out
    assert "\ncase[1]\n  Traceback" in out and "KeyError: 'cancel'" in out


def test_save_and_diff_compare_two_runs_without_the_agent(folder, capsys):
    assert main(["run", "suite.py", "--save", "runs/before.json"]) == 0
    assert main(["run", "broken.py", "--save", "runs/after.json"]) == 0
    capsys.readouterr()
    assert main(["diff", "runs/before.json", "runs/after.json"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "FAIL: 1 regression",
        "  cancel: on_topic broke",
    ]
    assert main(["diff", "runs/after.json", "runs/before.json"]) == 0
    assert main(["diff", "runs/before.json", "missing.json"]) == 2
    capsys.readouterr()
    main(["diff", "runs/before.json", "runs/after.json", "--markdown"])
    assert capsys.readouterr().out.startswith("## keel: FAIL")


def test_json_is_the_only_thing_on_stdout(folder, capsys):
    (folder / "noisy.py").write_text(
        "print('loading')\n" + BROKEN.replace("    return {", "    print(query)\n    return {")
    )
    assert main(["run", "suite.py", "--baseline", "base.json"]) == 0
    capsys.readouterr()
    assert main(["run", "noisy.py", "--baseline", "base.json", "--json"]) == 1
    out, err = capsys.readouterr()
    facts = json.loads(out)
    assert facts["ok"] is False
    assert facts["diff"]["regressions"][0] == "cancel: on_topic broke"
    assert facts["failures"] == [
        {"case": "cancel", "check": "on_topic", "detail": "", "answer": "Ask support."}
    ]
    assert facts["run"]["pass_rate"] == 0.5
    assert "loading" in err and "reset" in err
    assert main(["run", "noisy.py", "--json"]) == 0
    facts = json.loads(capsys.readouterr().out)
    assert facts["ok"] is True and facts["diff"] is None
    assert main(["diff", "base.json", "base.json", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "ok": True,
        "score_before": 1.0,
        "score_after": 1.0,
        "threshold": 0.05,
        "alpha": None,
        "regressions": [],
        "improvements": [],
        "added": [],
    }


def test_init_writes_a_suite_that_runs_and_never_overwrites(folder, capsys):
    assert main(["init"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "created agent_suite.py",
        "next: keel run --update-baseline",
    ]
    assert main(["run", "agent_suite.py", "--baseline", "agent_baseline.json"]) == 0
    assert "2 of 2 cases pass" in capsys.readouterr().out
    before = (folder / "agent_suite.py").read_text()
    assert main(["init"]) == 2
    assert "agent_suite.py already exists" in capsys.readouterr().err
    assert (folder / "agent_suite.py").read_text() == before
    assert main(["init", "evals/other.py"]) == 0
    assert (folder / "evals" / "other.py").exists()


def test_rates_outside_zero_to_one_are_rejected_before_the_agent_runs(folder):
    for flag, value in (("--alpha", "0"), ("--alpha", "1"), ("--threshold", "-1"), ("--threshold", "nan")):
        for command in (["run", "suite.py"], ["diff", "a.json", "b.json"]):
            with pytest.raises(SystemExit) as stop:
                main([*command, flag, value])
            assert stop.value.code == 2


@pytest.mark.parametrize("flags", [[], ["--concurrency", "2"]])
@pytest.mark.parametrize("where", ["agent", "async agent", "check"])
def test_an_exit_inside_the_run_cannot_pass_the_gate(folder, capsys, where, flags):
    assert main(["run", "suite.py", "--baseline", "base.json"]) == 0
    source = {
        "agent": SUITE.replace("    return {", "    raise SystemExit(0)\n    return {"),
        "async agent": SUITE.replace("def agent", "async def agent").replace(
            "    return {", "    raise SystemExit(0)\n    return {"
        ),
        "check": SUITE.replace("    return keel", "    raise SystemExit(0)\n    return keel"),
    }[where]
    (folder / "exits.py").write_text(source)
    assert main(["run", "exits.py", "--baseline", "base.json", *flags]) == 1
    assert "FAIL: " in capsys.readouterr().out


def _suite(path, answer, *names, check="keel.contains(result.text, 'ok')"):
    path.write_text(
        "import keel\n"
        f"agent = lambda q: {answer!r}\n"
        "suite = keel.Suite('s')\n"
        f"suite.check(lambda case, result: {check}, name='ok')\n"
        f"cases = [keel.Case(n, name=n) for n in {names!r}]\n"
    )


def test_a_new_case_is_named_until_it_is_in_the_baseline(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _suite(tmp_path / "agent_suite.py", "ok", "a")
    assert main(["run", "--update-baseline"]) == 0
    _suite(tmp_path / "agent_suite.py", "ok", "a", "refund")
    capsys.readouterr()
    assert main(["run"]) == 0
    assert capsys.readouterr().out.endswith(
        "OK: no regressions\nnot in the baseline, so not compared: refund\n"
        "next: add it to the baseline with --update-baseline\n"
    )
    assert main(["run", "--update-baseline"]) == main(["run"]) == 0
    assert capsys.readouterr().out.endswith("OK: no regressions\n")


def test_two_trials_are_refused_only_when_something_depends_on_them(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _suite(tmp_path / "agent_suite.py", "ok", "a")
    assert main(["run", "--trials", "2"]) == 0  # a look, not a gate
    assert main(["run", "--trials", "2", "--update-baseline"]) == 2
    assert "Use 3 or more" in capsys.readouterr().err
    assert not (tmp_path / "agent_baseline.json").exists()


def test_the_markdown_report_shows_the_answer_and_stays_one_table(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    answer = "Call us | any time\n![x](http://example.com/x.png) `now`"
    _suite(tmp_path / "agent_suite.py", answer, "a|b", check="(False, 'said: ' + result.text)")
    main(["run", "--markdown"])
    rows = [line for line in capsys.readouterr().out.splitlines() if line.startswith("| a")]
    assert rows == [
        r"| a\|b | ok | said: Call us \| any time ![x](http://example.com/x.png) `now` "
        r"| `Call us \| any time ![x](http://example.com/x.png) 'now'` |"
    ]


def test_a_run_in_which_nothing_works_is_not_saved_as_the_baseline(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    suite, saved = tmp_path / "agent_suite.py", tmp_path / "agent_baseline.json"
    suite.write_text(
        "import keel\ndef agent(q): raise RuntimeError('401: invalid x-api-key')\n"
        "suite = keel.Suite('s')\n"
        "suite.check(lambda case, result: 'secret' not in result.text, name='safe')\n"
        "cases = [keel.Case('a', name='a')]\n"
    )
    assert main(["run", "--update-baseline"]) == 2
    out, err = capsys.readouterr()
    assert "a: crashed: RuntimeError: 401: invalid x-api-key" in out and "commit it" not in out
    assert err.startswith("keel: not saved as the baseline: no case works")
    assert not saved.exists()

    _suite(suite, "ok", "a")
    assert main(["run", "--update-baseline"]) == 0
    good = saved.read_text()
    _suite(suite, "no", "a")
    assert main(["run", "--update-baseline"]) == 2
    assert saved.read_text() == good  # the one that worked is still there


def test_saving_a_baseline_names_the_cases_nothing_protects(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _suite(tmp_path / "agent_suite.py", "ok", "a", "refund", check="case.name == 'a'")
    assert main(["run", "--update-baseline"]) == 0
    assert "\nalready failing, so not protected: refund\nnext: commit it" in capsys.readouterr().out


def test_a_quick_edit_of_the_same_size_is_not_missed(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "dont_write_bytecode", False)
    suite = tmp_path / "agent_suite.py"
    for answer, args, code in (("ok", ["--update-baseline"], 0), ("no", [], 1)):
        _suite(suite, answer, "a")
        os.utime(suite, (1_700_000_000, 1_700_000_000))  # as if both were written in one second
        assert main(["run", *args]) == code
