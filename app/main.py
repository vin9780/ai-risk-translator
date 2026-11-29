import random
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import RedirectResponse, StreamingResponse

from app.explainer import explain_pnl_with_checks, explain_product_with_checks, explain_with_checks
from app.llm import stream_explanation
from app.models import (
    Book, ExplainRequest, ExplainResponse, Job, JobId, JobRenameRecord, JobRenameRequest, PnlBreakdown, PnlDriver, PnlExplainRequest,
    PnlExplainResponse, ProductBreakdown, ProductExplainRequest, ProductExplainResponse, RiskSummary, SummaryResponse, Trade,
)
from app.risk_data import (
    JOBS, LIMITS, PRODUCTS, generate_trades, largest_risk, pnl_breakdown, pnl_context, pnl_explain,
    product_breakdown, product_context, product_matrix, product_row, risk_matrix,
)

app = FastAPI(title="AI Risk Translator")

random.seed(42)
TRADES: list[Trade] = generate_trades(72)   # 24 per job


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/docs")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/trades", response_model=list[Trade])
def list_trades(book: Book | None = None, limit: int = Query(10, ge=1, le=100)):
    trades = [t for t in TRADES if book is None or t.book == book]
    return trades[:limit]


@app.get("/trades/{trade_id}", response_model=Trade)
def get_trade(trade_id: str):
    for t in TRADES:
        if t.trade_id == trade_id:
            return t
    raise HTTPException(status_code=404, detail=f"Trade {trade_id} not found")


@app.post("/trades", response_model=Trade, status_code=201)
def add_trade(trade: Trade):
    TRADES.append(trade)
    return trade


def build_risk_summary(book: Book) -> RiskSummary:
    trades = [t for t in TRADES if t.book == book]
    total = round(sum(t.dv01 for t in trades), 2)
    limit = LIMITS[book]
    return RiskSummary(
        book=book,
        total_dv01=total,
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


def select(job: JobId, books: list[Book] | None) -> tuple[list[str], list[Trade]]:
    """Books picked in the dropdown (default: all books in the job) and their trades."""
    job_books = JOBS[job]["books"]
    chosen = [b for b in job_books if not books or b in books]   # keep the job's display order
    outside = [b for b in (books or []) if b not in job_books]
    if outside:
        raise HTTPException(status_code=400, detail=f"Books {outside} are not in job {job}")
    return chosen, [t for t in TRADES if t.book in chosen]


# Display names and their audit trail (in memory for now; moves to PostgreSQL in step 3).
JOB_NAMES: dict[str, str] = {job_id: job_id for job_id in JOBS}
JOB_RENAMES: list[JobRenameRecord] = []


@app.get("/jobs", response_model=list[Job])
def list_jobs():
    """Landing page: one row per regional job with headline numbers."""
    jobs = []
    for job_id, cfg in JOBS.items():
        books, trades = select(job_id, None)
        rows, total = risk_matrix(trades, LIMITS, books)
        jobs.append(Job(id=job_id, name=JOB_NAMES[job_id], region=cfg["region"], books=books, trade_count=len(trades),
                        dv01_total=total.dv01_total, pnl_total=total.pnl_total,
                        breaches=sum(r.breach for r in rows)))
    return jobs


@app.patch("/jobs/{job_id}", response_model=JobRenameRecord)
def rename_job(job_id: JobId, request: JobRenameRequest):
    """Rename a job's display name. A reason is required unless the trader explicitly force-saves."""
    new_name, reason = request.name.strip(), request.reason.strip()
    if not reason and not request.force:
        raise HTTPException(status_code=422, detail="A reason is required to rename a job (or use force save).")
    if new_name == JOB_NAMES[job_id]:
        raise HTTPException(status_code=400, detail="The new name is the same as the current name.")
    if any(n.lower() == new_name.lower() for j, n in JOB_NAMES.items() if j != job_id):
        raise HTTPException(status_code=409, detail=f"Another job is already called '{new_name}'.")
    record = JobRenameRecord(job=job_id, old_name=JOB_NAMES[job_id], new_name=new_name, reason=reason,
                             forced=not reason, at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    JOB_NAMES[job_id] = new_name
    JOB_RENAMES.append(record)
    return record


@app.get("/jobs/{job_id}/renames", response_model=list[JobRenameRecord])
def job_rename_history(job_id: JobId):
    """Audit trail for one job, newest first."""
    return [r for r in reversed(JOB_RENAMES) if r.job == job_id]


@app.get("/summary", response_model=SummaryResponse)
def get_summary(job: JobId, books: list[Book] | None = Query(None)):
    """Desk overview for one job: risk per selected book by currency, plus PnL explained by driver."""
    chosen, trades = select(job, books)
    rows, total = risk_matrix(trades, LIMITS, chosen)
    explain_rows, explain_total = pnl_explain(trades)
    return SummaryResponse(rows=rows, total=total, by_product=product_matrix(trades),
                           product_total=product_row("TOTAL", trades),
                           pnl_explain=explain_rows, pnl_explain_total=explain_total)


@app.get("/product/{product}", response_model=ProductBreakdown)
def get_product_breakdown(product: str, job: JobId, books: list[Book] | None = Query(None)):
    """Drill-down for one product row of the risk matrix, over the selected books."""
    if product not in PRODUCTS:
        raise HTTPException(status_code=404, detail=f"Unknown product {product}")
    _, trades = select(job, books)
    return product_breakdown(trades, product)


@app.get("/pnl/{driver}", response_model=PnlBreakdown)
def get_pnl_breakdown(driver: PnlDriver, job: JobId, books: list[Book] | None = Query(None)):
    """Drill-down for one PnL driver over the selected books."""
    _, trades = select(job, books)
    return pnl_breakdown(trades, driver)


@app.get("/risk/{book}", response_model=RiskSummary)
def get_book_risk(book: Book):
    return build_risk_summary(book)


@app.post("/explain", response_model=ExplainResponse)
def explain(request: ExplainRequest):
    summary = build_risk_summary(request.book)
    out, source = explain_with_checks(summary)
    return ExplainResponse(
        book=request.book,
        summary=summary,
        explanation=out.explanation,
        key_drivers=out.key_drivers,
        source=source,
    )

@app.post("/explain/pnl", response_model=PnlExplainResponse)
def explain_pnl(request: PnlExplainRequest):
    """AI explanation of one PnL driver: code builds the facts, Claude explains, code checks."""
    chosen, trades = select(request.job, request.books)
    context = pnl_context(trades, request.driver, chosen)
    out, source = explain_pnl_with_checks(context)
    return PnlExplainResponse(driver=request.driver, explanation=out.explanation,
                              key_drivers=out.key_drivers, source=source)


@app.post("/explain/product", response_model=ProductExplainResponse)
def explain_product(request: ProductExplainRequest):
    """AI explanation of one product's risk over the selected books."""
    if request.product not in PRODUCTS:
        raise HTTPException(status_code=404, detail=f"Unknown product {request.product}")
    chosen, trades = select(request.job, request.books)
    out, source = explain_product_with_checks(product_context(trades, request.product, chosen))
    return ProductExplainResponse(product=request.product, explanation=out.explanation,
                                  key_drivers=out.key_drivers, source=source)


@app.post("/explain/stream")
def explain_stream(request: ExplainRequest):
    summary = build_risk_summary(request.book)
    return StreamingResponse(
        stream_explanation(summary),
        media_type="text/plain",
    )