"""Snapshots and risk comparison: what changed between two points in time, and why - all calculated by code.
Take one now:  python -m app.snapshots 'Start of day'
"""
import random
import sys
from datetime import timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import repository as repo
from app.db import SessionLocal
from app.models import Trade
from app.tables import SnapshotRow, SnapshotTradeRow, utcnow

PREVIOUS_CLOSE = "Previous close"


class SnapshotError(ValueError):
    pass


def take(db: Session, label: str, trades: list[Trade] | None = None, taken_at=None) -> SnapshotRow:
    """Freeze the given trades (default: the live trades) under a label."""
    trades = repo.load_trades(db) if trades is None else trades
    snap = SnapshotRow(label=label, taken_at=taken_at or utcnow())
    db.add(snap)
    db.flush()
    db.add_all(SnapshotTradeRow(snapshot_id=snap.id, trade_id=t.trade_id, book=t.book, instrument=t.instrument,
                                currency=t.currency, dv01=t.dv01, pnl=t.pnl) for t in trades)
    db.commit()
    return snap


def seed_previous_close(db: Session, seed: list[Trade]) -> bool:
    """Synthetic 'yesterday's close' so the overnight question has an answer on day one:
    - trades with new-trade PnL were booked today, so they did not exist yet
    - existing trades had slightly different DV01 (rates moved overnight)
    - one trade per job matured overnight, so it is in yesterday's close but not today."""
    rng = random.Random(7)
    prev = []
    for t in seed:
        if t.pnl_new != 0:
            continue
        prev.append(t.model_copy(update={"dv01": round(t.dv01 * (1 + rng.uniform(-0.08, 0.08)), 2)}))
    existing = db.scalar(select(SnapshotRow).where(SnapshotRow.label == PREVIOUS_CLOSE))
    if existing is not None:
        # A job added later: give its books a previous close too, without touching the others.
        have = set(db.scalars(select(SnapshotTradeRow.book).where(SnapshotTradeRow.snapshot_id == existing.id)))
        add = [t for t in prev if t.book not in have]
        db.add_all(SnapshotTradeRow(snapshot_id=existing.id, trade_id=t.trade_id, book=t.book,
                                    instrument=t.instrument, currency=t.currency, dv01=t.dv01, pnl=t.pnl)
                   for t in add)
        db.commit()
        return bool(add)
    if db.scalar(select(func.count()).select_from(SnapshotRow)):
        return False
    matured = [("M01", "TOR_RATES", "2Y Swap", "CAD", 1_850.40), ("M02", "NYC_CREDIT", "IG CDS", "USD", -930.25),
               ("M03", "LDN_FX", "GBP/USD Fwd", "USD", 1_210.75)]
    when = (utcnow() - timedelta(days=1)).replace(hour=22, minute=0, second=0, microsecond=0, tzinfo=timezone.utc)
    snap = take(db, PREVIOUS_CLOSE, prev, taken_at=when)
    db.add_all(SnapshotTradeRow(snapshot_id=snap.id, trade_id=i, book=b, instrument=ins, currency=c, dv01=d, pnl=0.0)
               for i, b, ins, c, d in matured)
    db.commit()
    return True


def list_snapshots(db: Session) -> list[dict]:
    rows = db.scalars(select(SnapshotRow).order_by(SnapshotRow.taken_at.desc()))
    return [{"snapshot_id": s.id, "label": s.label, "taken_at": _iso(s.taken_at)} for s in rows]


def _iso(dt) -> str:
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat(timespec="minutes")


def _snapshot_trades(db: Session, snapshot_id: int, books: list[str]) -> dict[str, SnapshotTradeRow]:
    if db.get(SnapshotRow, snapshot_id) is None:
        raise SnapshotError(f"Snapshot {snapshot_id} not found. Call list_snapshots to see valid IDs.")
    q = select(SnapshotTradeRow).where(SnapshotTradeRow.snapshot_id == snapshot_id, SnapshotTradeRow.book.in_(books))
    return {r.trade_id: r for r in db.scalars(q)}


