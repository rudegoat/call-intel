"""LLM extraction with schema enforcement.

The model must return JSON matching CallExtraction. Malformed or
schema-violating output is retried up to 2x with the validation error fed
back -- the failure mode of naive LLM pipelines is trusting output shape.
MOCK mode replays committed extraction fixtures (free, deterministic, CI).
"""
import json
import logging
import re
from datetime import datetime, timezone

import httpx
from pydantic import ValidationError

from app import config
from app.schema import CallExtraction

log = logging.getLogger(__name__)

PROMPT = """You are a revenue-operations analyst. Extract structured deal \
intelligence from this sales call transcript.

Return ONLY a JSON object matching this schema (no markdown, no commentary):
{schema}

Rules:
- Every meddpicc element needs a verbatim `quote` from the transcript as \
evidence; if the element was not discussed, leave value="" and confidence=0.
- confidence: 0.9+ only when explicit; 0.5-0.8 when implied; below 0.5 when \
you are guessing.
- competitors_mentioned: product/vendor names the PROSPECT mentions evaluating.
- next_steps must have a concrete owner (rep/prospect/both).
- quote must be one contiguous span copied from the transcript. Do not join
  separate lines with ellipses, and do not merge two speakers into one quote.
- deal_value: only when a budget or price figure is actually spoken. Convert
  words to numbers ("sixty thousand" -> 60000). A range is not a single
  amount: set amount null and describe the range in basis. Leave amount null
  otherwise; never infer a number from company size or seat counts. Current
  tool spend is not the buyer's budget for this purchase.
- timeline.expected_close_date: only when the speaker states when they would
  sign or decide to buy. Resolve that against a call date of {call_date} and
  return YYYY-MM-DD. A follow-up meeting, a POC debrief, or an internal
  deadline that is not a buying decision is not a close date: leave
  expected_close_date empty.
- Be conservative: an empty field is better than an invented one.

Transcript:
<transcript>
{transcript}
</transcript>"""


class InputTooLarge(ValueError):
    """The transcript is over the demo size cap. Nothing was sent to the model."""


class ProviderRejected(RuntimeError):
    """The provider refused the key. The message must not contain the key."""


def _redact(text: str, *secrets: str | None) -> str:
    for secret in secrets:
        if secret and text:
            text = text.replace(secret, "[redacted]")
    owner = config.ANTHROPIC_API_KEY
    if owner and text:
        text = text.replace(owner, "[redacted]")
    return text


class RealModel:
    """Calls Anthropic. The key is an instance attribute and is never logged."""

    def __init__(self, api_key: str | None = None):
        self.api_key = (api_key if api_key is not None else config.ANTHROPIC_API_KEY).strip()

    def __repr__(self) -> str:
        return "RealModel(api_key='[redacted]')"

    def complete(self, prompt: str) -> str:
        if not self.api_key:
            raise ProviderRejected(
                "This server has no extraction key. Use your own Anthropic key to run live."
            )
        try:
            resp = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": self.api_key,
                         "anthropic-version": "2023-06-01",
                         "content-type": "application/json"},
                json={"model": config.MODEL, "max_tokens": config.MAX_OUTPUT_TOKENS,
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=config.HTTP_TIMEOUT,
            )
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (401, 403):
                raise ProviderRejected(
                    "Anthropic rejected that API key. Nothing was written."
                ) from None
            raise RuntimeError("The model request failed. Nothing was written.") from None
        except httpx.HTTPError:
            raise RuntimeError("The model request failed. Nothing was written.") from None
        try:
            return resp.json()["content"][0]["text"]
        except Exception:
            raise RuntimeError("The model request failed. Nothing was written.") from None



def plain_punctuation(text: str) -> str:
    """Normalise typographic punctuation to plain ASCII.

    Em and en dashes are a well-known tell of machine-written text, and smart
    quotes render badly in CRM fields and CSV exports.
    """
    for fancy, plain in [("—", " - "), ("–", "-"), ("−", "-"),
                         ("‘", "'"), ("’", "'"),
                         ("“", '"'), ("”", '"'), ("…", "...")]:
        text = text.replace(fancy, plain)
    return re.sub(r"  +", " ", text)


def _parse(raw: str) -> CallExtraction:
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    return CallExtraction.model_validate(json.loads(plain_punctuation(text)))


def extract(call_id: str, transcript: str, model=None, api_key: str | None = None) -> CallExtraction:
    if len(transcript) > config.MAX_TRANSCRIPT_CHARS:
        raise InputTooLarge(
            f"transcript is {len(transcript)} characters; "
            f"this demo accepts up to {config.MAX_TRANSCRIPT_CHARS}")
    if config.MOCK and model is None:
        fixture = config.EXTRACTIONS_DIR / f"{call_id}.json"
        return CallExtraction.model_validate_json(fixture.read_text(encoding="utf-8"))

    # A visitor key replaces the owner's key for this call only. It is not logged.
    model = model or RealModel(api_key=api_key)
    secret = getattr(model, "api_key", None) or api_key
    prompt = PROMPT.format(
        schema=json.dumps(CallExtraction.model_json_schema(), indent=0),
        call_date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        transcript=transcript)
    last_error = ""
    for attempt in range(3):
        raw = model.complete(
            prompt if not last_error else
            prompt + f"\n\nYour previous output failed validation:\n{last_error}\n"
                     "Return corrected JSON only.")
        try:
            return _parse(raw)
        except (json.JSONDecodeError, ValidationError) as exc:
            last_error = _redact(str(exc)[:800], secret)
            log.warning("extraction attempt %d invalid for %s: %s",
                        attempt + 1, call_id, last_error[:120])
    raise RuntimeError(f"extraction failed schema validation 3x for {call_id}")
