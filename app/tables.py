"""Database tables (SQLAlchemy ORM). Pydantic models in models.py stay the API contract."""
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class JobRow(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)          # stable key, e.g. test_tor
    name: Mapped[str] = mapped_column(String(40), unique=True)              # display name, renamable
    region: Mapped[str] = mapped_column(String(40))
    position: Mapped[int] = mapped_column(Integer, default=0)               # display order on the Jobs page


class BookRow(Base):
    __tablename__ = "books"
    name: Mapped[str] = mapped_column(String(30), primary_key=True)         # e.g. TOR_RATES
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    book_type: Mapped[str] = mapped_column(String(10))                      # RATES, CREDIT, FX, MMKT
    dv01_limit: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, default=0)               # display order within the job


class TradeRow(Base):
    __tablename__ = "trades"
    trade_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    book: Mapped[str] = mapped_column(ForeignKey("books.name"), index=True)
    instrument: Mapped[str] = mapped_column(String(40))
    notional: Mapped[float] = mapped_column(Float)
    dv01: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3))
    source_system: Mapped[str] = mapped_column(String(20))
    trader: Mapped[str] = mapped_column(String(60))
    counterparty: Mapped[str] = mapped_column(String(80))
    pnl: Mapped[float] = mapped_column(Float, default=0.0)
    pnl_new: Mapped[float] = mapped_column(Float, default=0.0)
    pnl_carry: Mapped[float] = mapped_column(Float, default=0.0)
    pnl_market: Mapped[float] = mapped_column(Float, default=0.0)
    pnl_reset: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class JobRenameRow(Base):
    """Audit trail: rows are only ever inserted, never updated or deleted."""
    __tablename__ = "job_renames"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    old_name: Mapped[str] = mapped_column(String(40))
    new_name: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(String(300), default="")
    forced: Mapped[bool] = mapped_column(Boolean, default=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProcessedEventRow(Base):
    """Every Kafka event ID we've applied. Kafka can deliver a message twice; this makes the second one a no-op."""
    __tablename__ = "processed_events"
    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    trade_id: Mapped[str] = mapped_column(String(10), index=True)
    event_type: Mapped[str] = mapped_column(String(10))
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SnapshotRow(Base):
    """Risk frozen at a point in time: previous close, start of day, or on demand."""
    __tablename__ = "snapshots"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    label: Mapped[str] = mapped_column(String(40))
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SnapshotTradeRow(Base):
    """One trade as it was when the snapshot was taken - so changes can be explained trade by trade."""
    __tablename__ = "snapshot_trades"
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("snapshots.id"), primary_key=True)
    trade_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    book: Mapped[str] = mapped_column(String(30), index=True)
    instrument: Mapped[str] = mapped_column(String(40))
    currency: Mapped[str] = mapped_column(String(3))
    dv01: Mapped[float] = mapped_column(Float)
    pnl: Mapped[float] = mapped_column(Float, default=0.0)
