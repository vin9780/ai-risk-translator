"""Snapshots, risk comparison and what-if: the arithmetic the agent relies on."""
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app.ask import answer_question
from app.db import SessionLocal
from app.main import app
from app.snapshots import PREVIOUS_CLOSE, compare, list_snapshots, what_if
from app.tables import SnapshotRow, SnapshotTradeRow
from app.tools import run_tool

client = TestClient(app)


def prev_close_id(db):
    return next(s["snapshot_id"] for s in list_snapshots(db) if s["label"] == PREVIOUS_CLOSE)


def test_previous_close_is_seeded_once():
    with SessionLocal() as db:
        assert [s["label"] for s in list_snapshots(db)].count(PREVIOUS_CLOSE) == 1


@pytest.mark.parametrize("job", ["test_tor", "test_nyc", "test_ldn"])
def test_change_is_explained_exactly_by_its_parts(job):
    with SessionLocal() as db:
        c = compare(db, job, prev_close_id(db))
    for b in c["books"]:
        parts = b["from_new_trades"] + b["from_matured_or_removed"] + b["from_existing_trades"]
        assert round(parts, 2) == b["change"] == round(b["dv01_to"] - b["dv01_from"], 2)
    assert c["job_change"] == round(sum(b["change"] for b in c["books"]), 2)


def test_live_side_matches_the_dashboard():
    with SessionLocal() as db:
        c = compare(db, "test_tor", prev_close_id(db))
    summary = client.get("/summary", params={"job": "test_tor"}).json()
    live = {r["book"]: r["dv01_total"] for r in summary["rows"]}
    assert {b["book"]: b["dv01_to"] for b in c["books"]} == live


def test_matured_trade_shows_as_removed():
    with SessionLocal() as db:
        c = compare(db, "test_tor", prev_close_id(db))
    rates = next(b for b in c["books"] if b["book"] == "TOR_RATES")
    assert rates["removed_trade_count"] == 1 and rates["from_matured_or_removed"] == -1850.4


def test_snapshot_vs_snapshot_with_no_change():
    with SessionLocal() as db:
        from app.snapshots import take
        a, b = take(db, "t1"), take(db, "t2")
        c = compare(db, "test_nyc", a.id, b.id)
        assert c["job_change"] == 0 and c["top_trade_movers"] == []
        for sid in (a.id, b.id):
            db.query(SnapshotTradeRow).filter_by(snapshot_id=sid).delete()
            db.query(SnapshotRow).filter_by(id=sid).delete()
        db.commit()


def test_what_if_is_dv01_times_bp():
    with SessionLocal() as db:
        w = what_if(db, "test_ldn", -25)
    for b in w["books"]:
        assert b["estimated_value_change"] == round(b["dv01"] * -25, 2)
    assert "ignores convexity" in w["method"]


def test_what_if_rejects_absurd_moves():
    with SessionLocal() as db:
        with pytest.raises(Exception):
            what_if(db, "test_tor", 5000)


def test_bad_snapshot_id_goes_back_to_claude_as_error():
    from app.tools import ToolError
    with SessionLocal() as db:
        with pytest.raises(ToolError):
            run_tool(db, "compare_risk", {"job_id": "test_tor", "from_snapshot_id": 999})


def test_compare_endpoint():
    with SessionLocal() as db:
        pid = prev_close_id(db)
    r = client.get("/compare", params={"job": "test_tor", "from_snapshot": pid})
    assert r.status_code == 200 and r.json()["to"] == "Live"
    assert client.get("/compare", params={"job": "test_tor", "from_snapshot": 999}).status_code == 404


# ---------- the agent: several steps, one checked answer ----------
def reply(*blocks, stop="end_turn"):
    return NS(content=list(blocks), stop_reason=stop)


class FakeClaude:
    def __init__(self, *responses):
        self.responses = list(responses)

    def __call__(self, **kwargs):
        return self.responses.pop(0)


def test_overnight_investigation_multi_step():
    with SessionLocal() as db:
        pid = prev_close_id(db)
        c = compare(db, "test_tor", pid)
    fx = next(b for b in c["books"] if b["book"] == "TOR_FX")
    top = c["top_trade_movers"][0]
    fake = FakeClaude(
        reply(NS(type="tool_use", id="a", name="list_snapshots", input={}), stop="tool_use"),
        reply(NS(type="tool_use", id="b", name="compare_risk", input={"job_id": "test_tor", "from_snapshot_id": pid}),
              stop="tool_use"),
        reply(NS(type="text", text=(
            f"TOR_FX moved by {fx['change']:,.2f} since the previous close and is now in breach. "
            f"New trades explain {fx['from_new_trades']:,.2f} of it, led by {top['trade_id']} at {top['dv01_effect']:,.2f}."))),
    )
    with SessionLocal() as db:
        r = answer_question(db, "Why did risk change since last night's close?", "test_tor", create=fake)
    assert r.source == "claude"
    assert [t.name for t in r.tool_calls] == ["list_snapshots", "compare_risk"]


def test_limit_status_is_spelled_out_for_every_book():
    with SessionLocal() as db:
        c = compare(db, "test_tor", prev_close_id(db))
    status = {b["book"]: b["limit_status"] for b in c["books"]}
    assert status["TOR_FX"] == "NEW breach since then"
    assert status["TOR_CREDIT"] == "within limit before and now"
