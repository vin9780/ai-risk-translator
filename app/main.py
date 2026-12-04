from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import RedirectResponse, StreamingResponse
from sqlalchemy.orm import Session

from app import repository as repo
from app import audit, auth, demo, services
from app.ask import answer_question
from app.db import get_db
from app.explainer import explain_pnl_with_checks, explain_product_with_checks, explain_with_checks
from app.llm import stream_explanation
from app.models import (
    RegionSummary,
    AskRequest, AskResponse, Book, SnapshotRequest, ExplainRequest, ExplainResponse, Job, JobId, JobRenameRecord, JobRenameRequest, PnlBreakdown, PnlDriver,
    PnlExplainRequest, PnlExplainResponse, ProductBreakdown, ProductExplainRequest, ProductExplainResponse,
    RiskSummary, SummaryResponse, Trade, Usage,
)
from app.risk_data import (
    PRODUCTS, largest_risk, pnl_breakdown, pnl_context, pnl_explain,
    product_breakdown, product_context, product_matrix, product_row, risk_matrix,
)
from app.seed import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()          # create tables and load synthetic data on first start
    yield


# Every route requires a signed-in user when AUTH_ENABLED=true (see app/auth.py); /health and /docs stay public.
app = FastAPI(title="AI Risk Translator", lifespan=lifespan, dependencies=[Depends(auth.require_user)])


def saved_usage(t, outcome: str, answer: str, tools: list[str] | None = None) -> Usage:
    """Write the audit rows for this request and return its cost summary."""
    return Usage(**audit.save(t, outcome, answer, tools))


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/docs")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/me")
def me(request: Request, db: Session = Depends(get_db)):
    """Who is signed in (the header shows this), and what a demo user has left today."""
    u = request.state.user
    return {"username": u.username, "groups": list(u.groups), "auth_enabled": auth.enabled(),
            "demo": demo.status(u.username, u.groups, db)}


@app.post("/demo-signup")
def demo_signup(body: demo.DemoSignupRequest, request: Request, db: Session = Depends(get_db)):
    """Public: instant demo account (temporary password by email), with daily limits. See app/demo.py."""
    return demo.signup(body, request, db)


QUOTA = [Depends(demo.check_quota)]   # every endpoint that calls the model


@app.get("/trades", response_model=list[Trade])
def list_trades(book: Book | None = None, limit: int = Query(10, ge=1, le=100), db: Session = Depends(get_db)):
    return repo.load_trades(db, [book] if book else None)[:limit]


@app.get("/trades/{trade_id}", response_model=Trade)
def get_trade(trade_id: str, db: Session = Depends(get_db)):
    trade = repo.get_trade(db, trade_id)
    if trade:
        return trade
    raise HTTPException(status_code=404, detail=f"Trade {trade_id} not found")


@app.post("/trades", response_model=Trade, status_code=201)
def add_trade(trade: Trade, db: Session = Depends(get_db)):
    try:
        return repo.insert_trade(db, trade)
    except repo.DuplicateError as e:
        raise HTTPException(status_code=409, detail=str(e))


def select(db: Session, job: JobId, books: list[Book] | None) -> tuple[list[str], list[Trade]]:
    """Books picked in the dropdown and their trades; HTTP 400 if a book is not in the job."""
    try:
        return services.select(db, job, books)
    except services.BookSelectionError as e:
        raise HTTPException(status_code=400, detail=str(e))


build_risk_summary = services.build_risk_summary


@app.get("/jobs", response_model=list[Job])
def list_jobs(db: Session = Depends(get_db)):
    """Landing page: one row per regional job with headline numbers."""
    jobs, limits = [], repo.limits(db)
    for row in repo.list_jobs(db):
        books, trades = select(db, row.id, None)
        rows, total = risk_matrix(trades, limits, books)
        jobs.append(Job(id=row.id, name=row.name, region=row.region, books=books, trade_count=len(trades),
                        dv01_total=total.dv01_total, pnl_total=total.pnl_total,
                        breaches=sum(r.breach for r in rows)))
    return jobs


@app.get("/regions", response_model=list[RegionSummary])
def list_regions(db: Session = Depends(get_db)):
    """Jobs grouped by region (desk), with region totals added up by the backend."""
    return services.region_summaries(db)


