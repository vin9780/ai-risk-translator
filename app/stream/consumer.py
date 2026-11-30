"""Reads trade events from Kafka and writes them to PostgreSQL.  Run:  python -m app.stream.consumer

Delivery: at-least-once. The offset is committed only AFTER the database commit, so a crash means the
message is read again - and the processed_events table makes that second read harmless."""
import json
import logging
import signal
import time

from confluent_kafka import Consumer, KafkaError, Producer, TopicPartition

from app.db import SessionLocal
from app.seed import init_db
from app.stream.config import BOOTSTRAP, CONSUMER_GROUP, DLQ_TOPIC, TRADES_TOPIC, ensure_topics
from app.stream.events import handle_message

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("consumer")
running = True


def stop(*_):
    global running
    running = False


def main() -> None:
    init_db()
    ensure_topics()
    consumer = Consumer({
        "bootstrap.servers": BOOTSTRAP,
        "group.id": CONSUMER_GROUP,
        "enable.auto.commit": False,          # we commit ourselves, after the DB write
        "auto.offset.reset": "earliest",
    })
    dlq = Producer({"bootstrap.servers": BOOTSTRAP, "acks": "all", "enable.idempotence": True})
    consumer.subscribe([TRADES_TOPIC])
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    log.info("consuming %s as group %s", TRADES_TOPIC, CONSUMER_GROUP)

    while running:
        msg = consumer.poll(1.0)
        if msg is None:
            continue
        if msg.error():
            if msg.error().code() != KafkaError._PARTITION_EOF:
                log.error("kafka error: %s", msg.error())
            continue
        try:
            with SessionLocal() as db:
                result = handle_message(db, msg.value())
        except Exception as e:                 # e.g. database down: don't commit, re-read the message later
            log.error("partition=%d offset=%d not applied, will retry: %s", msg.partition(), msg.offset(), e)
            consumer.seek(TopicPartition(msg.topic(), msg.partition(), msg.offset()))
            time.sleep(5)
            continue

        if result.status == "invalid":
            dlq.produce(DLQ_TOPIC, key=msg.key(), value=msg.value(),
                        headers={"error": result.error or "", "source_offset": str(msg.offset())})
            dlq.flush(10)
            log.warning("partition=%d offset=%d -> DLQ: %s", msg.partition(), msg.offset(), result.error)
        else:
            log.info("partition=%d offset=%d %s trade=%s", msg.partition(), msg.offset(), result.status, result.trade_id)
        consumer.commit(message=msg, asynchronous=False)

    consumer.close()
    log.info("consumer stopped")


if __name__ == "__main__":
    main()
