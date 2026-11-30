"""Tools Claude can call. Each one only READS data that code has already calculated."""
from sqlalchemy.orm import Session

from app import repository as repo
from app import services
from app.risk_data import WARNINGS, warning_status
from app.risk_data import PNL_COMPONENTS, PRODUCTS, pnl_breakdown, product_breakdown, risk_matrix

DRIVERS = ["new", "carry", "market", "reset", "total"]

# JSON schemas sent to Claude. The description is what Claude uses to decide WHEN to call a tool.
TOOLS = [
    {
        "name": "list_jobs",
        "description": "List all regional trading jobs (desks) with their display name, region, books and "
                       "how many books are over their DV01 limit. Call this first if you don't know the job ID.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_job_risk",
        "description": "DV01 risk and today's PnL for every book in one job: DV01 by USD/CAD/total, the book's "
                       "DV01 limit, whether it is in breach, how far over the limit or how much headroom is left, "
                       "and its policy warning level with a warning_status.",
        "input_schema": {
            "type": "object",
            "properties": {"job_id": {"type": "string", "description": "Job ID, e.g. test_tor, test_nyc, test_ldn"}},
            "required": ["job_id"],
        },
    },
    {
        "name": "get_book_detail",
        "description": "Full risk summary for one book: total DV01, limit, breach, over-by/headroom, number of trades, "
                       "the largest trade by DV01, and today's PnL split into new trades, carry, market moves and resets.",
        "input_schema": {
            "type": "object",
            "properties": {"book": {"type": "string", "description": "Book name, e.g. TOR_FX"}},
            "required": ["book"],
        },
    },
    {
        "name": "get_pnl_breakdown",
        "description": "Today's PnL for one driver in one job, by USD/CAD/total, with the 5 trades that "
                       "contributed most. Drivers: new (new trades), carry (theta), market (market moves), "
                       "reset (resets), total.",
        "input_schema": {
            "type": "object",
            "properties": {
                "job_id": {"type": "string"},
                "driver": {"type": "string", "enum": DRIVERS},
            },
            "required": ["job_id", "driver"],
        },
    },
    {
        "name": "get_product_summary",
        "description": "Risk and today's value change for one product type in one job. Today's PnL IS the change "
                       "in value from start of day to end of day, so use this for questions like 'how did IR Swap "
                       "value move today'. Returns DV01 by USD/CAD/total, today's PnL split into new trades, carry, "
                       "market moves and resets, PnL by book, and the 5 trades with the biggest PnL. "
                       "Products: " + ", ".join(PRODUCTS) + ".",
        "input_schema": {
            "type": "object",
            "properties": {
                "job_id": {"type": "string"},
                "product": {"type": "string", "enum": PRODUCTS},
            },
            "required": ["job_id", "product"],
        },
    },
    {
        "name": "search_policies",
        "description": "Search the desk's risk policies and procedures: DV01 limits and warning levels, what to do "
                       "in a limit breach and by when, temporary limit increases, PnL attribution rules, trade "
                       "booking and amendment rules, and definitions. Returns the most relevant policy sections "
                       "with their section IDs (e.g. ESC-2.1). Use it for any question about rules, deadlines, "
                       "who to notify, or what a term means.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "What to look for, in plain words"}},
            "required": ["query"],
        },
    },
    {
        "name": "list_snapshots",
        "description": "List saved risk snapshots (points in time such as 'Previous close' or 'Start of day'), "
                       "newest first, with their IDs. Call this before compare_risk.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "compare_risk",
        "description": "Explain how DV01 changed between a snapshot and now (or between two snapshots) for every "
                       "book in a job. For each book: DV01 before and after, the change, and the change split into "
                       "new trades, matured or removed trades, and changes on existing trades (market moves); "
                       "breach status before and now; plus the trades that moved risk the most. "
                       "Use it for 'what changed overnight / since the close / since this morning' questions.",
        "input_schema": {
            "type": "object",
            "properties": {
                "job_id": {"type": "string"},
                "from_snapshot_id": {"type": "integer"},
                "to_snapshot_id": {"type": "integer", "description": "Omit to compare against live risk"},
            },
            "required": ["job_id", "from_snapshot_id"],
        },
    },
    {
        "name": "what_if_rate_move",
        "description": "Estimate how much each book in a job would gain or lose if interest rates moved by a "
                       "number of basis points (positive = rates up). Linear estimate: DV01 x basis points, "
                       "ignoring convexity. Use for 'what if rates rise/fall by X bp' questions.",
        "input_schema": {
            "type": "object",
            "properties": {
                "job_id": {"type": "string"},
                "bp": {"type": "number", "description": "Rate move in basis points, between -200 and 200"},
            },
            "required": ["job_id", "bp"],
        },
    },
    {
        "name": "get_trade",
        "description": "All details of one trade by its ID (e.g. T013): book, instrument, trader, counterparty, "
                       "currency, notional, DV01 and today's PnL by driver.",
        "input_schema": {
            "type": "object",
            "properties": {"trade_id": {"type": "string"}},
            "required": ["trade_id"],
        },
    },
]