@app.patch("/jobs/{job_id}", response_model=JobRenameRecord)
def rename_job(job_id: JobId, request: JobRenameRequest, db: Session = Depends(get_db)):
    """Rename a job's display name. A reason is required unless the trader explicitly force-saves."""
    new_name, reason = request.name.strip(), request.reason.strip()
    if not reason and not request.force:
        raise HTTPException(status_code=422, detail="A reason is required to rename a job (or use force save).")
    current = next(j.name for j in repo.list_jobs(db) if j.id == job_id)
    if new_name == current:
        raise HTTPException(status_code=400, detail="The new name is the same as the current name.")
    try:
        return repo.rename_job(db, job_id, new_name, reason)
    except repo.DuplicateError as e:
        raise HTTPException(status_code=409, detail=str(e))


@app.get("/jobs/{job_id}/renames", response_model=list[JobRenameRecord])
def job_rename_history(job_id: JobId, db: Session = Depends(get_db)):
    """Audit trail for one job, newest first."""
    return repo.rename_history(db, job_id)


@app.get("/summary", response_model=SummaryResponse)
def get_summary(job: JobId, books: list[Book] | None = Query(None), db: Session = Depends(get_db)):
    """Desk overview for one job: risk per selected book by currency, plus PnL explained by driver."""
    chosen, trades = select(db, job, books)
    rows, total = risk_matrix(trades, repo.limits(db), chosen)
    explain_rows, explain_total = pnl_explain(trades)
    return SummaryResponse(rows=rows, total=total, by_product=product_matrix(trades),
                           product_total=product_row("TOTAL", trades),
                           pnl_explain=explain_rows, pnl_explain_total=explain_total)


@app.get("/product/{product}", response_model=ProductBreakdown)
def get_product_breakdown(product: str, job: JobId, books: list[Book] | None = Query(None), db: Session = Depends(get_db)):
    """Drill-down for one product row of the risk matrix, over the selected books."""
    if product not in PRODUCTS:
        raise HTTPException(status_code=404, detail=f"Unknown product {product}")
    _, trades = select(db, job, books)
    return product_breakdown(trades, product)


@app.get("/pnl/{driver}", response_model=PnlBreakdown)
def get_pnl_breakdown(driver: PnlDriver, job: JobId, books: list[Book] | None = Query(None), db: Session = Depends(get_db)):
    """Drill-down for one PnL driver over the selected books."""
    _, trades = select(db, job, books)
    return pnl_breakdown(trades, driver)


@app.get("/risk/{book}", response_model=RiskSummary)
def get_book_risk(book: Book, db: Session = Depends(get_db)):
    return build_risk_summary(db, book)


@app.post("/explain", response_model=ExplainResponse, dependencies=QUOTA)
def explain(request: ExplainRequest, db: Session = Depends(get_db)):
    summary = build_risk_summary(db, request.book)
    with audit.track("explain", f"book {request.book}") as t:
        out, source = explain_with_checks(summary)
    return ExplainResponse(
        book=request.book,
        summary=summary,
        explanation=out.explanation,
        key_drivers=out.key_drivers,
        source=source,
        usage=saved_usage(t, source, out.explanation),
    )

@app.post("/explain/pnl", response_model=PnlExplainResponse, dependencies=QUOTA)
def explain_pnl(request: PnlExplainRequest, db: Session = Depends(get_db)):
    """AI explanation of one PnL driver: code builds the facts, Claude explains, code checks."""
    chosen, trades = select(db, request.job, request.books)
    context = pnl_context(trades, request.driver, chosen)
    with audit.track("explain_pnl", f"{request.job} {request.driver} {','.join(chosen)}") as t:
        out, source = explain_pnl_with_checks(context)
    return PnlExplainResponse(driver=request.driver, explanation=out.explanation, key_drivers=out.key_drivers,
                              source=source, usage=saved_usage(t, source, out.explanation))


@app.post("/explain/product", response_model=ProductExplainResponse, dependencies=QUOTA)
def explain_product(request: ProductExplainRequest, db: Session = Depends(get_db)):
    """AI explanation of one product's risk over the selected books."""
    if request.product not in PRODUCTS:
        raise HTTPException(status_code=404, detail=f"Unknown product {request.product}")
    chosen, trades = select(db, request.job, request.books)
    with audit.track("explain_product", f"{request.job} {request.product} {','.join(chosen)}") as t:
        out, source = explain_product_with_checks(product_context(trades, request.product, chosen))
    return ProductExplainResponse(product=request.product, explanation=out.explanation, key_drivers=out.key_drivers,
                                  source=source, usage=saved_usage(t, source, out.explanation))


DRIVER_NAMES = {"new": "new-trade PnL", "carry": "carry (theta) PnL", "market": "market-move PnL",
                "reset": "reset PnL", "total": "total PnL"}


