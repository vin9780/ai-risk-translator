"""Create the tables and load the synthetic data once. Run:  python -m app.seed"""
import random

from sqlalchemy import func, select

from app.db import Base, SessionLocal, engine
from app.models import Trade
from app.risk_data import JOBS, LIMITS, book_type, generate_trades
from app.tables import BookRow, JobRow, TradeRow


def seed_trades() -> list[Trade]:
    """The same 72 synthetic trades every time (fixed seed)."""
    random.seed(42)
    return generate_trades(72)


def init_db() -> bool:
    """Create missing tables; load jobs, books and trades only if the database is empty.
    Returns True if data was loaded."""
    Base.metadata.create_all(engine)
    from app.snapshots import seed_previous_close
    with SessionLocal() as db:
        seed_previous_close(db, seed_trades())       # needs no jobs/trades rows, so safe on an existing database
        if db.scalar(select(func.count()).select_from(JobRow)):
            return False
        for pos, (job_id, cfg) in enumerate(JOBS.items()):
            db.add(JobRow(id=job_id, name=job_id, region=cfg["region"], position=pos))
        db.flush()   # jobs first, so books can reference them
        for cfg_job, cfg in JOBS.items():
            for pos, book in enumerate(cfg["books"]):
                db.add(BookRow(name=book, job_id=cfg_job, book_type=book_type(book),
                               dv01_limit=LIMITS[book], position=pos))
        db.flush()
        db.add_all(TradeRow(**t.model_dump()) for t in seed_trades())
        db.commit()
        return True


if __name__ == "__main__":
    print("Loaded synthetic data" if init_db() else "Database already has data, nothing to do")