# Not a data tool: when Claude calls it, the loop stops and the question goes back to the trader.
ASK_USER_TOOL = {
    "name": "ask_user",
    "description": "Ask the trader a short clarifying question instead of guessing, when the answer depends on "
                   "which book, product, job or trade they mean and it isn't stated or clear from context. "
                   "Look up the valid choices with the other tools first and pass them as options.",
    "input_schema": {
        "type": "object",
        "properties": {
            "question": {"type": "string", "description": "One short question, e.g. 'Which book do you mean?'"},
            "options": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 6,
                        "description": "The valid choices, e.g. book names"},
        },
        "required": ["question", "options"],
    },
}


class ToolError(Exception):
    """A tool was called with bad input. The message goes back to Claude so it can correct itself."""


def run_tool(db: Session, name: str, args: dict) -> dict:
    if name == "ask_user":           # only reaches here when the clarification was badly formed
        raise ToolError("ask_user needs a question and 2-6 options.")
    handler = HANDLERS.get(name)
    if handler is None:
        raise ToolError(f"Unknown tool '{name}'. Available: {', '.join(HANDLERS)}")
    return handler(db, **args)


def _jobs(db: Session) -> dict:
    out = []
    for job in repo.list_jobs(db):
        books, trades = services.select(db, job.id, None)
        rows, _ = risk_matrix(trades, repo.limits(db), books)
        out.append({"job_id": job.id, "name": job.name, "region": job.region, "books": books,
                    "breach_count": sum(r.breach for r in rows)})
    return {"jobs": out, "job_count": len(out)}


def _check_job(db: Session, job_id: str) -> str:
    """Raise if the job doesn't exist; return its display name."""
    names = {j.id: j.name for j in repo.list_jobs(db)}
    if job_id not in names:
        raise ToolError(f"Unknown job_id '{job_id}'. Call list_jobs to see valid IDs.")
    return names[job_id]


def _job_risk(db: Session, job_id: str) -> dict:
    name = _check_job(db, job_id)
    books, trades = services.select(db, job_id, None)
    rows, total = risk_matrix(trades, repo.limits(db), books)
    return {
        "job_id": job_id, "name": name,
        "books": [{"book": r.book, "dv01_usd": r.dv01_usd, "dv01_cad": r.dv01_cad, "dv01_total": r.dv01_total,
                   "abs_dv01": abs(r.dv01_total), "dv01_limit": r.limit,
                   "warning_level": WARNINGS[r.book], "warning_status": warning_status(abs(r.dv01_total), r.book), "breach": r.breach, "over_by": r.over_by, "headroom": r.headroom,
                   "pnl_total": r.pnl_total} for r in rows],
        "job_dv01_total": total.dv01_total,
        "job_pnl_total": total.pnl_total,
        "breach_count": sum(r.breach for r in rows),
    }


def _book_detail(db: Session, book: str) -> dict:
    if book not in repo.limits(db):
        raise ToolError(f"Unknown book '{book}'. Call get_job_risk to see the books in a job.")
    return services.build_risk_summary(db, book).model_dump()


