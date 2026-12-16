import os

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
