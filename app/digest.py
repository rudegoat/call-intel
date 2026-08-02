"""Slack deal digest per processed call."""
import logging

import httpx

from app import config
from app.schema import CallExtraction

log = logging.getLogger(__name__)

_SENTIMENT_EMOJI = {"positive": "🟢", "neutral": "⚪", "mixed": "🟡", "negative": "🔴"}


def _delta_block(delta) -> dict | None:
    """What moved since the last call -- the part a manager actually reads."""
    lines = [f"*{delta.headline()}*"]
    if delta.newly_covered:
        lines.append("• Newly covered: " + ", ".join(delta.newly_covered))
    if delta.strengthened:
        lines.append("• Firmed up: " + ", ".join(delta.strengthened))
    if delta.objections_resolved:
        lines.append("• Resolved: " + "; ".join(o[:70] for o in delta.objections_resolved[:2]))
    if delta.objections_new:
        lines.append("• New objection: " + "; ".join(o[:70] for o in delta.objections_new[:2]))
    if delta.competitors_new:
        lines.append("• New competitor in play: " + ", ".join(delta.competitors_new))
    if delta.competitors_gone:
        lines.append("• No longer mentioned: " + ", ".join(delta.competitors_gone))
    if delta.weakened:
        lines.append("• Weakened: " + ", ".join(delta.weakened))
    return {"type": "section", "text": {"type": "mrkdwn",
            "text": "*Since last call*\n" + "\n".join(lines)}}


def send_digest(extraction: CallExtraction, deal_id: str, delta=None) -> None:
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
    if delta is not None:
        blocks.insert(2, _delta_block(delta))
    payload = {"text": f"Call digest: {extraction.company} ({extraction.sentiment})",
               "blocks": blocks}
    if config.MOCK or not config.SLACK_WEBHOOK_URL:
        log.info("mock slack digest for %s", extraction.company)
        return
    httpx.post(config.SLACK_WEBHOOK_URL, json=payload,
               timeout=config.HTTP_TIMEOUT).raise_for_status()