def _pnl(db: Session, job_id: str, driver: str) -> dict:
    name = _check_job(db, job_id)
    if driver not in DRIVERS:
        raise ToolError(f"Unknown driver '{driver}'. Use one of {DRIVERS}.")
    _, trades = services.select(db, job_id, None)
    b = pnl_breakdown(trades, driver)
    field = "pnl" if driver == "total" else f"pnl_{driver}"
    return {
        "job_id": job_id, "name": name, "driver": b.summary.component,
        "usd": b.summary.usd, "cad": b.summary.cad, "total": b.summary.total,
        "contributing_trade_count": len(b.trades),
        "top_trades": [{"trade_id": t.trade_id, "book": t.book, "trader": t.trader, "instrument": t.instrument,
                        "currency": t.currency, "value": getattr(t, field)} for t in b.trades[:5]],
    }


def _product(db: Session, job_id: str, product: str) -> dict:
    name = _check_job(db, job_id)
    if product not in PRODUCTS:
        raise ToolError(f"Unknown product '{product}'. Use one of {PRODUCTS}.")
    books, trades = services.select(db, job_id, None)
    b = product_breakdown(trades, product)
    t = b.trades

    def total(field: str) -> float:
        return round(sum(getattr(x, field) for x in t), 2)

    by_pnl = sorted(t, key=lambda x: abs(x.pnl), reverse=True)
    return {
        "job_id": job_id, "name": name, "product": product, "trade_count": len(t),
        "dv01_usd": b.summary.dv01_usd, "dv01_cad": b.summary.dv01_cad, "dv01_total": b.summary.dv01_total,
        "value_change_today": {          # end-of-day value minus start-of-day value, explained by driver
            "total": b.summary.pnl_total,
            "new_trades": total("pnl_new"), "carry": total("pnl_carry"),
            "market_moves": total("pnl_market"), "resets": total("pnl_reset"),
        },
        "pnl_by_book": [{"book": bk, "pnl": round(sum(x.pnl for x in t if x.book == bk), 2)}
                        for bk in books if any(x.book == bk for x in t)],
        "top_trades_by_pnl": [{"trade_id": x.trade_id, "book": x.book, "instrument": x.instrument,
                               "trader": x.trader, "pnl": x.pnl} for x in by_pnl[:5]],
    }


def _policies(db: Session, query: str) -> dict:
    from app.rag.retriever import search
    if not query.strip():
        raise ToolError("query must not be empty")
    return {"query": query, "sections": search(query)}


def _snapshots(db: Session) -> dict:
    from app.snapshots import list_snapshots
    snaps = list_snapshots(db)
    return {"snapshots": snaps, "snapshot_count": len(snaps)}


def _compare(db: Session, job_id: str, from_snapshot_id: int, to_snapshot_id: int | None = None) -> dict:
    from app.snapshots import SnapshotError, compare
    name = _check_job(db, job_id)
    try:
        return {"name": name, **compare(db, job_id, int(from_snapshot_id), to_snapshot_id and int(to_snapshot_id))}
    except SnapshotError as e:
        raise ToolError(str(e))


def _what_if(db: Session, job_id: str, bp: float) -> dict:
    from app.snapshots import SnapshotError, what_if
    name = _check_job(db, job_id)
    try:
        return {"name": name, **what_if(db, job_id, float(bp))}
    except SnapshotError as e:
        raise ToolError(str(e))


def _trade(db: Session, trade_id: str) -> dict:
    t = repo.get_trade(db, trade_id)
    if t is None:
        raise ToolError(f"Trade '{trade_id}' not found.")
    return t.model_dump()


HANDLERS = {
    "list_jobs": lambda db: _jobs(db),
    "get_job_risk": _job_risk,
    "get_book_detail": _book_detail,
    "get_pnl_breakdown": _pnl,
    "get_product_summary": _product,
    "search_policies": _policies,
    "list_snapshots": lambda db: _snapshots(db),
    "compare_risk": _compare,
    "what_if_rate_move": _what_if,
    "get_trade": _trade,
}
assert set(HANDLERS) == {t["name"] for t in TOOLS}, "every tool schema needs a handler"
assert set(PNL_COMPONENTS) == {f"pnl_{d}" for d in DRIVERS if d != "total"}
