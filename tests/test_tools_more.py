"""The four manager-level tools: every figure is computed by code and adds up."""
import pytest

from app.db import SessionLocal
from app.seed import seed_trades
from app.tools import ToolError, run_tool

TRADES = seed_trades()


def call(name, **args):
    with SessionLocal() as db:
        return run_tool(db, name, args)


def test_attention_lists_every_breach():
    r = call("get_attention_items")
    all_breaches = [b["book"] for j in ("test_tor", "test_nyc", "test_ldn", "test_tor2")
                    for b in call("get_job_risk", job_id=j)["books"] if b["breach"]]
    assert sorted(b["book"] for b in r["books_in_breach"]) == sorted(all_breaches)
    assert r["breach_count"] == len(all_breaches)
    assert len(r["biggest_losing_trades_today"]) == 3


def test_desk_comparison_rankings_are_computed():
    r = call("get_desk_comparison")
    best = max(r["desks"], key=lambda d: d["pnl_total"])
    assert r["most_profitable"] == best["name"]
    for d in r["desks"]:
        parts = d["pnl_new_trades"] + d["pnl_carry"] + d["pnl_market_moves"] + d["pnl_resets"]
        assert round(parts, 2) == d["pnl_total"]


def test_top_losers_are_the_most_negative():
    r = call("get_top_trades", ranking="losers", n=5)
    expected = sorted(TRADES, key=lambda t: t.pnl)[:5]
    assert [t["trade_id"] for t in r["trades"]] == [t.trade_id for t in expected]


def test_counterparty_summary_and_detail_agree():
    summary = call("get_counterparty_exposure")
    one = summary["counterparties"][0]
    detail = call("get_counterparty_exposure", counterparty=one["counterparty"].split()[0].lower())
    assert detail["trade_count"] == one["trade_count"] and detail["dv01_total"] == one["dv01_total"]
    assert sum(c["trade_count"] for c in summary["counterparties"]) == summary["all_trade_count"]


def test_source_system_filter_and_errors():
    murex = call("get_counterparty_exposure", source_system="murex")
    assert murex["all_trade_count"] == sum(t.source_system == "MUREX" for t in TRADES)
    with pytest.raises(ToolError):
        call("get_counterparty_exposure", source_system="Bloomberg")
    with pytest.raises(ToolError):
        call("get_counterparty_exposure", counterparty="Nobody Ltd")



def test_region_summary_rolls_up_jobs():
    r = call("get_region_summary", region="toronto")
    tor, tor2 = call("get_job_risk", job_id="test_tor"), call("get_job_risk", job_id="test_tor2")
    assert r["region"] == "Toronto" and r["job_count"] == 2
    assert r["pnl_total"] == round(tor["job_pnl_total"] + tor2["job_pnl_total"], 2)
    assert r["books_in_breach"] == tor["breach_count"] + tor2["breach_count"]
    assert len(call("get_region_summary")["regions"]) == 3


def test_unknown_region_lists_real_ones():
    import pytest
    from app.tools import ToolError
    with pytest.raises(ToolError, match="Toronto"):
        call("get_region_summary", region="Paris")
