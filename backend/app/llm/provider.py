"""One function, `generate`, for every LLM call: structured output, usage logging, and an honest fallback."""
import json
import time
from datetime import timedelta
from dataclasses import dataclass
from typing import Callable, TypeVar

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..breaker import Open, breaker
from ..config import get_settings
from ..db import EVERYONE
from ..models import LLMCall, Organization, now

T = TypeVar("T", bound=BaseModel)
TEMPLATE = "template"
# USD per million tokens (input, output). Other models use the LLM_*_COST_PER_MTOK settings.
PRICES = {"claude-opus-5-6": (4, 20), "claude-sonnet-5-6": (2, 10), "claude-haiku-5-5": (0.1, 0.5)}


class LLMError(RuntimeError):
    pass


class ModelDown(LLMError):
    """The service is unreachable, overloaded or out of allowance. Counts towards its circuit breaker."""


@dataclass
class Usage:
    input: int = 0
    output: int = 0
    model: str = ""  # the model that answered, when a router chose it


def active() -> tuple[str, str] | None:
    s = get_settings()
    if s.llm_provider == "anthropic" and s.anthropic_api_key:
        return "anthropic", s.llm_model or "claude-opus-5-6"
    if s.llm_provider == "openai" and s.openai_api_key and s.llm_model:
        return "openai", s.llm_model
    return None


def calls_today(db: Session) -> int:
    """Every workspace together: they share one key and its daily allowance."""
    return db.scalar(select(func.count(LLMCall.id)).where(LLMCall.created_at >= now() - timedelta(hours=24)), execution_options=EVERYONE)


def demo_used_up(db: Session) -> bool:
    """One visitor's demo copy gets a small share of the day's calls."""
    kind, used = db.execute(select(Organization.kind, select(func.count(LLMCall.id)).where(LLMCall.created_at >= now() - timedelta(hours=24)).scalar_subquery()).where(Organization.id == db.info["org"])).one()
    return kind == "demo" and used >= get_settings().llm_demo_limit


def _anthropic(model, system, user, schema, usage):
    import anthropic
    # The SDK retries connection errors, 429s and 5xx itself.
    client = anthropic.Anthropic(api_key=get_settings().anthropic_api_key, timeout=120, max_retries=3)
    try:
        r = client.messages.parse(model=model, max_tokens=16000, system=system,
                                  messages=[{"role": "user", "content": user}], output_format=schema)
    except anthropic.APIStatusError as e:
        raise (ModelDown if e.status_code == 429 or e.status_code >= 500 else LLMError)(f"Anthropic returned HTTP {e.status_code}") from e
    except anthropic.APIConnectionError as e:
        raise ModelDown("Anthropic could not be reached") from e
    usage.input, usage.output = r.usage.input_tokens, r.usage.output_tokens
    if r.stop_reason != "end_turn" or r.parsed_output is None:
        raise LLMError(f"No usable output ({r.stop_reason})")
    return r.parsed_output


def _openai(model, system, user, schema, usage):
    """Any endpoint that speaks the OpenAI chat completions format."""
    s = get_settings()
    messages = [{"role": "system", "content": f"{system}\n\nReply with one JSON object matching this JSON Schema:\n{json.dumps(schema.model_json_schema())}"},
                {"role": "user", "content": user}]
    payload = {"model": model, "messages": messages, "response_format": {"type": "json_object"}}
    if "openrouter.ai" in s.openai_base_url:
        payload["reasoning"] = {"effort": "low"}  # these are short writing and sorting tasks
    last, trouble = "", LLMError
    for n in range(3):
        if n:
            time.sleep(2 ** n)
        try:
            r = httpx.post(f"{s.openai_base_url.rstrip('/')}/chat/completions", timeout=120,
                           headers={"Authorization": f"Bearer {s.openai_api_key}"},
                           json=payload)
        except httpx.HTTPError as e:
            last, trouble = type(e).__name__, ModelDown
            continue
        if r.status_code != 200:
            last, trouble = f"HTTP {r.status_code}", LLMError
            if r.status_code in (429, 500, 502, 503):
                trouble = ModelDown
                continue
            break
        data = r.json()
        usage.model = data.get("model") or model
        u = data.get("usage") or {}
        usage.input += u.get("prompt_tokens", 0)
        usage.output += u.get("completion_tokens", 0)
        try:
            return schema.model_validate_json(data["choices"][0]["message"]["content"] or "")
        except (ValidationError, KeyError, IndexError):
            last, trouble = "the reply did not match the schema", LLMError
    raise trouble(f"The model call failed: {last}")


def generate(db: Session, task: str, version: str, system: str, user: str, schema: type[T], fallback: Callable[[], T], use_ai: bool = True) -> tuple[T, str]:
    """Returns (output, generated_by). `generated_by` is "template" whenever no model wrote the text."""
    which = active()
    if not which or not use_ai or calls_today(db) >= get_settings().llm_daily_limit or demo_used_up(db):
        return fallback(), TEMPLATE
    provider, model = which
    usage, start, error, out = Usage(), time.monotonic(), None, None
    try:
        with breaker("language model").watch(ModelDown):
            out = {"anthropic": _anthropic, "openai": _openai}[provider](model, system, user, schema, usage)
    except Open:  # it just failed several times: don't make people wait for it again
        return fallback(), TEMPLATE
    except (LLMError, ValidationError) as e:
        error = str(e)[:500]
    s = get_settings()
    pin, pout = PRICES.get(model, (s.llm_input_cost_per_mtok, s.llm_output_cost_per_mtok))
    db.add(LLMCall(task=task, prompt_version=version, provider=provider, model=usage.model or model, input_tokens=usage.input, output_tokens=usage.output,
                   cost_usd=(usage.input * pin + usage.output * pout) / 1e6, latency_ms=int((time.monotonic() - start) * 1000),
                   ok=error is None, error=error))
    if out is None:
        return fallback(), TEMPLATE
    return out, f"ai:{usage.model or model}"
