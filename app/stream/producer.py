"""Publishes synthetic trade events - stands in for a front-office booking system.
Run:  python -m app.stream.producer --count 10 --interval 2
      python -m app.stream.producer --bad         (one malformed message, to see the DLQ)
      python -m app.stream.producer --duplicate   (same event twice, to see idempotency)"""
import argparse
import json
import random
import time
import uuid
from datetime import datetime, timezone

from confluent_kafka import Producer

from app.models import Trade
from app.risk_data import COUNTERPARTIES, DV01_SCALE, INSTRUMENTS, JOBS, JOB_OF_BOOK, SOURCE_SYSTEMS, TRADERS, book_type
from app.stream.config import BOOTSTRAP, TRADES_TOPIC, ensure_topics


def new_trade(trade_id: str, rng: random.Random) -> Trade:
    """A trade booked today: its PnL so far is all 'new trade' PnL."""
    book = rng.choice([b for cfg in JOBS.values() for b in cfg["books"]])
    pnl_new = round(rng.uniform(-2_000, 2_000), 2)
    return Trade(
        trade_id=trade_id, book=book, instrument=rng.choice(INSTRUMENTS[book_type(book)]),
        notional=round(rng.uniform(1_000_000, 50_000_000), 2),
        dv01=round(rng.uniform(-3_000, 3_000) * DV01_SCALE[book_type(book)], 2),
        currency=rng.choice(["USD", "CAD"]), source_system=rng.choice(SOURCE_SYSTEMS),
        trader=rng.choice(TRADERS[JOB_OF_BOOK[book]]), counterparty=rng.choice(COUNTERPARTIES),
        pnl=pnl_new, pnl_new=pnl_new,
    )


def next_trade_number() -> int:
    """Next unused trade number, so repeated runs create new trades instead of overwriting old ones."""
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.tables import TradeRow
    with SessionLocal() as db:
        ids = db.scalars(select(TradeRow.trade_id)).all()
    # Numeric, not text, max: as text "T999" sorts after "T1000".
    return max((int(i[1:]) for i in ids if i[1:].isdigit()), default=0) + 1


def event(trade: Trade, event_type: str = "NEW") -> dict:
    return {"event_id": str(uuid.uuid4()), "event_type": event_type,
            "event_time": datetime.now(timezone.utc).isoformat(), "trade": trade.model_dump()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=5)
    ap.add_argument("--interval", type=float, default=1.0, help="seconds between trades")
    ap.add_argument("--start", type=int, default=None, help="first trade number (default: next free ID)")
    ap.add_argument("--bad", action="store_true")
    ap.add_argument("--duplicate", action="store_true")
    args = ap.parse_args()

    ensure_topics()
    if args.start is None:
        args.start = next_trade_number()
    producer = Producer({
        "bootstrap.servers": BOOTSTRAP,
        "acks": "all",                 # wait for all in-sync replicas
        "enable.idempotence": True,    # broker drops duplicates caused by producer retries
    })

    def send(key: str, value: bytes) -> None:
        producer.produce(TRADES_TOPIC, key=key, value=value,
                         on_delivery=lambda err, m: print(f"  {'FAILED ' + str(err) if err else f'-> partition {m.partition()} offset {m.offset()}'}"))
        producer.poll(0)

    if args.bad:
        print("sending a malformed event")
        send("UNKNOWN", b'{"event_id": "bad-1", "event_type": "NEW", "trade": {"trade_id": "oops"}}')
    elif args.duplicate:
        ev = event(new_trade(f"T{args.start:03d}", random.Random()))
        print(f"sending event {ev['event_id']} twice")
        for _ in range(2):
            send(ev["trade"]["book"], json.dumps(ev).encode())
    else:
        rng = random.Random()
        for i in range(args.count):
            trade = new_trade(f"T{args.start + i:03d}", rng)
            print(f"{trade.trade_id} {trade.book:<11} {trade.instrument:<16} DV01 {trade.dv01:>10,.2f}")
            send(trade.book, json.dumps(event(trade)).encode())     # key = book: one book's events stay in order
            time.sleep(args.interval)
    producer.flush(10)


if __name__ == "__main__":
    main()