def compare(db: Session, job_id: str, from_id: int, to_id: int | None = None, top_n: int = 5) -> dict:
    """DV01 change per book between two snapshots (to_id None = live), split into
    new trades + matured/removed trades + changes on existing trades. The parts always add up to the change."""
    books = repo.job_books(db, job_id)
    if not books:
        raise SnapshotError(f"Unknown job_id '{job_id}'.")
    before = _snapshot_trades(db, from_id, books)
    if to_id is None:
        after = {t.trade_id: t for t in repo.load_trades(db, books)}
        to_label = "Live"
    else:
        after = _snapshot_trades(db, to_id, books)
        to_label = db.get(SnapshotRow, to_id).label
    limits = repo.limits(db)

    movers, rows = [], []
    for book in books:
        b_ids = {i for i, r in before.items() if r.book == book}
        a_ids = {i for i, r in after.items() if r.book == book}
        new = sorted(a_ids - b_ids)
        gone = sorted(b_ids - a_ids)
        kept = sorted(a_ids & b_ids)
        new_dv01 = round(sum(after[i].dv01 for i in new), 2)
        gone_dv01 = round(-sum(before[i].dv01 for i in gone), 2)          # removing a trade removes its DV01
        moved_dv01 = round(sum(after[i].dv01 - before[i].dv01 for i in kept), 2)
        dv01_from = round(sum(before[i].dv01 for i in b_ids), 2)
        dv01_to = round(sum(after[i].dv01 for i in a_ids), 2)
        limit = limits[book]
        rows.append({
            "book": book, "dv01_from": dv01_from, "dv01_to": dv01_to, "change": round(dv01_to - dv01_from, 2),
            "from_new_trades": new_dv01, "from_matured_or_removed": gone_dv01, "from_existing_trades": moved_dv01,
            "new_trade_count": len(new), "removed_trade_count": len(gone),
            "dv01_limit": limit, "breach_before": abs(dv01_from) > limit, "breach_now": abs(dv01_to) > limit,
            "limit_status": _limit_status(abs(dv01_from) > limit, abs(dv01_to) > limit),
        })
        movers += [{"trade_id": i, "book": book, "what": "new trade", "instrument": after[i].instrument,
                    "dv01_effect": round(after[i].dv01, 2)} for i in new]
        movers += [{"trade_id": i, "book": book, "what": "matured or removed", "instrument": before[i].instrument,
                    "dv01_effect": round(-before[i].dv01, 2)} for i in gone]
        movers += [{"trade_id": i, "book": book, "what": "existing trade changed", "instrument": after[i].instrument,
                    "dv01_effect": round(after[i].dv01 - before[i].dv01, 2)} for i in kept
                   if round(after[i].dv01 - before[i].dv01, 2) != 0]

    movers.sort(key=lambda m: abs(m["dv01_effect"]), reverse=True)
    rows.sort(key=lambda r: abs(r["change"]), reverse=True)              # biggest movers first
    return {
        "job_id": job_id, "from": db.get(SnapshotRow, from_id).label, "to": to_label,
        "job_dv01_from": round(sum(r["dv01_from"] for r in rows), 2),
        "job_dv01_to": round(sum(r["dv01_to"] for r in rows), 2),
        "job_change": round(sum(r["change"] for r in rows), 2),
        "books": rows,
        "new_breaches": [r["book"] for r in rows if r["breach_now"] and not r["breach_before"]],
        "cleared_breaches": [r["book"] for r in rows if r["breach_before"] and not r["breach_now"]],
        "top_trade_movers": movers[:top_n],
    }


def _limit_status(before: bool, now: bool) -> str:
    """Spelled out by code so the model never has to infer it."""
    return {(False, False): "within limit before and now", (False, True): "NEW breach since then",
            (True, False): "breach cleared since then", (True, True): "in breach before and still in breach"}[(before, now)]


def what_if(db: Session, job_id: str, bp: float) -> dict:
    """Estimated value change if rates move by `bp` basis points: DV01 x bp per book.
    A linear (first-order) estimate - it ignores convexity, so it is less accurate for big moves."""
    books = repo.job_books(db, job_id)
    if not books:
        raise SnapshotError(f"Unknown job_id '{job_id}'.")
    if not -200 <= bp <= 200:
        raise SnapshotError("bp must be between -200 and 200.")
    rows = []
    for book in books:
        dv01 = round(sum(t.dv01 for t in repo.load_trades(db, [book])), 2)
        rows.append({"book": book, "dv01": dv01, "estimated_value_change": round(dv01 * bp, 2)})
    rows.sort(key=lambda r: r["estimated_value_change"])                 # worst first
    return {"job_id": job_id, "rate_move_bp": bp, "books": rows,
            "job_estimated_value_change": round(sum(r["estimated_value_change"] for r in rows), 2),
            "method": "linear estimate: DV01 x basis points; ignores convexity"}


if __name__ == "__main__":
    label = sys.argv[1] if len(sys.argv) > 1 else "Manual snapshot"
    with SessionLocal() as db:
        s = take(db, label)
        print(f"snapshot {s.id} '{s.label}' taken at {_iso(s.taken_at)}")
