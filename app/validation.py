import re

from app.models import PnlContext, ProductContext, RiskSummary

# A number not glued to letters (skips "T019", "5Y"), with optional $, commas, decimals, K/M or %.
NUMBER = re.compile(r"(?<![\w.])-?\$?\d[\d,]*(?:\.\d+)?(?:[kKmM]|%)?(?!\w)")


def normalize(token: str) -> float | None:
    """'10.8K' -> 10800, '$1,234' -> 1234. Percentages return None: the backend never sends them."""
    t = token.replace("$", "").replace(",", "").lstrip("-")
    if t.endswith("%"):
        return None
    scale = {"k": 1_000, "m": 1_000_000}.get(t[-1].lower(), 1)
    if scale != 1:
        t = t[:-1]
    return float(t) * scale


def allowed_values(s: RiskSummary) -> set[float]:
    """Every number the backend sent to Claude."""
    vals = {s.total_dv01, s.limit, s.trade_count, s.over_by, s.headroom, s.total_pnl, s.warning_level,
            s.pnl_new, s.pnl_carry, s.pnl_market, s.pnl_reset}
    if s.largest_trade:
        vals |= {s.largest_trade.dv01, s.largest_trade.notional, s.largest_trade.pnl}
    return {abs(round(v, 2)) for v in vals}


def allowed_values_pnl(c: PnlContext) -> set[float]:
    """Every number the backend sent to Claude for a PnL explanation."""
    vals = {c.usd, c.cad, c.total, c.trade_count, c.gains_count, c.losses_count}
    vals |= {b.value for b in c.by_book} | {t.value for t in c.top_contributors}
    return {abs(round(v, 2)) for v in vals}


def allowed_values_product(c: ProductContext) -> set[float]:
    vals = {c.dv01_usd, c.dv01_cad, c.dv01_total, c.pnl_total, c.trade_count}
    vals |= {b.value for b in c.by_book} | {t.value for t in c.top_contributors}
    return {abs(round(v, 2)) for v in vals}


def find_unverified(text: str, summary: RiskSummary) -> list[str]:
    """Numbers in the text that the backend never sent (rounding to whole numbers allowed)."""
    return find_unverified_values(text, allowed_values(summary))


def find_unverified_values(text: str, allowed: set[float]) -> list[str]:
    bad = []
    for token in NUMBER.findall(text):
        value = normalize(token)
        if value is None or not any(abs(value - a) <= 0.5 for a in allowed):
            bad.append(token)
    return bad


# "absolute DV01 is -12,873.56": an absolute value can never be negative.
NEGATIVE_ABSOLUTE = re.compile(r"\babsolute\b[^.]{0,30}?(?<![\w.])(-\$?\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)


def wording_issues(text: str) -> list[str]:
    """Statements that are wrong whatever the numbers are."""
    return [f"absolute value written as negative ({m})" for m in NEGATIVE_ABSOLUTE.findall(text)]
