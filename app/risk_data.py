import random
from typing import get_args

from app.models import (
    Book, BookContribution, PnlBreakdown, ProductBreakdown, ProductContext, ProductRow, PnlContext, PnlContributor, PnlExplainRow, SummaryRow, Trade,
)

# Jobs = regional trading desks. Each job owns four books (synthetic data, fictional names).
JOBS = {
    "test_tor": {"region": "Toronto", "books": ["TOR_RATES", "TOR_CREDIT", "TOR_FX", "TOR_MMKT"]},
    "test_nyc": {"region": "New York", "books": ["NYC_RATES", "NYC_CREDIT", "NYC_FX", "NYC_MMKT"]},
    "test_ldn": {"region": "London", "books": ["LDN_RATES", "LDN_CREDIT", "LDN_FX", "LDN_MMKT"]},
    # A second Toronto job: a region (desk) can hold several jobs, and region totals add them up.
    "test_tor2": {"region": "Toronto", "books": ["TOR2_RATES", "TOR2_CREDIT", "TOR2_FX", "TOR2_MMKT"]},
}
BASE_JOBS = ["test_tor", "test_nyc", "test_ldn"]     # the original 72 trades are spread over these only
BOOKS: list[str] = list(get_args(Book))
JOB_OF_BOOK = {b: job for job, cfg in JOBS.items() for b in cfg["books"]}


def book_type(book: str) -> str:
    """TOR_RATES -> RATES"""
    return book.split("_", 1)[1]


INSTRUMENTS = {
    "RATES": ["2Y Swap", "5Y Swap", "10Y Bond"],
    "CREDIT": ["IG CDS", "HY Bond", "Corp Bond"],
    "FX": ["USD/CAD Fwd", "EUR/USD Swap", "GBP/USD Fwd"],
    "MMKT": ["3M T-Bill", "O/N Repo", "Commercial Paper"],
}
# Product type shown in the risk matrix (rows), like a trader's product view.
PRODUCT_OF = {
    "2Y Swap": "IR Swap", "5Y Swap": "IR Swap",
    "10Y Bond": "Bond", "HY Bond": "Bond", "Corp Bond": "Bond",
    "IG CDS": "CDS",
    "USD/CAD Fwd": "FX Forward", "GBP/USD Fwd": "FX Forward",
    "EUR/USD Swap": "FX Swap",
    "3M T-Bill": "Money Market", "O/N Repo": "Money Market", "Commercial Paper": "Money Market",
}
PRODUCTS = ["IR Swap", "Bond", "CDS", "FX Forward", "FX Swap", "Money Market"]

TYPE_LIMITS = {"RATES": 10_000, "CREDIT": 5_000, "FX": 8_000, "MMKT": 3_000}
LIMITS = {b: TYPE_LIMITS[book_type(b)] for b in BOOKS}
# Warning levels from policy LIM-2.3, calculated by code so the model never compares numbers itself.
TYPE_WARNINGS = {"RATES": 9_000, "CREDIT": 4_500, "FX": 7_200, "MMKT": 2_700}
WARNINGS = {b: TYPE_WARNINGS[book_type(b)] for b in BOOKS}


def warning_status(abs_dv01: float, book: str) -> str:
    warning, limit = WARNINGS[book], LIMITS[book]
    if abs_dv01 > limit:
        return "over limit (in breach)"
    if abs_dv01 > warning:
        return "above warning level, below limit"
    return "below warning level"
# Typical trade size per book type, so credit and money-market books are not constantly in breach.
DV01_SCALE = {"RATES": 1.0, "CREDIT": 0.5, "FX": 1.0, "MMKT": 0.3}

# Synthetic reference data - all names are fictional.
SOURCE_SYSTEMS = ["MUREX", "CALYPSO", "FIS"]
TRADERS = {   # per job, fictional
    "test_tor": ["A. Patel", "M. Chen", "S. Okafor", "L. Moreau"],
    "test_nyc": ["R. Singh", "J. Walsh", "D. Alvarez", "K. Brooks"],
    "test_ldn": ["E. Hughes", "P. Rossi", "N. Adeyemi", "C. Fischer"],
    "test_tor2": ["R. Gupta", "T. Nguyen", "B. Kowalski", "F. Haddad"],
}
PNL_COMPONENTS = {
    "pnl_new": "New trades",
    "pnl_carry": "Carry (theta)",
    "pnl_market": "Market moves",
    "pnl_reset": "Resets",
}
COUNTERPARTIES = ["Northbridge Bank", "Lakeshore Capital", "Maple Ridge AM", "Harbour Point LLP", "Granite Securities"]


