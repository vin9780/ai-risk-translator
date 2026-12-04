"""Kafka client settings: plain locally, IAM sign-in on Amazon MSK. No Kafka or AWS needed."""
import sys
import types

import pytest

from app.stream import config


def test_default_is_plain_connection(monkeypatch):
    monkeypatch.setattr(config, "AUTH", "none")
    c = config.client_config(**{"group.id": "g"})
    assert c["bootstrap.servers"] == config.BOOTSTRAP
    assert c["group.id"] == "g"
    assert "security.protocol" not in c and "oauth_cb" not in c


def test_iam_uses_tls_and_oauth_callback(monkeypatch):
    monkeypatch.setattr(config, "AUTH", "iam")
    c = config.client_config(acks="all")
    assert c["security.protocol"] == "SASL_SSL"
    assert c["sasl.mechanism"] == "OAUTHBEARER"
    assert c["oauth_cb"] is config._msk_token
    assert c["acks"] == "all"


def test_unknown_auth_is_rejected(monkeypatch):
    monkeypatch.setattr(config, "AUTH", "scram")
    with pytest.raises(ValueError, match="KAFKA_AUTH"):
        config.client_config()


def test_token_comes_from_the_msk_signer_in_seconds(monkeypatch):
    calls = []

    class FakeProvider:
        @staticmethod
        def generate_auth_token(region):
            calls.append(region)
            return "signed-token", 1_700_000_000_000          # librdkafka wants seconds, the signer gives ms

    monkeypatch.setitem(sys.modules, "aws_msk_iam_sasl_signer",
                        types.SimpleNamespace(MSKAuthTokenProvider=FakeProvider))
    monkeypatch.setattr(config, "REGION", "us-east-1")
    assert config._msk_token("") == ("signed-token", 1_700_000_000.0)
    assert calls == ["us-east-1"]
