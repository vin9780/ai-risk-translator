"""Trade events and how the consumer applies them. No Kafka imports here, so it's easy to test."""
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.models import Trade
from app.tables import BookRow, ProcessedEventRow, TradeRow


class TradeEvent(BaseModel):
    """What travels on the 'trades' topic."""
    event_id: str                          # unique per event; used to ignore duplicates
    event_type: Literal["NEW", "AMEND"]
    event_time: datetime
    trade: Trade


@dataclass
class Result:
    status: Literal["applied", "duplicate", "invalid"]
    event_id: str | None = None
    trade_id: str | None = None
    error: str | None = None


def handle_message(db: Session, raw: bytes) -> Result:
    """Validate one message and apply it. The trade upsert and the processed-event row are committed
    in ONE transaction, so a crash can never leave one without the other."""
    try:
        event = TradeEvent.model_validate(json.loads(raw))
    except (json.JSONDecodeError, UnicodeDecodeError, ValidationError) as e:
        return Result("invalid", error=f"{type(e).__name__}: {str(e)[:300]}")

    t = event.trade
    if db.get(ProcessedEventRow, event.event_id):
        return Result("duplicate", event.event_id, t.trade_id)
    if db.get(BookRow, t.book) is None:
        return Result("invalid", event.event_id, t.trade_id, f"Unknown book {t.book}")

    row = db.get(TradeRow, t.trade_id)
    if row is None:
        if event.event_type == "AMEND":
            return Result("invalid", event.event_id, t.trade_id, f"AMEND for unknown trade {t.trade_id}")
        db.add(TradeRow(**t.model_dump()))
    else:
        for field, value in t.model_dump().items():          # AMEND, or a NEW that was re-sent: upsert
            setattr(row, field, value)
    db.add(ProcessedEventRow(event_id=event.event_id, trade_id=t.trade_id, event_type=event.event_type))
    db.commit()
    return Result("applied", event.event_id, t.trade_id)