def generate_trades(n: int, job_ids: list[str] | None = None, start: int = 1,
                    rng: random.Random | None = None) -> list[Trade]:
    """n synthetic trades, spread evenly across the jobs (default: the original three, so their trades never
    change when a job is added). New jobs get their own seeded generator and trade IDs after the existing ones."""
    job_ids = job_ids or BASE_JOBS
    random_ = rng or random
    trades = []
    for k in range(n):
        i = start + k
        book = random_.choice(JOBS[job_ids[k % len(job_ids)]]["books"])
        trades.append(
            Trade(
                trade_id=f"T{i:03d}",
                book=book,
                instrument=random_.choice(INSTRUMENTS[book_type(book)]),
                notional=round(random_.uniform(1_000_000, 50_000_000), 2),
                dv01=round(random_.uniform(-5000, 5000) * DV01_SCALE[book_type(book)], 2),
                **_trade_details(i, book),
            )
        )
    return trades


def _trade_details(i: int, book: str) -> dict:
    """Source, trader, counterparty, currency and PnL.
    Uses its own seeded generator so the original DV01 values stay unchanged."""
    rng = random.Random(1000 + i)
    details = {
        "currency": rng.choice(["USD", "CAD"]),
        "source_system": rng.choice(SOURCE_SYSTEMS),
        "trader": rng.choice(TRADERS[JOB_OF_BOOK[book]]),
        "counterparty": rng.choice(COUNTERPARTIES),
        # PnL explain: each trade's PnL is the sum of its drivers
        "pnl_new": round(rng.uniform(-3_000, 3_000), 2) if rng.random() < 0.3 else 0.0,
        "pnl_carry": round(rng.uniform(-1_500, 1_500), 2),
        "pnl_market": round(rng.uniform(-12_000, 12_000), 2),
        "pnl_reset": round(rng.uniform(-2_000, 2_000), 2) if rng.random() < 0.25 else 0.0,
    }
    details["pnl"] = round(sum(details[k] for k in PNL_COMPONENTS), 2)
    return details


def summary_row(book: str, trades: list[Trade], limit: int | None) -> SummaryRow:
    """Risk (DV01) and PnL split by currency for one book. Python does all the sums."""
    def total(field: str, ccy: str | None = None) -> float:
        return round(sum(getattr(t, field) for t in trades if ccy is None or t.currency == ccy), 2)

    dv01_total = total("dv01")
    return SummaryRow(
        book=book,
        limit=limit,
        breach=limit is not None and abs(dv01_total) > limit,
        over_by=round(max(abs(dv01_total) - limit, 0), 2) if limit else 0.0,
        headroom=round(max(limit - abs(dv01_total), 0), 2) if limit else 0.0,
        dv01_usd=total("dv01", "USD"), dv01_cad=total("dv01", "CAD"), dv01_total=dv01_total,
        pnl_usd=total("pnl", "USD"), pnl_cad=total("pnl", "CAD"), pnl_total=total("pnl"),
    )


def risk_matrix(
    trades: list[Trade], limits: dict[str, int], books: list[str] | None = None
) -> tuple[list[SummaryRow], SummaryRow]:
    """One row per selected book plus a TOTAL row over the same trades."""
    books = books or sorted({t.book for t in trades}, key=BOOKS.index)
    trades = [t for t in trades if t.book in books]
    rows = [summary_row(b, [t for t in trades if t.book == b], limits.get(b)) for b in books]
    return rows, summary_row("TOTAL", trades, None)


