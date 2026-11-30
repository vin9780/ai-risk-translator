"""Model routing: deterministic, cheap, and every route produces valid request parameters."""
import pytest

from app import routing
from app.routing import HAIKU, request_params, route_explain, route_question


@pytest.mark.parametrize("q, tier", [
    ("Why did Toronto's risk change since last night's close?", "investigation"),
    ("What would happen to New York if rates rose 50 bp?", "investigation"),
    ("Is TOR_FX over its limit?", "lookup"),
    ("What does headroom mean?", "lookup"),
    ("Give me a rundown of the desk", "standard"),
])
def test_questions_are_routed_by_kind(q, tier):
    assert route_question(q).tier == tier


def test_effort_and_thinking_are_never_sent_together(monkeypatch):
    monkeypatch.setitem(routing.EFFORT, "lookup", "low")
    lookup = request_params(route_question("Is TOR_FX over its limit?"), 800)
    assert lookup["output_config"] == {"effort": "low"} and "thinking" not in lookup
    default = request_params(route_question("Give me a rundown of the desk"), 800)
    assert default["thinking"] == {"type": "disabled"} and "output_config" not in default


def test_calibrated_default_is_haiku_with_thinking_off():
    for q in ("Is TOR_FX over its limit?", "Why did risk change since the close?", "Give me a rundown"):
        r = route_question(q)
        assert r.model == HAIKU and r.effort is None
    assert route_explain().model == HAIKU and route_explain().effort is None


def test_modes_for_the_eval(monkeypatch):
    monkeypatch.setattr(routing, "MODE", "sonnet")
    assert route_question("Is TOR_FX over its limit?").model == routing.SONNET
    monkeypatch.setattr(routing, "MODE", "haiku")
    assert route_question("Why did risk change?").effort is None


def test_thinking_off_matches_what_each_model_accepts():
    from app.routing import OPUS, SONNET, thinking_off
    assert thinking_off(HAIKU) == {"thinking": {"type": "disabled"}}
    assert thinking_off(SONNET) == {"thinking": {"type": "between_tools"}}
    assert thinking_off(OPUS) == {}                       # rejects both values: leave the parameter out
    assert request_params(routing.Route(SONNET, None, "all-sonnet"), 800)["thinking"] == {"type": "between_tools"}
