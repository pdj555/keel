import types

import pytest

import keel
from keel import providers


def _block(text):
    return types.SimpleNamespace(type="text", text=text)


class FakeAnthropic:
    def __init__(self, response):
        self.calls = []
        self.response = response
        outer = self

        class _M:
            def create(self, **kw):
                outer.calls.append(("stable", kw))
                return outer.response

        class _BM:
            def create(self, **kw):
                outer.calls.append(("beta", kw))
                return outer.response

        self.messages = _M()
        self.beta = types.SimpleNamespace(messages=_BM())


def _anthropic_response(text="0.9", stop="end_turn", details=None):
    return types.SimpleNamespace(
        content=[types.SimpleNamespace(type="thinking", thinking=""), _block(text)],
        stop_reason=stop,
        stop_details=details,
    )


def test_anthropic_defaults_use_fallbacks_and_low_effort():
    fake = FakeAnthropic(_anthropic_response("0.8"))
    model = providers.anthropic(client=fake)
    assert model("grade this") == "0.8"
    endpoint, kw = fake.calls[0]
    assert endpoint == "beta"
    assert kw["model"] == "claude-opus-5-5"
    assert kw["fallbacks"] == "default"
    assert kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["output_config"] == {"effort": "low"}
    assert "temperature" not in kw and "thinking" not in kw


def test_anthropic_without_fallbacks_uses_stable_endpoint():
    fake = FakeAnthropic(_anthropic_response())
    providers.anthropic(client=fake, fallbacks=False, effort=None)("p")
    endpoint, kw = fake.calls[0]
    assert endpoint == "stable" and "output_config" not in kw and "fallbacks" not in kw


def test_anthropic_refusal_fails_the_judge_check():
    details = types.SimpleNamespace(category="cyber")
    fake = FakeAnthropic(_anthropic_response("", stop="refusal", details=details))
    judge = keel.llm_judge(providers.anthropic(client=fake), rubric="r")
    outcome = judge(keel.Case("q"), keel.Result(output="a"))
    assert not outcome.passed and "refused" in outcome.detail and "cyber" in outcome.detail


class FakeResponses:
    def __init__(self, text="7/10", status="completed"):
        self.calls = []
        self.text, self.status = text, status

    def create(self, **kw):
        self.calls.append(kw)
        return types.SimpleNamespace(
            output_text=self.text,
            status=self.status,
            incomplete_details=types.SimpleNamespace(reason="max_output_tokens"),
        )


@pytest.mark.parametrize(
    "factory, default_model",
    [
        (providers.openai, "gpt-6-luna"),
        (providers.xai, "grok-4.7"),
        (providers.openrouter, "~x-ai/grok-latest"),
    ],
)
def test_responses_providers(factory, default_model):
    fake = FakeResponses()
    model = factory(client=types.SimpleNamespace(responses=fake))
    assert model("p") == "7/10"
    assert fake.calls[0]["model"] == default_model and fake.calls[0]["input"] == "p"


def test_incomplete_response_raises():
    fake = FakeResponses(status="incomplete")
    model = providers.openai(client=types.SimpleNamespace(responses=fake))
    with pytest.raises(providers.ProviderError, match="max_output_tokens"):
        model("p")


def test_real_sdk_clients_bind_base_urls(monkeypatch):
    pytest.importorskip("openai")
    monkeypatch.setenv("XAI_API_KEY", "x")
    monkeypatch.setenv("OPENROUTER_API_KEY", "o")
    assert str(providers._openai_client("x", providers.XAI_BASE_URL).base_url).startswith(
        "https://api.x.ai/v1"
    )
    assert str(providers._openai_client("o", providers.OPENROUTER_BASE_URL).base_url).startswith(
        "https://openrouter.ai/api/v1"
    )


def test_panel_takes_median_and_survives_one_failure():
    def boom(_):
        raise RuntimeError("down")

    judge = providers.panel(lambda p: "0.2", lambda p: "<score>0.9</score>", lambda p: "0.8", boom)
    assert judge("p") == "0.8000"


def test_panel_raises_when_all_members_fail():
    def boom(_):
        raise RuntimeError("down")

    with pytest.raises(providers.ProviderError, match="every panel member failed"):
        providers.panel(boom)("p")
    with pytest.raises(ValueError):
        providers.panel()


def test_import_keel_needs_no_sdk():
    import subprocess
    import sys

    code = (
        "import sys; sys.modules['anthropic']=None; sys.modules['openai']=None; "
        "import keel; print(keel.providers.__name__)"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env={"PYTHONPATH": "src"},
        cwd=".",
    )
    assert out.returncode == 0, out.stderr