def page_context(request: AskRequest) -> str | None:
    """Describe the page in our own words from validated values only - never pass the client's text through,
    so a crafted 'focus' can't inject instructions into the prompt."""
    f = request.focus
    if f is None:
        return None
    if f.kind == "book" and f.name in repo_books():
        where = f"the breakdown of book {f.name}"
    elif f.kind == "product" and f.name in PRODUCTS:
        where = f"the {f.name} product breakdown"
    elif f.kind == "pnl" and f.name in DRIVER_NAMES:
        where = f"the {DRIVER_NAMES[f.name]} breakdown"
    else:
        raise HTTPException(status_code=422, detail=f"Unknown {f.kind} '{f.name}'")
    books = f" for books {', '.join(request.books)}" if request.books else ""
    return f"They are on {where}{books}. Questions like 'this', 'it' or 'why is it so large' refer to that page."


def repo_books() -> set[str]:
    from app.risk_data import BOOKS
    return set(BOOKS)


@app.post("/ask", response_model=AskResponse, dependencies=QUOTA)
def ask(request: AskRequest, db: Session = Depends(get_db)):
    """Free-form question. Claude picks the tools; code runs them and checks every figure in the answer."""
    with audit.track("ask", request.question.strip()) as t:
        r = answer_question(db, request.question.strip(), request.job_id, page=page_context(request))
    r.usage = saved_usage(t, r.source, r.answer, [c.name for c in r.tool_calls])
    return r


@app.get("/audit/requests")
def audit_requests(limit: int = Query(20, ge=1, le=200), endpoint: str | None = None, db: Session = Depends(get_db)):
    """Most recent model interactions: who asked what, what came back, what it cost."""
    from sqlalchemy import select

    from app.tables import LlmRequestRow
    q = select(LlmRequestRow).order_by(LlmRequestRow.created_at.desc()).limit(limit)
    if endpoint:
        q = q.where(LlmRequestRow.endpoint == endpoint)
    return [{"request_id": r.id, "endpoint": r.endpoint, "username": r.username, "subject": r.subject, "outcome": r.outcome,
             "tools": r.tools, "claude_calls": r.claude_calls, "input_tokens": r.input_tokens,
             "output_tokens": r.output_tokens, "cache_read_tokens": r.cache_read_tokens,
             "cost_usd": r.cost_usd, "latency_ms": r.latency_ms, "created_at": r.created_at.isoformat(),
             "answer": r.answer} for r in db.scalars(q)]


@app.get("/audit/summary")
def audit_summary(db: Session = Depends(get_db)):
    """Totals by endpoint and outcome: requests, cost, average latency."""
    from sqlalchemy import func, select

    from app.tables import LlmRequestRow
    rows = db.execute(select(LlmRequestRow.endpoint, LlmRequestRow.outcome, func.count(),
                             func.sum(LlmRequestRow.cost_usd), func.avg(LlmRequestRow.latency_ms))
                      .group_by(LlmRequestRow.endpoint, LlmRequestRow.outcome)).all()
    return {"total_requests": sum(r[2] for r in rows),
            "total_cost_usd": round(sum(r[3] or 0 for r in rows), 6),
            "by_endpoint_and_outcome": [{"endpoint": e, "outcome": o, "requests": n, "cost_usd": round(c or 0, 6),
                                         "avg_latency_ms": int(a or 0)} for e, o, n, c, a in rows]}


@app.get("/snapshots")
def get_snapshots(db: Session = Depends(get_db)):
    from app.snapshots import list_snapshots
    return list_snapshots(db)


@app.post("/snapshots", status_code=201)
def take_snapshot(request: SnapshotRequest, db: Session = Depends(get_db)):
    """Freeze live risk now, e.g. 'Start of day'. Claude can read snapshots but never create them."""
    from app.snapshots import take
    s = take(db, request.label.strip())
    return {"snapshot_id": s.id, "label": s.label}


@app.get("/compare")
def compare_risk(job: JobId, from_snapshot: int, to_snapshot: int | None = None, db: Session = Depends(get_db)):
    from app.snapshots import SnapshotError, compare
    try:
        return compare(db, job, from_snapshot, to_snapshot)
    except SnapshotError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/policies/search")
def policy_search(q: str = Query(min_length=2, max_length=300)):
    """Hybrid search over the policy documents (debugging and demos)."""
    from app.rag.retriever import search
    return search(q)


@app.post("/explain/stream", dependencies=QUOTA)
def explain_stream(request: ExplainRequest, db: Session = Depends(get_db)):
    summary = build_risk_summary(db, request.book)
    return StreamingResponse(
        stream_explanation(summary),
        media_type="text/plain",
    )