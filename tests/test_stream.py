"""Consumer logic tests: no Kafka needed, because handle_message only sees bytes and a database session."""
import json
import random
import uuid

import pytest

from app.db import SessionLocal
from app.repository import get_trade
from app.stream.events import handle_message
from app.stream.producer import event, new_trade
from app.tables import ProcessedEventRow, TradeRow


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s
        # remove anything a test added, so other tests still see the original 72 trades
        s.query(ProcessedEventRow).delete()
        s.query(TradeRow).filter(TradeRow.trade_id >= "T800").delete()
        s.commit()


def msg(ev: dict) -> bytes:
    return json.dumps(ev).encode()


def test_new_trade_is_saved(db):
    ev = event(new_trade("T800", random.Random(1)))
    r = handle_message(db, msg(ev))
    assert r.status == "applied" and get_trade(db, "T800").dv01 == ev["trade"]["dv01"]


def test_same_event_twice_is_applied_once(db):
    ev = event(new_trade("T801", random.Random(2)))
    assert handle_message(db, msg(ev)).status == "applied"
    assert handle_message(db, msg(ev)).status == "duplicate"
    assert db.query(TradeRow).filter_by(trade_id="T801").count() == 1


def test_amend_updates_existing_trade(db):
    t = new_trade("T802", random.Random(3))
    handle_message(db, msg(event(t)))
    amended = t.model_copy(update={"dv01": 123.45})
    assert handle_message(db, msg(event(amended, "AMEND"))).status == "applied"
    db.expire_all()
    assert get_trade(db, "T802").dv01 == 123.45


def test_amend_for_unknown_trade_is_invalid(db):
    r = handle_message(db, msg(event(new_trade("T803", random.Random(4)), "AMEND")))
    assert r.status == "invalid" and "unknown trade" in r.error


@pytest.mark.parametrize("raw", [
    b"not json",
    b'{"event_id": "x", "event_type": "NEW", "trade": {"trade_id": "oops"}}',      # fails validation
    json.dumps({"event_id": str(uuid.uuid4()), "event_type": "DELETE", "event_time": "2026-11-29T10:00:00Z",
                "trade": {}}).encode(),                                                  # unknown event type
])
def test_bad_messages_are_invalid_and_change_nothing(db, raw):
    before = db.query(TradeRow).count()
    assert handle_message(db, raw).status == "invalid"
    assert db.query(TradeRow).count() == before


def test_new_trade_pnl_is_all_new_trade_pnl():
    t = new_trade("T804", random.Random(5))
    assert t.pnl == t.pnl_new and t.pnl_carry == t.pnl_market == t.pnl_reset == 0
