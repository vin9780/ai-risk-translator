"""Switching between the Anthropic API and Amazon Bedrock with one setting."""
from app import llm


def test_short_model_names_map_to_bedrock_profiles(monkeypatch):
    monkeypatch.delenv("BEDROCK_MODEL_PREFIX", raising=False)
    assert llm.bedrock_model_id("claude-haiku-5-5") == "us.anthropic.claude-haiku-5-5"
    assert llm.bedrock_model_id("global.anthropic.claude-haiku-5-5") == "global.anthropic.claude-haiku-5-5"
    monkeypatch.setenv("BEDROCK_MODEL_PREFIX", "global.anthropic.")
    assert llm.bedrock_model_id("claude-haiku-5-5") == "global.anthropic.claude-haiku-5-5"


def test_provider_setting_picks_the_client(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "bedrock")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    assert isinstance(llm.make_client(), llm._BedrockClient)
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    assert not isinstance(llm.make_client(), llm._BedrockClient)


def test_bedrock_client_rewrites_only_the_model(monkeypatch):
    seen = {}

    class Inner:
        def create(self, **kw):
            seen.update(kw)
            return "ok"

    msgs = llm._BedrockMessages(Inner())
    assert msgs.create(model="claude-haiku-5-5", max_tokens=10, system="s") == "ok"
    assert seen == {"model": "us.anthropic.claude-haiku-5-5", "max_tokens": 10, "system": "s"}
