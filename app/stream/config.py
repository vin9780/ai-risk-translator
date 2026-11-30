"""Kafka settings, read from the environment so the same code runs locally and on AWS (MSK)."""
import os

from dotenv import load_dotenv

load_dotenv()

BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
TRADES_TOPIC = "trades"
DLQ_TOPIC = "trades.dlq"
CONSUMER_GROUP = "risk-writer"
PARTITIONS = 3


def ensure_topics() -> None:
    """Create the topics if they don't exist (auto-create is off on purpose)."""
    from confluent_kafka.admin import AdminClient, NewTopic

    admin = AdminClient({"bootstrap.servers": BOOTSTRAP})
    existing = set(admin.list_topics(timeout=10).topics)
    new = [NewTopic(t, num_partitions=PARTITIONS, replication_factor=1)
           for t in (TRADES_TOPIC, DLQ_TOPIC) if t not in existing]
    if not new:
        return
    for topic, future in admin.create_topics(new).items():
        future.result()
        print(f"created topic {topic}")
