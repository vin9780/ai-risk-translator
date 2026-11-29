from app.explainer import explain_with_checks, fallback_text
from app.models import ExplanationOutput, RiskSummary

BREACH = RiskSummary(book="TOR_RATES", total_dv01=-10800.0, trade_count=7, largest_trade=None,
                     limit=10000, breach=True, over_by=800.0, headroom=0.0)
WITHIN = RiskSummary(book="TOR_RATES", total_dv01=-8500.0, trade_count=6, largest_trade=None,
                     limit=10000, breach=False, over_by=0.0, headroom=1500.0)

GOOD = ExplanationOutput(explanation="RATES DV01 is -10,800, 800 over its limit of 10,000.")
BAD = ExplanationOutput(explanation="RATES is 8% over its limit.")


def fake(*answers):
    """A fake Claude that returns the given answers in order (an Exception is raised)."""
    calls = []

    def call(summary, extra=None):
        calls.append(extra)
        a = answers[len(calls) - 1]
        if isinstance(a, Exception):
            raise a
        return a

    call.calls = calls
    return call


def test_scenario_1_correct_first_time():
    out, source = explain_with_checks(BREACH, fake(GOOD))
    assert source == "claude" and out == GOOD


def test_scenario_2_fixed_on_retry():
    call = fake(BAD, GOOD)
    out, source = explain_with_checks(BREACH, call)
    assert source == "claude_retry" and out == GOOD
    assert "8%" in call.calls[1]          # retry tells Claude which figure was wrong


def test_scenario_3_fallback_after_two_failures():
    out, source = explain_with_checks(BREACH, fake(BAD, BAD))
    assert source == "fallback"
    assert out.explanation == "TOR_RATES book DV01 is -10,800.00, which is 800.00 over its limit of 10,000."


def test_invalid_json_then_good():
    out, source = explain_with_checks(BREACH, fake(ValueError("no JSON"), GOOD))
    assert source == "claude_retry"


def test_within_limit_fallback_template():
    assert fallback_text(WITHIN) == ("TOR_RATES book DV01 is -8,500.00, within its limit of 10,000, "
                                     "with 1,500.00 of headroom.")


def test_api_error_falls_back_without_crashing():
    import anthropic
    import httpx

    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    error = anthropic.APIConnectionError(request=request)
    out, source = explain_with_checks(BREACH, fake(error))
    assert source == "fallback"
    assert "800.00 over its limit" in out.explanation


# ---------- PnL explanations use the same safety flow ----------
from app.explainer import explain_pnl_with_checks, fallback_pnl_text
from app.models import BookContribution, PnlContext, PnlContributor

PNL = PnlContext(
    driver="carry", component="Carry (theta)", usd=1250.42, cad=-1003.8, total=246.62,
    trade_count=20, gains_count=12, losses_count=8,
    by_book=[BookContribution(book="TOR_RATES", value=600.0)],
    top_contributors=[PnlContributor(trade_id="T004", book="TOR_RATES", trader="A. Patel",
                                     instrument="2Y Swap", currency="CAD", value=-1317.71)],
)


def test_pnl_explanation_passes_with_verified_figures():
    good = ExplanationOutput(explanation="Carry added 246.62 today: 1,250.42 in USD, offset by -1,003.80 in CAD. T004 was the biggest drag at -1,317.71.")
    out, source = explain_pnl_with_checks(PNL, fake(good))
    assert source == "claude"


def test_pnl_explanation_invented_figure_falls_back():
    bad = ExplanationOutput(explanation="Carry was up 25% on the day.")
    out, source = explain_pnl_with_checks(PNL, fake(bad, bad))
    assert source == "fallback"
    assert out.explanation == fallback_pnl_text(PNL)
    assert "T004 in TOR_RATES at -1,317.71" in out.explanation
