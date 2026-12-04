"""Kafka settings, read from the environment so the same code runs locally and on AWS (MSK)."""
import logging
import os
import time
from functools import cache

from dotenv import load_dotenv

load_dotenv()

BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
# On AWS the MSK cluster is recreated every weekday, so its address changes: look it up by name instead.
MSK_CLUSTER = os.getenv("KAFKA_MSK_CLUSTER", "")
MSK_WAIT_SECONDS = int(os.getenv("KAFKA_MSK_WAIT_SECONDS", "3600"))   # how long to wait for the cluster each morning
# "none": plain connection (docker compose, the Kafka container on Fargate).
# "iam":  Amazon MSK with IAM auth: TLS + SASL/OAUTHBEARER, signed with the task's IAM role (no passwords).
AUTH = os.getenv("KAFKA_AUTH", "none").lower()
REGION = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "us-east-1"
REPLICATION = int(os.getenv("KAFKA_REPLICATION", "1"))   # 1 for a single broker, 2 on MSK (2 brokers)
TRADES_TOPIC = "trades"
DLQ_TOPIC = "trades.dlq"
CONSUMER_GROUP = "risk-writer"
PARTITIONS = 3


def _msk_token(_config: str) -> tuple[str, float]:
    """Called by librdkafka whenever it needs a fresh token. The signer uses the IAM role's credentials."""
    from aws_msk_iam_sasl_signer import MSKAuthTokenProvider

    token, expiry_ms = MSKAuthTokenProvider.generate_auth_token(REGION)
    return token, expiry_ms / 1000


log = logging.getLogger(__name__)


def _find_msk(kafka, name: str) -> str | None:
    """Bootstrap address of the ACTIVE cluster with this name, or None if there isn't one (yet)."""
    clusters = kafka.list_clusters_v2(ClusterNameFilter=name)["ClusterInfoList"]
    active = [c for c in clusters if c["ClusterName"] == name and c["State"] == "ACTIVE"]
    if not active:
        return None
    return kafka.get_bootstrap_brokers(ClusterArn=active[0]["ClusterArn"])["BootstrapBrokerStringSaslIam"]


@cache
def bootstrap_servers() -> str:
    """Where the brokers are: KAFKA_BOOTSTRAP_SERVERS, or today's MSK cluster (waiting for it if needed)."""
    if not MSK_CLUSTER:
        return BOOTSTRAP
    import boto3

    kafka = boto3.client("kafka", region_name=REGION)
    deadline = time.monotonic() + MSK_WAIT_SECONDS
    while True:
        found = _find_msk(kafka, MSK_CLUSTER)
        if found:
            log.info("using MSK cluster %s", MSK_CLUSTER)
            return found
        if time.monotonic() > deadline:
            raise RuntimeError(f"MSK cluster {MSK_CLUSTER!r} is not ACTIVE (is it created? ./scripts/aws/msk.sh status)")
        log.info("waiting for MSK cluster %s to become ACTIVE...", MSK_CLUSTER)
        time.sleep(30)


def client_config(**extra) -> dict:
    """Settings every Kafka client shares: where the brokers are and how to authenticate."""
    if AUTH not in ("none", "iam"):
        raise ValueError(f"KAFKA_AUTH must be 'none' or 'iam', not {AUTH!r}")
    config = {"bootstrap.servers": bootstrap_servers()}
    if AUTH == "iam":
        config |= {"security.protocol": "SASL_SSL", "sasl.mechanism": "OAUTHBEARER", "oauth_cb": _msk_token}
    return config | extra


def ensure_topics() -> None:
    """Create the topics if they don't exist (auto-create is off on purpose)."""
    from confluent_kafka.admin import AdminClient, NewTopic

    admin = AdminClient(client_config())
    if AUTH == "iam":
        admin.poll(1)   # lets librdkafka call oauth_cb and sign in before the first request
    existing = set(admin.list_topics(timeout=10).topics)
    new = [NewTopic(t, num_partitions=PARTITIONS, replication_factor=REPLICATION)
           for t in (TRADES_TOPIC, DLQ_TOPIC) if t not in existing]
    if not new:
        return
    for topic, future in admin.create_topics(new).items():
        future.result()
        print(f"created topic {topic}")
