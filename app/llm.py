"""Local model client.

Extraction and classification run on the LOCAL vLLM (qwen3-30b), never on Claude.
Two reasons, both deliberate:
  cost   the variable inference bill is what breaks a flat annual licence
  gdpr   personal data is classified locally and never crosses a boundary

Claude sits on the other side of the MCP server and only ever sees governed,
minimised output.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx
from openai import OpenAI

from . import config

_CLIENT: OpenAI | None = None


def client() -> OpenAI:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = OpenAI(base_url=config.LLM_BASE_URL,
                         api_key=config.LLM_API_KEY,
                         timeout=config.LLM_TIMEOUT)
    return _CLIENT


_AVAIL: tuple[float, bool] | None = None


def available(ttl: float = 30.0) -> bool:
    """Cached probe with a short timeout.

    Without the cache every health check and every pipeline node pays the full
    retry backoff when the endpoint is down, which makes an unreachable model
    look like a hung service.
    """
    global _AVAIL
    if not config.LLM_ENABLED:
        return False
    now = time.monotonic()
    if _AVAIL and (now - _AVAIL[0]) < ttl:
        return _AVAIL[1]
    ok = False
    try:
        httpx.get(config.LLM_BASE_URL.rstrip("/") + "/models", timeout=3.0)
        ok = True
    except Exception:                                    # noqa: BLE001
        ok = False
    _AVAIL = (now, ok)
    return ok


def _coerce_json(text: str) -> dict[str, Any]:
    """qwen emits reasoning around JSON often enough to need a salvage path."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    raise ValueError(f"model did not return JSON: {text[:400]}")


def json_call(system: str, user: str, schema: dict[str, Any],
              max_tokens: int = 1200, model: str | None = None) -> dict[str, Any]:
    """Structured call. Uses vLLM guided decoding when available, falls back to
    plain JSON mode plus salvage parsing."""
    model = model or config.LLM_MODEL
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": user}]

    # ORDER MATTERS, and this cost a real bug. `guided_json` in extra_body is
    # SILENTLY IGNORED by current vLLM: it returns 200 with unconstrained output
    # rather than erroring, so a try/except around it never falls through and you
    # get plausible JSON with invented field names. The governance rules then
    # match nothing, and a health record sails through as "allow".
    # json_schema is the standard OpenAI shape and is genuinely enforced here.
    attempts = [
        {"response_format": {"type": "json_schema",
                             "json_schema": {"name": "out", "schema": schema,
                                             "strict": True}}},
        {"extra_body": {"structured_outputs": {"json": schema}}},
        {"response_format": {"type": "json_object"}},
    ]
    last: Exception | None = None
    for kwargs in attempts:
        try:
            resp = client().chat.completions.create(
                model=model, messages=messages, temperature=0.1,
                max_tokens=max_tokens, **kwargs)
            out = _coerce_json(resp.choices[0].message.content or "")
            # Verify the shape actually came back. A silently ignored constraint
            # produces valid JSON with the wrong keys, so check required keys.
            required = schema.get("required") or []
            if all(k in out for k in required):
                return out
            last = ValueError(f"schema not honoured, got keys {sorted(out)[:8]}")
        except Exception as exc:                         # noqa: BLE001
            last = exc
    raise last or ValueError("structured call failed")


# --------------------------------------------------------------------- schemas
CLASSIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "sensitivity": {"type": "string",
                        "enum": ["public", "internal", "confidential",
                                 "personal", "special_category"]},
        "contains_personal_data": {"type": "boolean"},
        "personal_data_types": {"type": "array",
                                "items": {"type": "string",
                                          "enum": config.PERSONAL_DATA_TYPES}},
        "business_category": {"type": "string"},
        "language": {"type": "string"},
        "summary": {"type": "string"},
    },
    "required": ["sensitivity", "contains_personal_data", "personal_data_types",
                 "business_category", "language", "summary"],
}

ENTITY_SCHEMA = {
    "type": "object",
    "properties": {
        "entities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string",
                             "enum": ["person", "organisation", "location", "date",
                                      "product", "money", "club", "programme", "other"]},
                    "value": {"type": "string"},
                },
                "required": ["type", "value"],
            },
        }
    },
    "required": ["entities"],
}

CLASSIFY_SYSTEM = (
    "You are a data governance classifier for Planet Fitness Group, a fitness club "
    "development and training organisation. You read a document extract and label it. "
    "Be conservative: if a document plausibly contains identifiable people, say so.\n"
    "sensitivity levels:\n"
    "  public           publishable marketing or already public material\n"
    "  internal         ordinary business content, no personal data\n"
    "  confidential     commercially sensitive, contracts, pricing, strategy\n"
    "  personal         contains identifiable individuals under GDPR\n"
    "  special_category GDPR Article 9: health, biometric, union, religion, sexual life\n"
    "business_category examples: marketing, finance, training, legal, supply chain, "
    "commercial, HR, equipment, audiovisual.\n"
    "personal_data_types MUST come from this fixed list only: "
    + ", ".join(config.PERSONAL_DATA_TYPES) + ".\n"
    "Use `health` for any medical condition, medication, allergy, injury or "
    "clinical note. Use `trainee_record` for Digiforma trainee files.\n"
    "Answer only with JSON matching the schema."
)

ENTITY_SYSTEM = (
    "Extract named entities from the document extract. Return at most 40 entities. "
    "Use the club type for fitness clubs and gyms, programme for training or class "
    "programmes such as Les Mills formats. Answer only with JSON matching the schema."
)


def classify(text: str, filename: str) -> dict[str, Any]:
    user = f"Filename: {filename}\n\nExtract:\n{text}"
    out = json_call(CLASSIFY_SYSTEM, user, CLASSIFY_SCHEMA,
                    model=config.LLM_MODEL_CLASSIFY)
    if out.get("sensitivity") not in config.SENSITIVITY_ORDER:
        out["sensitivity"] = "confidential"
    types = out.get("personal_data_types")
    out["personal_data_types"] = [t for t in types if t in config.PERSONAL_DATA_TYPES] \
        if isinstance(types, list) else []
    # Safety net: a health category or a special category label implies health
    # data even if the model omitted the tag. Fail toward MORE protection.
    cat = (out.get("business_category") or "").lower()
    if ("health" in cat or "medical" in cat
            or out.get("sensitivity") == "special_category") \
            and "health" not in out["personal_data_types"]:
        out["personal_data_types"].append("health")
    return out


def entities(text: str, filename: str) -> list[dict[str, str]]:
    user = f"Filename: {filename}\n\nExtract:\n{text}"
    out = json_call(ENTITY_SYSTEM, user, ENTITY_SCHEMA,
                    model=config.LLM_MODEL_CLASSIFY)
    got = out.get("entities") or []
    return [e for e in got if isinstance(e, dict) and e.get("value")]
