from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_list_trades_default_limit():
    response = client.get("/trades")
    assert response.status_code == 200
    assert len(response.json()) == 10


def test_filter_by_book():
    response = client.get("/trades", params={"book": "TOR_CREDIT"})
    assert all(t["book"] == "TOR_CREDIT" for t in response.json())


def test_unknown_trade_returns_404():
    response = client.get("/trades/T999")
    assert response.status_code == 404

def test_limit_over_100_rejected():
    response = client.get("/trades",params={"limit": 101})
    assert response.status_code == 422

def test_negative_notional_rejected_by_api():
    trade_data = {
        "trade_id": "T999",
        "book": "TOR_RATES",
        "instrument": "X",
        "notional": -5,
        "dv01": 1.0
    }
    response = client.post("/trades", json=trade_data)
    assert response.status_code == 422 

def test_risk_credit_breach():
    response = client.get("/risk/LDN_CREDIT")
    assert response.status_code == 200
    data = response.json()
    assert data["book"] == "LDN_CREDIT"
    assert data["breach"] is True

def test_risk_fx_no_breach():
    response = client.get("/risk/NYC_FX")
    assert response.status_code == 200
    data = response.json()
    assert data["book"] == "NYC_FX"
    assert data["breach"] is False

def test_risk_invalid_book():
    response = client.get("/risk/BANANA")
    assert response.status_code == 422
    data = response.json()

def test_explain_uses_risk_summary(monkeypatch):
    from app.models import ExplanationOutput

    def fake_request(summary, extra=None):
        return ExplanationOutput(explanation=f"Fake explanation for {summary.book}")

    monkeypatch.setattr("app.llm.request_explanation", fake_request)

    response = client.post("/explain", json={"book": "LDN_CREDIT"})
    assert response.status_code == 200
    data = response.json()
    assert data["explanation"] == "Fake explanation for LDN_CREDIT"
    assert data["summary"]["breach"] is True
    assert data["source"] == "claude"

def test_explain_stream_returns_chunks(monkeypatch):
    def fake_stream(summary):
        yield "Chunk one. "
        yield f"Book is {summary.book}."

    monkeypatch.setattr("app.main.stream_explanation", fake_stream)

    response = client.post("/explain/stream", json={"book": "LDN_CREDIT"})
    assert response.status_code == 200
    assert response.text == "Chunk one. Book is LDN_CREDIT."