from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.repository import load_trades
from app.seed import init_db, seed_trades

client = TestClient(app)


def test_database_holds_the_seeded_trades():
    with SessionLocal() as db:
        assert load_trades(db) == sorted(seed_trades(), key=lambda t: t.trade_id)


def test_init_db_does_not_load_twice():
    assert init_db() is False


def test_posted_trade_is_stored_and_duplicate_rejected():
    trade = {"trade_id": "T900", "book": "TOR_RATES", "instrument": "2Y Swap", "notional": 1_000_000, "dv01": 10.0}
    assert client.post("/trades", json=trade).status_code == 201
    assert client.get("/trades/T900").json()["dv01"] == 10.0
    assert client.post("/trades", json=trade).status_code == 409
    # clean up so other tests see the original 72 trades
    from app.tables import TradeRow
    with SessionLocal() as db:
        db.delete(db.get(TradeRow, "T900"))
        db.commit()
