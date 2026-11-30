"""Code computes, Claude explains, code checks: retry once, then fall back to a template."""
import logging
from collections.abc import Callable

import anthropic
from pydantic import ValidationError

from app import llm
from app.models import ExplanationOutput, PnlContext, ProductContext, RiskSummary
from app.validation import (
    allowed_values, allowed_values_pnl, allowed_values_product, find_unverified_values, wording_issues,
)

log = logging.getLogger("explainer")

RETRY_INSTRUCTION = (
    "Your previous answer was rejected because it contained figures that are not in "
    "<{tag}>: {bad}. Use ONLY the figures in <{tag}>, written exactly as given."
)


def fallback_text(s: RiskSummary) -> str:
    """Pre-built templates filled with verified numbers only."""
    if s.breach:
        return (f"{s.book} book DV01 is {s.total_dv01:,.2f}, which is {s.over_by:,.2f} "
                f"over its limit of {s.limit:,}.")
    return (f"{s.book} book DV01 is {s.total_dv01:,.2f}, within its limit of {s.limit:,}, "
            f"with {s.headroom:,.2f} of headroom.")


def fallback_pnl_text(c: PnlContext) -> str:
    text = (f"{c.component} PnL today is {c.total:,.2f} across {c.trade_count} trades "
            f"({c.usd:,.2f} in USD and {c.cad:,.2f} in CAD).")
    if c.top_contributors:
        t = c.top_contributors[0]
        text += f" The largest contributor is {t.trade_id} in {t.book} at {t.value:,.2f}."
    return text


def explain_with_checks(
    summary: RiskSummary,
    call: Callable[..., ExplanationOutput] | None = None,
) -> tuple[ExplanationOutput, str]:
    """Risk explanation. Returns (explanation, source): 'claude', 'claude_retry' or 'fallback'."""
    return _checked(summary, call or llm.request_explanation, allowed_values(summary),
                    fallback_text(summary), tag="risk_summary", label=f"book={summary.book}")


def explain_pnl_with_checks(
    context: PnlContext,
    call: Callable[..., ExplanationOutput] | None = None,
) -> tuple[ExplanationOutput, str]:
    """PnL driver explanation, with exactly the same safety flow."""
    return _checked(context, call or llm.request_pnl_explanation, allowed_values_pnl(context),
                    fallback_pnl_text(context), tag="pnl_summary", label=f"pnl={context.driver}")


def fallback_product_text(c: ProductContext) -> str:
    text = (f"{c.product} DV01 is {c.dv01_total:,.2f} across {c.trade_count} trades "
            f"({c.dv01_usd:,.2f} in USD and {c.dv01_cad:,.2f} in CAD), with PnL today of {c.pnl_total:,.2f}.")
    if c.top_contributors:
        t = c.top_contributors[0]
        text += f" The largest position is {t.trade_id} in {t.book} with DV01 of {t.value:,.2f}."
    return text


def explain_product_with_checks(
    context: ProductContext,
    call: Callable[..., ExplanationOutput] | None = None,
) -> tuple[ExplanationOutput, str]:
    """Product risk explanation, same safety flow."""
    return _checked(context, call or llm.request_product_explanation, allowed_values_product(context),
                    fallback_product_text(context), tag="product_summary", label=f"product={context.product}")


def _checked(payload, call, allowed: set[float], fallback: str, tag: str, label: str):
    extra = None
    for attempt, source in ((1, "claude"), (2, "claude_retry")):
        try:
            out = call(payload, extra)
        except anthropic.APIError as e:
            # Claude unavailable (auth, credits, outage): degrade gracefully, never crash the endpoint.
            log.error("%s attempt=%d Claude API error: %s", label, attempt, e)
            break
        except (ValueError, ValidationError) as e:
            log.warning("%s attempt=%d invalid JSON: %s", label, attempt, e)
            extra = "Your previous answer was not valid JSON. Respond with ONLY the JSON object."
            continue
        full = " ".join([out.explanation, *out.key_drivers])
        bad = find_unverified_values(full, allowed) + wording_issues(full)
        if not bad:
            return out, source
        log.warning("%s attempt=%d unverified figures: %s", label, attempt, bad)
        extra = RETRY_INSTRUCTION.format(tag=tag, bad=", ".join(bad))
    log.error("%s no verified explanation, using fallback", label)
    return ExplanationOutput(explanation=fallback), "fallback"
