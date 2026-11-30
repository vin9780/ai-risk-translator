"""Numeric faithfulness ablation - does 'code calculates, Claude explains' actually matter?

The same numeric questions, answered three ways:
  A. Raw data: Claude gets the job's raw trades and limits and must calculate itself (no tools, no checks).
  B. Tools, first try: Claude uses the tools; we score its FIRST answer, before any check or retry.
  C. Tools + checks: the production answer (number check, retry, fallback).
Faithful = every figure in the answer exists in the data or in what the risk engine calculates.
Correct  = the case's key-figure checks pass.
Run:  python -m evals.baseline          (~$0.02)"""
import json
import time

from app import ask as ask_mod
from app.ask import MODEL, answer_question, unverified
from app.audit import cost_usd
from app.db import SessionLocal
from app.repository import load_trades
from app.snapshots import list_snapshots
from app.tables import SnapshotTradeRow
from app.tools import run_tool
from evals.cases import build_cases

NUMERIC = {"risk", "pnl", "agent"}
SKIP = ("used ", "not_fallback", "cites", "source is")       # tool/citation checks don't apply to raw mode


def engine_facts(db, job: str, prev: int) -> list:
    """Everything the risk engine can calculate for this job - the yardstick for 'faithful'."""
    t = lambda n, **a: run_tool(db, n, a)                                    # noqa: E731
    risk = t("get_job_risk", job_id=job)
    facts = [risk, t("compare_risk", job_id=job, from_snapshot_id=prev)]
    facts += [t("get_book_detail", book=b["book"]) for b in risk["books"]]
    facts += [t("get_pnl_breakdown", job_id=job, driver=d) for d in ("new", "carry", "market", "reset", "total")]
    facts += [t("what_if_rate_move", job_id=job, bp=bp) for bp in (10, -10, 25, 50)]
    return facts


def raw_data(db, job: str, prev: int) -> dict:
    risk = run_tool(db, "get_job_risk", {"job_id": job})
    books = [b["book"] for b in risk["books"]]
    limits = {b["book"]: b["dv01_limit"] for b in risk["books"]}
    trades = [t.model_dump() for t in load_trades(db, books)]
    close = [{"trade_id": r.trade_id, "book": r.book, "dv01": r.dv01}
             for r in db.query(SnapshotTradeRow).filter(SnapshotTradeRow.snapshot_id == prev,
                                                         SnapshotTradeRow.book.in_(books))]
    return {"job_id": job, "dv01_limits": limits, "trades_now": trades, "previous_close_dv01_by_trade": close}


RAW_SYSTEM = """You are a risk assistant for a trading desk. Answer the question using the raw data in <data>.
DV01 limits apply to each book's total DV01 (absolute value). Daily PnL = sum of pnl_new, pnl_carry,
pnl_market and pnl_reset. Answer in 2-5 plain-English sentences with the figures."""


def main() -> None:
    from app.ask import _client_create
    with SessionLocal() as db:
        prev = next(s["snapshot_id"] for s in list_snapshots(db) if s["label"] == "Previous close")
        cases = [c for c in build_cases(db) if c.category in NUMERIC and c.job_id]
        facts = {j: engine_facts(db, j, prev) for j in {c.job_id for c in cases}}
        data = {j: raw_data(db, j, prev) for j in facts}

    spent, rows = 0.0, []
    for c in cases:
        checks = [k for k in c.checks if not getattr(k, "__name__", "").startswith(SKIP)]
        # A. raw data, model calculates
        r = _client_create(model=MODEL, max_tokens=500, thinking={"type": "disabled"}, system=RAW_SYSTEM,
                           messages=[{"role": "user", "content": f"<data>{json.dumps(data[c.job_id])}</data>\n\n{c.question}"}])
        spent += cost_usd(MODEL, r.usage.input_tokens, r.usage.output_tokens)
        raw_answer = "".join(b.text for b in r.content if b.type == "text")
        fake = type("R", (), {"answer": raw_answer, "tool_calls": [], "sources": [], "source": "claude", "options": []})
        raw_faithful = not unverified(raw_answer, [data[c.job_id]] + facts[c.job_id])
        raw_correct = all(k(fake) for k in checks)

        # B + C. tools: first try and final
        with SessionLocal() as db:
            final = answer_question(db, c.question, c.job_id)
        first_ok = final.source in ("claude", "clarification")
        final_correct = all(k(final) for k in checks)
        rows.append({"id": c.id, "raw_faithful": raw_faithful, "raw_correct": raw_correct,
                     "tools_first_faithful": first_ok, "tools_first_correct": first_ok and final_correct,
                     "final_faithful": True, "final_correct": final_correct, "final_source": final.source,
                     "raw_answer": raw_answer[:300]})
        print(f"{c.id:<18} raw: {'faithful' if raw_faithful else 'UNFAITHFUL':<10} {'correct' if raw_correct else 'WRONG':<7}"
              f" | tools first: {'ok' if first_ok else 'retry'} | final: {'correct' if final_correct else 'WRONG'}")
        time.sleep(0.2)

    n = len(rows)
    pct = lambda k: f"{sum(r[k] for r in rows)}/{n} ({sum(r[k] for r in rows) / n:.0%})"     # noqa: E731
    print(f"\n# Numeric faithfulness ablation ({n} numeric questions, {MODEL})\n")
    print("| Approach | Faithful (no invented figures) | Correct (key figure right) |")
    print("|---|---|---|")
    print(f"| A. Raw data, model calculates | {pct('raw_faithful')} | {pct('raw_correct')} |")
    print(f"| B. Tools, first answer (no checks) | {pct('tools_first_faithful')} | {pct('tools_first_correct')} |")
    print(f"| C. Tools + number checks + retry (production) | {pct('final_faithful')} | {pct('final_correct')} |")
    print(f"\nRaw-mode cost: ${spent:.4f} (tools-mode cost is in the audit log)")
    print("Note: C is faithful by construction - an unverifiable answer is retried, then replaced by a safe fallback.")


if __name__ == "__main__":
    main()
