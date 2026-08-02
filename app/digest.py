"""Slack deal digest per processed call."""
import logging

import httpx

from app import config
from app.schema import CallExtraction

log = logging.getLogger(__name__)

_SENTIMENT_EMOJI = {"positive": "🟢", "neutral": "⚪", "mixed": "🟡", "negative": "🔴"}


def send_digest(extraction: CallExtraction, deal_id: str) -> None:
    covered = sum(1 for _, ev in extraction.meddpicc.model_dump().items() if ev["value"])
    steps = "\n".join(f"• {s.step} — *{s.owner or 'unowned'}*"
                      + (f" (due {s.due})" if s.due else "")
                      for s in extraction.next_steps[:5]) or "• none captured"
    risks = "\n".join(f"• {r}" for r in extraction.risks[:4]) or "• none flagged"
    blocks = [
        {"type": "header", "text": {"type": "plain_text",
         "text": f"{_SENTIMENT_EMOJI.get(extraction.sentiment, '⚪')} "
                 f"{extraction.company} — {extraction.call_stage} call"}},
        {"type": "section", "text": {"type": "mrkdwn", "text":
         f"{extraction.summary}\n"
         f"*MEDDPICC coverage:* {covered}/8"
         + (f"\n*Competitors in play:* {', '.join(extraction.competitors_mentioned)}"
            if extraction.competitors_mentioned else "")}},
        {"type": "section", "text": {"type": "mrkdwn",
         "text": f"*Next steps*\n{steps}\n\n*Risks*\n{risks}"}},
        {"type": "context", "elements": [{"type": "mrkdwn",
         "text": f"deal `{deal_id}` · call-intel"}]},
    ]
    payload = {"text": f"Call digest: {extraction.company} ({extraction.sentiment})",
               "blocks": blocks}
    if config.MOCK or not config.SLACK_WEBHOOK_URL:
        log.info("mock slack digest for %s", extraction.company)
        return
    httpx.post(config.SLACK_WEBHOOK_URL, json=payload,
               timeout=config.HTTP_TIMEOUT).raise_for_status()
