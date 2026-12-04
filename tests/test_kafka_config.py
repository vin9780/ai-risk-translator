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


class FakeKafka:
    """Stands in for boto3's MSK client: the cluster becomes ACTIVE after `ready_after` lookups."""

    def __init__(self, ready_after=0, name="risk-msk"):
        self.calls, self.ready_after, self.name = 0, ready_after, name

    def list_clusters_v2(self, ClusterNameFilter):
        self.calls += 1
        state = "ACTIVE" if self.calls > self.ready_after else "CREATING"
        return {"ClusterInfoList": [{"ClusterName": self.name, "State": state, "ClusterArn": "arn:msk/1"},
                                    {"ClusterName": self.name + "-old", "State": "ACTIVE", "ClusterArn": "arn:x"}]}

    def get_bootstrap_brokers(self, ClusterArn):
        assert ClusterArn == "arn:msk/1"
        return {"BootstrapBrokerStringSaslIam": "b-1.risk-msk:9098,b-2.risk-msk:9098"}


def test_find_msk_only_returns_an_active_cluster_with_the_exact_name():
    assert config._find_msk(FakeKafka(), "risk-msk") == "b-1.risk-msk:9098,b-2.risk-msk:9098"
    assert config._find_msk(FakeKafka(ready_after=1), "risk-msk") is None
    assert config._find_msk(FakeKafka(name="other"), "risk-msk") is None


@pytest.fixture
def msk(monkeypatch):
    """bootstrap_servers() with MSK lookup on, a fake boto3 and no real sleeping."""
    fake = FakeKafka(ready_after=2)
    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda *a, **k: fake))
    monkeypatch.setattr(config, "MSK_CLUSTER", "risk-msk")
    monkeypatch.setattr(config.time, "sleep", lambda s: None)
    config.bootstrap_servers.cache_clear()
    yield fake
    config.bootstrap_servers.cache_clear()


def test_waits_for_the_morning_cluster_then_remembers_it(msk):
    assert config.bootstrap_servers() == "b-1.risk-msk:9098,b-2.risk-msk:9098"
    assert msk.calls == 3                      # CREATING, CREATING, ACTIVE
    config.bootstrap_servers()
    assert msk.calls == 3                      # cached: looked up once per process


def test_gives_up_with_a_clear_message_when_there_is_no_cluster(msk, monkeypatch):
    msk.ready_after = 10**9
    monkeypatch.setattr(config, "MSK_WAIT_SECONDS", -1)
    with pytest.raises(RuntimeError, match="msk.sh status"):
        config.bootstrap_servers()


def test_without_msk_uses_the_configured_address(monkeypatch):
    monkeypatch.setattr(config, "MSK_CLUSTER", "")
    config.bootstrap_servers.cache_clear()
    assert config.bootstrap_servers() == config.BOOTSTRAP
    config.bootstrap_servers.cache_clear()
