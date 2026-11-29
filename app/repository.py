"""All database reads and writes live here. Endpoints call these; risk maths stays in risk_data.py."""
from datetime import timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import JobRenameRecord, Trade
from app.tables import BookRow, JobRenameRow, JobRow, TradeRow, utcnow

TRADE_FIELDS = list(Trade.model_fields)


class DuplicateError(Exception):
    pass


def to_trade(row: TradeRow) -> Trade:
    return Trade(**{f: getattr(row, f) for f in TRADE_FIELDS})


def load_trades(db: Session, books: list[str] | None = None) -> list[Trade]:
    query = select(TradeRow).order_by(TradeRow.trade_id)
    if books is not None:
        query = query.where(TradeRow.book.in_(books))
    return [to_trade(r) for r in db.scalars(query)]


def get_trade(db: Session, trade_id: str) -> Trade | None:
    row = db.get(TradeRow, trade_id)
    return to_trade(row) if row else None


def insert_trade(db: Session, trade: Trade) -> Trade:
    db.add(TradeRow(**trade.model_dump()))
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise DuplicateError(f"Trade {trade.trade_id} already exists") from e
    return trade


def list_jobs(db: Session) -> list[JobRow]:
    return list(db.scalars(select(JobRow).order_by(JobRow.position)))


def job_books(db: Session, job_id: str) -> list[str]:
    q = select(BookRow.name).where(BookRow.job_id == job_id).order_by(BookRow.position)
    return list(db.scalars(q))


def limits(db: Session) -> dict[str, int]:
    return {b.name: b.dv01_limit for b in db.scalars(select(BookRow))}


def rename_job(db: Session, job_id: str, new_name: str, reason: str) -> JobRenameRecord:
    """Update the display name and write the audit row in ONE transaction: both happen or neither."""
    job = db.get(JobRow, job_id)
    taken = db.scalar(select(func.count()).select_from(JobRow)
                      .where(func.lower(JobRow.name) == new_name.lower(), JobRow.id != job_id))
    if taken:
        raise DuplicateError(f"Another job is already called '{new_name}'.")
    audit = JobRenameRow(job_id=job_id, old_name=job.name, new_name=new_name, reason=reason,
                         forced=not reason, at=utcnow())
    job.name = new_name
    db.add(audit)
    db.commit()
    return to_record(audit)


def rename_history(db: Session, job_id: str) -> list[JobRenameRecord]:
    q = select(JobRenameRow).where(JobRenameRow.job_id == job_id).order_by(JobRenameRow.id.desc())
    return [to_record(r) for r in db.scalars(q)]


def to_record(r: JobRenameRow) -> JobRenameRecord:
    at = r.at if r.at.tzinfo else r.at.replace(tzinfo=timezone.utc)     # SQLite drops the timezone
    return JobRenameRecord(job=r.job_id, old_name=r.old_name, new_name=r.new_name, reason=r.reason,
                           forced=r.forced, at=at.isoformat(timespec="seconds"))
