import os
import time

from anthropic import Anthropic
from dotenv import load_dotenv

from app import audit
from app.routing import request_params, route_explain
from app.models import ExplanationOutput, PnlContext, ProductContext, RiskSummary

load_dotenv()


def bedrock_model_id(model: str) -> str:
    """claude-haiku-5-5 -> us.anthropic.claude-haiku-5-5 (Bedrock's cross-region inference profile).
    The rest of the app, the audit log and the price table keep using the short names."""
    return model if "." in model else os.getenv("BEDROCK_MODEL_PREFIX", "us.anthropic.") + model


class _BedrockMessages:
    def __init__(self, inner):
        self._inner = inner

    def create(self, **kwargs):
        return self._inner.create(**{**kwargs, "model": bedrock_model_id(kwargs["model"])})

    def stream(self, **kwargs):
        return self._inner.stream(**{**kwargs, "model": bedrock_model_id(kwargs["model"])})


class _BedrockClient:
    """Same messages.create / messages.stream interface as the Anthropic client, so no call site changes."""
    def __init__(self):
        from anthropic import AnthropicBedrock
        # Credentials come from the standard AWS chain: the ECS task role in the cloud, your CLI login locally.
        self.messages = _BedrockMessages(AnthropicBedrock(aws_region=os.getenv("AWS_REGION", "us-east-1")).messages)


def make_client():
    """LLM_PROVIDER=anthropic (default): direct API with ANTHROPIC_API_KEY.
    LLM_PROVIDER=bedrock: Claude on Amazon Bedrock with IAM credentials - no API key, billed to the AWS account."""
    if os.getenv("LLM_PROVIDER", "anthropic").strip().lower() == "bedrock":
        return _BedrockClient()
    return Anthropic()


client = make_client()
MODEL = "claude-haiku-5-5"

SYSTEM_PROMPT = """You explain trading risk to non-technical stakeholders in plain English.
Rules:
- Use ONLY the numbers in the provided risk summary. Never calculate new figures.
- Explain what DV01 means for this book, whether it is within its limit, and what that implies.
- Answer in 3-4 sentences. No jargon without a short explanation."""


def explain_risk(summary: RiskSummary) -> str:
    response = client.messages.create(
        model="claude-haiku-5-5",
        max_tokens=300,
        thinking={"type": "disabled"},
        system=SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": f"Explain this risk summary:\n{summary.model_dump_json(indent=2)}",
            }
        ],
    )
    return "".join(b.text for b in response.content if b.type == "text")

def stream_explanation(summary: RiskSummary):
    with client.messages.stream(
        model="claude-haiku-5-5",
        max_tokens=300,
        thinking={"type": "disabled"},
        system=SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": f"Explain this risk summary:\n{summary.model_dump_json(indent=2)}",
            }
        ],
    ) as stream:
        for text in stream.text_stream:
            yield text
            

JSON_SYSTEM_PROMPT = """You explain trading risk to non-technical stakeholders in plain English.
Rules:
- Use ONLY the numbers inside <risk_summary>. Never calculate, round, abbreviate or spell out figures.
- Format figures with thousands separators and two decimals (e.g. 2,765.34); never change their value.
- Say whether the book is within or over its limit, and name the largest trade if one is given.
- DV01 is signed. Compare against the limit using abs_dv01, and never call a negative number "absolute".
- Respond with ONLY a JSON object, no other text:
  {"explanation": "<3-4 plain-English sentences>", "key_drivers": ["<short point>", "<short point>"]}"""


def request_explanation(summary: RiskSummary, extra_instruction: str | None = None) -> ExplanationOutput:
    """Ask Claude for a structured risk explanation. Raises ValueError/ValidationError if the JSON is bad."""
    return _ask_json(JSON_SYSTEM_PROMPT, "risk_summary", summary.model_dump_json(indent=2), extra_instruction)


PNL_SYSTEM_PROMPT = """You explain a trading desk's daily PnL to non-technical stakeholders in plain English.
The data in <pnl_summary> describes ONE PnL driver (for example carry or market moves) across all books.
Rules:
- Use ONLY the numbers inside <pnl_summary>. Never calculate, round, abbreviate or spell out figures.
- Format figures with thousands separators and two decimals (e.g. 2,765.34); never change their value.
- Briefly say what this driver means, whether it added to or reduced PnL today, which books and trades
  drove it, and how USD and CAD compare.
- Respond with ONLY a JSON object, no other text:
  {"explanation": "<3-4 plain-English sentences>", "key_drivers": ["<short point>", "<short point>"]}"""


def request_pnl_explanation(context: PnlContext, extra_instruction: str | None = None) -> ExplanationOutput:
    """Ask Claude to explain one PnL driver. Raises ValueError/ValidationError if the JSON is bad."""
    return _ask_json(PNL_SYSTEM_PROMPT, "pnl_summary", context.model_dump_json(indent=2), extra_instruction)


PRODUCT_SYSTEM_PROMPT = """You explain a trading desk's interest-rate risk (DV01) for ONE product type
to non-technical stakeholders in plain English. DV01 is how much value changes when rates move by one basis point.
Rules:
- Use ONLY the numbers inside <product_summary>. Never calculate, round, abbreviate or spell out figures.
- Format figures with thousands separators and two decimals (e.g. 2,765.34); never change their value.
- Say how much risk this product carries, how USD and CAD compare, which books and trades drive it,
  and mention today's PnL for the product.
- Respond with ONLY a JSON object, no other text:
  {"explanation": "<3-4 plain-English sentences>", "key_drivers": ["<short point>", "<short point>"]}"""


def request_product_explanation(context: ProductContext, extra_instruction: str | None = None) -> ExplanationOutput:
    """Ask Claude to explain one product's risk. Raises ValueError/ValidationError if the JSON is bad."""
    return _ask_json(PRODUCT_SYSTEM_PROMPT, "product_summary", context.model_dump_json(indent=2), extra_instruction)


def _ask_json(system: str, tag: str, data_json: str, extra_instruction: str | None) -> ExplanationOutput:
    content = f"<{tag}>\n{data_json}\n</{tag}>"
    if extra_instruction:
        content += f"\n\n{extra_instruction}"
    started = time.perf_counter()
    params = request_params(route_explain(), 400)
    response = client.messages.create(system=system, messages=[{"role": "user", "content": content}], **params)
    audit.record_call(params["model"], response, int((time.perf_counter() - started) * 1000))
    text = "".join(b.text for b in response.content if b.type == "text")
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object in Claude's response")
    return ExplanationOutput.model_validate_json(text[start : end + 1])
