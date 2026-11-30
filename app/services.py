"""Risk calculations over database data, shared by the API endpoints and Claude's tools."""
from sqlalchemy.orm import Session

from app import repository as repo
from app.models import Book, RiskSummary, Trade
from app.risk_data import WARNINGS, largest_risk, warning_status


class BookSelectionError(ValueError):
    pass


def build_risk_summary(db: Session, book: Book) -> RiskSummary:
    trades = repo.load_trades(db, [book])
    total = round(sum(t.dv01 for t in trades), 2)
    limit = repo.limits(db)[book]
    return RiskSummary(
        book=book,
        total_dv01=total,
        abs_dv01=abs(total),
        warning_level=WARNINGS[book],
        warning_status=warning_status(abs(total), book),
        trade_count=len(trades),
        largest_trade=largest_risk(trades) if trades else None,
        limit=limit,
        breach=abs(total) > limit,
        total_pnl=round(sum(t.pnl for t in trades), 2),
        pnl_new=round(sum(t.pnl_new for t in trades), 2),
        pnl_carry=round(sum(t.pnl_carry for t in trades), 2),
        pnl_market=round(sum(t.pnl_market for t in trades), 2),
        pnl_reset=round(sum(t.pnl_reset for t in trades), 2),
        over_by=round(max(abs(total) - limit, 0), 2),
        headroom=round(max(limit - abs(total), 0), 2),
    )


def select(db: Session, job: str, books: list[Book] | None) -> tuple[list[str], list[Trade]]:
    """Books picked in the dropdown (default: all books in the job) and their trades."""
    job_books = repo.job_books(db, job)
    chosen = [b for b in job_books if not books or b in books]   # keep the job's display order
    outside = [b for b in (books or []) if b not in job_books]
    if outside:
        raise BookSelectionError(f"Books {outside} are not in job {job}")
    return chosen, repo.load_trades(db, chosen)
