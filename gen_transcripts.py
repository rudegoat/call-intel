"""One-time generator for the fixture transcripts (committed for provenance).

All companies, people, and products are invented. Each scenario controls
what deal signals exist so extraction quality is testable against known
ground truth.
"""
import json

import httpx

from app import config

SCENARIOS = [
    {"call_id": "call-01", "company": "BrightLoop", "stage": "discovery",
     "title": "BrightLoop discovery — RevOps pain",
     "brief": "VP RevOps Maya Torres. Clear pain: 3 disconnected tools, reps waste 6h/week. "
              "Metrics discussed ($40k/yr tool spend). No budget owner named. Competitor: Meridian CRM. "
              "Objection: integration effort, partially handled. Next: demo next Thursday, rep to send security docs."},
    {"call_id": "call-02", "company": "Quartzlane", "stage": "demo",
     "title": "Quartzlane demo — marketing automation",
     "brief": "Marketing Manager Jide Okafor plus Head of Growth. Strong champion (Jide). "
              "Economic buyer identified: CFO signs above 20k. Decision criteria: Shopify integration, time-to-launch. "
              "Competitors: PulseStack and staying with spreadsheets. Positive sentiment. Next: pilot scope doc, both parties, Friday."},
    {"call_id": "call-03", "company": "Fernworks", "stage": "discovery",
     "title": "Fernworks intro — early stage",
     "brief": "Founder Sam Whitfield. Vague call: exploring, no timeline, no budget, no metrics. "
              "Polite but noncommittal, mixed sentiment. One objection: too early. Next step only from rep side. Sparse MEDDPICC on purpose."},
    {"call_id": "call-04", "company": "Holloway Logistics", "stage": "negotiation",
     "title": "Holloway negotiation — procurement",
     "brief": "Ops Director Dana Pruitt + procurement lead. Paper process detailed: legal review 2 weeks, security questionnaire, "
              "MSA redlines. Decision process: steering committee on the 15th. Objection: price 20% over budget, unresolved -- risk. "
              "Champion Dana. Competitor: Orbit IQ used as leverage. Negative-to-mixed sentiment."},
    {"call_id": "call-05", "company": "Saffron Analytics", "stage": "demo",
     "title": "Saffron demo — data team eval",
     "brief": "Head of Data + analytics engineer. Deep technical eval: decision criteria are API limits, warehouse sync, SSO. "
              "Metrics: reporting latency from 2 days to 2 hours. Economic buyer mentioned indirectly (VP Eng owns budget). "
              "Objection about SSO on lower tier, handled. Competitor: PulseStack. Positive. Next: technical POC, prospect owns."},
    {"call_id": "call-06", "company": "Copperfield Retail", "stage": "discovery",
     "title": "Copperfield discovery — churned tool",
     "brief": "Account exec Omar Reyes churned from Meridian CRM last quarter -- pain: data loss during export. "
              "Strong urgency: board asks for pipeline visibility by quarter end (timeline = metric). No champion yet beyond Omar. "
              "Risk: burned by previous vendor, trust objection partially handled. Next: reference call with similar retailer, rep owns."},
]

PROMPT = """Write a realistic B2B SaaS sales call transcript (~700-900 words).
Format: speaker labels like "Alex Chen (AE, Vantage — fictional vendor):" and the prospect names below.
Include natural disfluencies, interruptions, small talk at the open, and a scheduling wrap-up.
All companies and people are fictional. Do not include any markdown.

Scenario (the transcript must contain these signals, expressed naturally):
Company: {company} | Stage: {stage}
{brief}"""


def main() -> None:
    manifest = {"calls": []}
    for s in SCENARIOS:
        resp = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": config.ANTHROPIC_API_KEY,
                     "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": config.MODEL, "max_tokens": 2000,
                  "messages": [{"role": "user", "content": PROMPT.format(**s)}]},
            timeout=120)
        resp.raise_for_status()
        text = resp.json()["content"][0]["text"]
        (config.TRANSCRIPTS_DIR / f"{s['call_id']}.txt").write_text(text, encoding="utf-8")
        manifest["calls"].append({k: s[k] for k in ("call_id", "company", "stage", "title")})
        print("wrote", s["call_id"], len(text), "chars")
    (config.FIXTURES_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
