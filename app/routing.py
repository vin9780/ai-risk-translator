"""Model routing and effort calibration: pick the cheapest model + effort that handles each request well.

Rules are deterministic (no extra model call to decide): a router that itself costs a model call per
request would eat the savings. Which tier each kind of request gets is decided by the eval, not by guessing:
   python -m evals.run --routing haiku | routed | sonnet
"""
import os
import re
from dataclasses import dataclass

HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"
OPUS = "claude-opus-5-5"

# Global switch, used by the eval to compare strategies: "routed" (default), "haiku" (everything on Haiku,
# default effort), "sonnet" (everything on Sonnet - the quality/cost reference point).
MODE = os.getenv("MODEL_ROUTING", "routed")
COMPLEX_MODEL = os.getenv("COMPLEX_MODEL", HAIKU)     # which model multi-step investigations get when routed

# Effort per tier, calibrated by eval (60 questions, 2026-11-30): on Haiku, effort "high" doubled cost and
# latency on investigations with no accuracy gain (7/7 either way), and "low" saved nothing on lookups because
# setting effort means thinking can't be switched off. So the default for every tier is None: thinking off.
# Override per tier with e.g. EFFORT_INVESTIGATION=high to re-test.
EFFORT = {tier: (os.getenv(f"EFFORT_{tier.upper()}") or None)
          for tier in ("lookup", "standard", "investigation", "explain")}

INVESTIGATION = re.compile(
    r"\b(why|changed?|since|overnight|compare|investigat\w*|what if|what would|brief(ing)?|"
    r"rates? (rise|rose|fall|fell|move)|bp\b|basis points?)", re.IGNORECASE)
LOOKUP = re.compile(r"^\s*(what is|what's|what was|what are|what does|who|which|how many|how much|is|are|does|define|when)\b",
                    re.IGNORECASE)


@dataclass(frozen=True)
class Route:
    model: str
    effort: str | None        # None = model default (and thinking stays disabled, as before routing)
    tier: str                 # lookup / standard / investigation / explain


def route_question(question: str) -> Route:
    """Ask box: multi-step investigations get more effort; short factual lookups get less."""
    if MODE == "haiku":
        return Route(HAIKU, None, "all-haiku")
    if MODE == "sonnet":
        return Route(SONNET, None, "all-sonnet")
    if INVESTIGATION.search(question):
        return Route(COMPLEX_MODEL, EFFORT["investigation"], "investigation")
    if LOOKUP.search(question) and len(question) <= 100:
        return Route(HAIKU, EFFORT["lookup"], "lookup")
    return Route(HAIKU, EFFORT["standard"], "standard")


def route_explain() -> Route:
    """Explain panels: one structured JSON answer from facts already given - the simplest task."""
    if MODE == "sonnet":
        return Route(SONNET, None, "all-sonnet")
    if MODE == "haiku":
        return Route(HAIKU, None, "all-haiku")
    return Route(HAIKU, EFFORT["explain"], "explain")


def thinking_off(model: str) -> dict:
    """Request params that stop the model thinking before it answers. This differs by model (each found by
    a 400 error in the evals): Haiku 5.5 takes "disabled"; Sonnet 5.5 takes "between_tools"; Opus 5.5 rejects
    both, so the parameter is simply left out. Returns a dict to merge into the request."""
    if model.startswith("claude-haiku"):
        return {"thinking": {"type": "disabled"}}
    if model.startswith("claude-sonnet"):
        return {"thinking": {"type": "between_tools"}}
    return {}


def request_params(route: Route, max_tokens: int) -> dict:
    """Effort goes in output_config. Thinking can't be explicitly disabled together with an effort level,
    so when effort is set we leave thinking at the model's default and allow more tokens for it."""
    if route.effort is None:
        return {"model": route.model, "max_tokens": max_tokens, **thinking_off(route.model)}
    return {"model": route.model, "max_tokens": max_tokens * 3, "output_config": {"effort": route.effort}}