def dv01_by_book(trades: list[Trade]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for t in trades:
        totals[t.book] = totals.get(t.book, 0) + t.dv01
    return totals


def largest_risk(trades: list[Trade]) -> Trade:
    return max(trades, key=lambda t: abs(t.dv01))


def check_limits(
    totals: dict[str, float], limits: dict[str, int]
) -> list[tuple[str, float, int]]:
    breaches = []
    for book, total in totals.items():
        limit = limits.get(book)
        if limit is not None and abs(total) > limit:
            breaches.append((book, total, limit))
    return breaches


if __name__ == "__main__":
    random.seed(42)
    trades = generate_trades(20)

    totals = dv01_by_book(trades)
    print("DV01 by book:")
    for book, total in totals.items():
        print(f"  {book}: {total:,.2f}")

    print(f"\nLargest risk: {largest_risk(trades)}")

    breaches = check_limits(totals, LIMITS)
    if breaches:
        print("\nLimit breaches:")
        for book, total, limit in breaches:
            print(f"  {book}: {total:,.2f} exceeds limit {limit:,}")
    else:
        print("\nNo limit breaches")


def pnl_explain(trades: list[Trade]) -> tuple[list[PnlExplainRow], PnlExplainRow]:
    """Today's PnL broken down by driver and currency. The total equals the sum of the drivers."""
    rows = [pnl_driver_row(trades, field) for field in PNL_COMPONENTS]
    return rows, pnl_driver_row(trades, "pnl")


def pnl_driver_row(trades: list[Trade], field: str) -> PnlExplainRow:
    usd = round(sum(getattr(t, field) for t in trades if t.currency == "USD"), 2)
    cad = round(sum(getattr(t, field) for t in trades if t.currency == "CAD"), 2)
    driver = "total" if field == "pnl" else field.removeprefix("pnl_")
    label = "TOTAL" if field == "pnl" else PNL_COMPONENTS[field]
    return PnlExplainRow(driver=driver, component=label, usd=usd, cad=cad, total=round(usd + cad, 2))


def pnl_breakdown(trades: list[Trade], driver: str) -> PnlBreakdown:
    """Trades that contributed to one PnL driver, biggest impact first."""
    field = "pnl" if driver == "total" else f"pnl_{driver}"
    contributing = [t for t in trades if getattr(t, field) != 0]
    contributing.sort(key=lambda t: abs(getattr(t, field)), reverse=True)
    return PnlBreakdown(summary=pnl_driver_row(trades, field), trades=contributing)



def pnl_context(trades: list[Trade], driver: str, books: list[str] | None = None, top_n: int = 3) -> PnlContext:
    """Facts about one PnL driver for Claude: totals, split by book, and the biggest contributors."""
    field = "pnl" if driver == "total" else f"pnl_{driver}"
    breakdown = pnl_breakdown(trades, driver)
    values = [getattr(t, field) for t in breakdown.trades]
    by_book = [
        BookContribution(book=b, value=round(sum(getattr(t, field) for t in breakdown.trades if t.book == b), 2))
        for b in (books or sorted({t.book for t in trades}, key=BOOKS.index))
    ]
    top = [
        PnlContributor(trade_id=t.trade_id, book=t.book, trader=t.trader, instrument=t.instrument,
                       currency=t.currency, value=getattr(t, field))
        for t in breakdown.trades[:top_n]
    ]
    s = breakdown.summary
    return PnlContext(
        driver=s.driver, component=s.component, usd=s.usd, cad=s.cad, total=s.total,
        trade_count=len(values), gains_count=sum(v > 0 for v in values), losses_count=sum(v < 0 for v in values),
        by_book=by_book, top_contributors=top,
    )



def product_row(product: str, trades: list[Trade]) -> ProductRow:
    def total(field: str, ccy: str | None = None) -> float:
        return round(sum(getattr(t, field) for t in trades if ccy is None or t.currency == ccy), 2)

    return ProductRow(
        product=product, trade_count=len(trades),
        dv01_usd=total("dv01", "USD"), dv01_cad=total("dv01", "CAD"), dv01_total=total("dv01"),
        pnl_usd=total("pnl", "USD"), pnl_cad=total("pnl", "CAD"), pnl_total=total("pnl"),
    )


def product_matrix(trades: list[Trade]) -> list[ProductRow]:
    """Risk and PnL by product type; only products that have trades."""
    rows = [product_row(p, [t for t in trades if PRODUCT_OF[t.instrument] == p]) for p in PRODUCTS]
    return [r for r in rows if r.trade_count]


def product_breakdown(trades: list[Trade], product: str) -> ProductBreakdown:
    """Trades of one product, largest DV01 first."""
    picked = sorted((t for t in trades if PRODUCT_OF[t.instrument] == product), key=lambda t: abs(t.dv01), reverse=True)
    return ProductBreakdown(summary=product_row(product, picked), trades=picked)



def product_context(trades: list[Trade], product: str, books: list[str], top_n: int = 3) -> ProductContext:
    """Facts about one product for Claude: DV01 by currency and book, and the biggest trades."""
    b = product_breakdown(trades, product)
    by_book = [BookContribution(book=bk, value=round(sum(t.dv01 for t in b.trades if t.book == bk), 2))
               for bk in books if any(t.book == bk for t in b.trades)]
    top = [PnlContributor(trade_id=t.trade_id, book=t.book, trader=t.trader, instrument=t.instrument,
                          currency=t.currency, value=t.dv01) for t in b.trades[:top_n]]
    s = b.summary
    return ProductContext(product=product, dv01_usd=s.dv01_usd, dv01_cad=s.dv01_cad, dv01_total=s.dv01_total,
                          pnl_total=s.pnl_total, trade_count=s.trade_count, by_book=by_book, top_contributors=top)
