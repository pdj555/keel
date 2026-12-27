import json

import keel
from keel.cli import main
from keel.demo import evidence


def test_demo_hides_regression_behind_unchanged_average():
    facts = evidence()
    assert facts["baseline"]["pass_rate"] == facts["current"]["pass_rate"] == 0.5
    assert facts["gate_ok"] is False
    assert any("password-reset" in r for r in facts["regressions"])
    assert any("cancel-plan" in i for i in facts["improvements"])


def test_keel_demo_exits_1_and_names_the_broken_case(capsys):
    assert main(["demo"]) == 1
    out = capsys.readouterr().out
    assert "FAIL: 1 regression" in out
    assert "password-reset  passes  fails" in out
    assert "pass rate       50%     50%" in out


def test_keel_demo_json_is_parseable_evidence(capsys):
    assert main(["demo", "--json"]) == 1
    facts = json.loads(capsys.readouterr().out)
    assert facts["gate_ok"] is False


def test_keel_version_flag(capsys):
    try:
        main(["--version"])
    except SystemExit as exc:
        assert exc.code == 0
    assert capsys.readouterr().out.strip() == f"keel {keel.__version__}"
