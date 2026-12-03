"""Create the tables and load the synthetic data once. Run:  python -m app.seed"""
import random

from sqlalchemy import func, select

from app.db import Base, SessionLocal, engine
from app.models import Trade
from app.risk_data import JOBS, LIMITS, book_type, generate_trades
from app.tables import BookRow, JobRow, TradeRow


def seed_trades() -> list[Trade]:
    """The same synthetic trades every time (fixed seeds): the original 72 over three jobs,
    then 24 for the second Toronto job (T073-T096) from their own generator."""
    random.seed(42)
    base = generate_trades(72)
    return base + generate_trades(24, job_ids=["test_tor2"], start=73, rng=random.Random(4242))


def _add_missing_columns() -> None:
    """create_all makes new tables but never changes existing ones, so columns added later are added here."""
    from sqlalchemy import inspect, text
    cols = {c["name"] for c in inspect(engine).get_columns("llm_requests")}
    if "username" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE llm_requests ADD COLUMN username VARCHAR(120) DEFAULT ''"))


def init_db() -> bool:
    """Create missing tables and load missing seed data. On AWS the API, consumer and MCP containers start at
    the same moment, so on PostgreSQL a database lock makes them take turns (otherwise two would insert the
    same seed rows)."""
    if engine.dialect.name != "postgresql":
        return _init_db()
    from sqlalchemy import text
    with engine.connect() as lock:
        lock.execute(text("SELECT pg_advisory_lock(424242)"))
        try:
            return _init_db()
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(424242)"))


def _init_db() -> bool:
    Base.metadata.create_all(engine)
    _add_missing_columns()
    from app.snapshots import seed_previous_close
    with SessionLocal() as db:
        # Add whatever is missing, so a job added to JOBS later also reaches an existing database
        # (renamed jobs and trades that arrived from Kafka are left alone).
        have_jobs = set(db.scalars(select(JobRow.id)))
        missing = [j for j in JOBS if j not in have_jobs]
        seed = seed_trades()
        if not missing:
            seed_previous_close(db, seed)
            return False
        for job_id in missing:
            db.add(JobRow(id=job_id, name=job_id, region=JOBS[job_id]["region"], position=list(JOBS).index(job_id)))
        db.flush()   # jobs first, so books can reference them
        for job_id in missing:
            for pos, book in enumerate(JOBS[job_id]["books"]):
                db.add(BookRow(name=book, job_id=job_id, book_type=book_type(book),
                               dv01_limit=LIMITS[book], position=pos))
        db.flush()
        new_books = {b for j in missing for b in JOBS[j]["books"]}
        new = [t for t in seed if t.book in new_books]
        have_trades = set(db.scalars(select(TradeRow.trade_id)))
        if have_trades & {t.trade_id for t in new}:
            # Kafka may already have used these IDs: renumber the new job's trades after the highest one.
            start = max(int(x[1:]) for x in have_trades) + 1
            new = [t.model_copy(update={"trade_id": f"T{start + k:03d}"}) for k, t in enumerate(new)]
            seed = [t for t in seed if t.book not in new_books] + new
        db.add_all(TradeRow(**t.model_dump()) for t in new)
        db.commit()
        seed_previous_close(db, seed)   # a fresh database gets the whole close; an old one gets the new books only
        return True


if __name__ == "__main__":
    print("Loaded synthetic data" if init_db() else "Database already has data, nothing to do")
