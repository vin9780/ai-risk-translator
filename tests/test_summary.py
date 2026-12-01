from fastapi.testclient import TestClient

from app.main import app
from app.seed import seed_trades
from app.models import Trade
from app.risk_data import LIMITS, risk_matrix

client = TestClient(app)
TRADES = seed_trades()          # exactly what init_db loaded into the database


def make(tid, book, ccy, dv01, pnl):
    return Trade(trade_id=tid, book=book, instrument="X", notional=1_000_000,
                 dv01=dv01, currency=ccy, pnl=pnl)


def test_matrix_splits_by_currency():
    trades = [make("T001", "TOR_RATES", "USD", 100.0, 10.0),
              make("T002", "TOR_RATES", "CAD", -40.0, -5.0),
              make("T003", "TOR_FX", "CAD", 25.0, 2.5)]
    rows, total = risk_matrix(trades, LIMITS)
    rates = next(r for r in rows if r.book == "TOR_RATES")
    assert (rates.dv01_usd, rates.dv01_cad, rates.dv01_total) == (100.0, -40.0, 60.0)
    assert (rates.pnl_usd, rates.pnl_cad, rates.pnl_total) == (10.0, -5.0, 5.0)
    assert total.dv01_total == 85.0 and total.pnl_total == 7.5


def test_summary_endpoint_matches_risk_endpoint():
    data = client.get("/summary", params={"job": "test_ldn"}).json()
    credit = next(r for r in data["rows"] if r["book"] == "LDN_CREDIT")
    risk = client.get("/risk/LDN_CREDIT").json()
    assert credit["dv01_total"] == risk["total_dv01"]
    assert credit["pnl_total"] == risk["total_pnl"]
    assert credit["breach"] is True


def test_trades_have_details():
    t = TRADES[0]
    assert t.source_system in {"MUREX", "CALYPSO", "FIS"}
    assert t.trader and t.counterparty and t.currency in {"USD", "CAD"}


def test_trade_pnl_is_sum_of_components():
    for t in TRADES:
        assert round(t.pnl_new + t.pnl_carry + t.pnl_market + t.pnl_reset, 2) == t.pnl


def test_pnl_explain_adds_up():
    data = client.get("/summary", params={"job": "test_tor"}).json()
    drivers = data["pnl_explain"]
    assert [d["component"] for d in drivers] == ["New trades", "Carry (theta)", "Market moves", "Resets"]
    assert round(sum(d["total"] for d in drivers), 2) == data["pnl_explain_total"]["total"]
    assert data["pnl_explain_total"]["total"] == data["total"]["pnl_total"]


def test_book_pnl_breakdown_adds_up():
    risk = client.get("/risk/TOR_RATES").json()
    parts = risk["pnl_new"] + risk["pnl_carry"] + risk["pnl_market"] + risk["pnl_reset"]
    assert round(parts, 2) == risk["total_pnl"]


def test_pnl_breakdown_matches_explain_row():
    summary = client.get("/summary", params={"job": "test_tor"}).json()
    market = next(r for r in summary["pnl_explain"] if r["driver"] == "market")
    data = client.get("/pnl/market", params={"job": "test_tor"}).json()
    assert data["summary"]["total"] == market["total"]
    assert round(sum(t["pnl_market"] for t in data["trades"]), 2) == market["total"]
    sizes = [abs(t["pnl_market"]) for t in data["trades"]]
    assert sizes == sorted(sizes, reverse=True)            # biggest impact first


def test_pnl_breakdown_only_contributing_trades():
    data = client.get("/pnl/new", params={"job": "test_tor"}).json()
    assert all(t["pnl_new"] != 0 for t in data["trades"])


def test_unknown_pnl_driver_rejected():
    assert client.get("/pnl/banana", params={"job": "test_tor"}).status_code == 422


def test_explain_pnl_endpoint(monkeypatch):
    from app.models import ExplanationOutput

    def fake(context, extra=None):
        return ExplanationOutput(explanation=f"{context.component} explained", key_drivers=[])

    monkeypatch.setattr("app.llm.request_pnl_explanation", fake)
    r = client.post("/explain/pnl", json={"driver": "market", "job": "test_tor"})
    assert r.status_code == 200
    assert r.json()["explanation"] == "Market moves explained"
    assert r.json()["source"] == "claude"


def test_pnl_context_top_contributors_sorted():
    from app.risk_data import pnl_context
    ctx = pnl_context(TRADES, "market")
    sizes = [abs(t.value) for t in ctx.top_contributors]
    assert sizes == sorted(sizes, reverse=True) and len(sizes) <= 3
    assert ctx.gains_count + ctx.losses_count == ctx.trade_count


# ---------- jobs and the book dropdown ----------
def test_jobs_list_four_jobs_with_four_books():
    jobs = client.get("/jobs").json()
    assert [j["id"] for j in jobs] == ["test_tor", "test_nyc", "test_ldn", "test_tor2"]
    assert all(len(j["books"]) == 4 for j in jobs)
    assert sum(j["trade_count"] for j in jobs) == len(TRADES)


def test_summary_all_books_by_default():
    data = client.get("/summary", params={"job": "test_tor"}).json()
    assert [r["book"] for r in data["rows"]] == ["TOR_RATES", "TOR_CREDIT", "TOR_FX", "TOR_MMKT"]


def test_summary_filters_selected_books():
    picked = ["TOR_RATES", "TOR_FX"]
    data = client.get("/summary", params={"job": "test_tor", "books": picked}).json()
    assert [r["book"] for r in data["rows"]] == picked
    expected = round(sum(t.dv01 for t in TRADES if t.book in picked), 2)
    assert data["total"]["dv01_total"] == expected
    assert data["pnl_explain_total"]["total"] == data["total"]["pnl_total"]


def test_book_from_another_job_rejected():
    r = client.get("/summary", params={"job": "test_tor", "books": ["LDN_FX"]})
    assert r.status_code == 400


def test_pnl_breakdown_respects_book_filter():
    data = client.get("/pnl/carry", params={"job": "test_nyc", "books": ["NYC_FX"]}).json()
    assert data["trades"] and all(t["book"] == "NYC_FX" for t in data["trades"])


# ---------- risk matrix by product ----------
def test_product_matrix_adds_up_to_total():
    data = client.get("/summary", params={"job": "test_tor"}).json()
    assert data["by_product"]
    assert round(sum(r["dv01_total"] for r in data["by_product"]), 2) == data["total"]["dv01_total"]
    assert data["product_total"]["dv01_total"] == data["total"]["dv01_total"]
    assert sum(r["trade_count"] for r in data["by_product"]) == sum(1 for t in TRADES if t.book.startswith("TOR_"))


def test_product_breakdown_matches_matrix_row():
    data = client.get("/summary", params={"job": "test_tor", "books": ["TOR_RATES", "TOR_FX"]}).json()
    row = data["by_product"][0]
    detail = client.get(f"/product/{row['product']}", params={"job": "test_tor", "books": ["TOR_RATES", "TOR_FX"]}).json()
    assert detail["summary"] == row
    assert all(t["book"] in ("TOR_RATES", "TOR_FX") for t in detail["trades"])


def test_unknown_product_404():
    assert client.get("/product/Banana", params={"job": "test_tor"}).status_code == 404


def test_explain_product_endpoint(monkeypatch):
    from app.models import ExplanationOutput

    def fake(context, extra=None):
        return ExplanationOutput(explanation=f"{context.product} has {context.trade_count} trades")

    monkeypatch.setattr("app.llm.request_product_explanation", fake)
    r = client.post("/explain/product", json={"product": "Bond", "job": "test_tor", "books": ["TOR_CREDIT"]})
    assert r.status_code == 200
    n = sum(1 for t in TRADES if t.book == "TOR_CREDIT" and t.instrument in ("HY Bond", "Corp Bond"))
    assert r.json()["explanation"] == f"Bond has {n} trades" and r.json()["source"] == "claude"


def test_explain_product_invented_figure_falls_back(monkeypatch):
    from app.models import ExplanationOutput
    monkeypatch.setattr("app.llm.request_product_explanation",
                        lambda c, extra=None: ExplanationOutput(explanation="Risk rose 40% today."))
    r = client.post("/explain/product", json={"product": "IR Swap", "job": "test_tor"})
    assert r.json()["source"] == "fallback"
    assert r.json()["explanation"].startswith("IR Swap DV01 is")


def test_summary_rows_carry_limit_headroom():
    data = client.get("/summary", params={"job": "test_tor"}).json()
    for r in data["rows"]:
        risk = client.get(f"/risk/{r['book']}").json()
        assert (r["over_by"], r["headroom"]) == (risk["over_by"], risk["headroom"])



# ---------- regions (desks) roll up their jobs ----------
def test_toronto_region_adds_up_both_jobs():
    regions = {r["region"]: r for r in client.get("/regions").json()}
    assert list(regions) == ["Toronto", "New York", "London"]
    tor = regions["Toronto"]
    jobs = {j["id"]: j for j in client.get("/jobs").json()}
    assert [j["job_id"] for j in tor["jobs"]] == ["test_tor", "test_tor2"] and tor["job_count"] == 2
    assert tor["dv01_total"] == round(jobs["test_tor"]["dv01_total"] + jobs["test_tor2"]["dv01_total"], 2)
    assert tor["pnl_total"] == round(jobs["test_tor"]["pnl_total"] + jobs["test_tor2"]["pnl_total"], 2)
    assert tor["breaches"] == jobs["test_tor"]["breaches"] + jobs["test_tor2"]["breaches"]
    assert regions["London"]["job_count"] == 1


def test_adding_a_job_does_not_change_existing_trades():
    from app.seed import init_db, seed_trades
    trades = seed_trades()
    assert len(trades) == 96 and trades[72].trade_id == "T073"
    assert {t.book.split("_")[0] for t in trades[72:]} == {"TOR2"}
    assert {t.book.split("_")[0] for t in trades[:72]} == {"TOR", "NYC", "LDN"}
    assert init_db() is False          # already seeded: running it again adds nothing
