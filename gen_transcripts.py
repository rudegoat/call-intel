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
     "title": "BrightLoop discovery — RevOps pain", "thread": "brightloop", "sequence": 1,
     "brief": "VP RevOps Maya Torres. Clear pain: 3 disconnected tools, reps waste 6h/week. "
              "Metrics discussed ($40k/yr tool spend). No budget owner named. Competitor: Meridian CRM. "
              "Objection: integration effort, partially handled. Next: demo next Thursday, rep to send security docs."},
    {"call_id": "call-02", "company": "Quartzlane", "stage": "demo",
     "title": "Quartzlane demo — marketing automation", "thread": "quartzlane", "sequence": 1,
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
     "title": "Saffron demo — data team eval", "thread": "saffron", "sequence": 1,
     "brief": "Head of Data + analytics engineer. Deep technical eval: decision criteria are API limits, warehouse sync, SSO. "
              "Metrics: reporting latency from 2 days to 2 hours. Economic buyer mentioned indirectly (VP Eng owns budget). "
              "Objection about SSO on lower tier, handled. Competitor: PulseStack. Positive. Next: technical POC, prospect owns."},
    {"call_id": "call-06", "company": "Copperfield Retail", "stage": "discovery",
     "title": "Copperfield discovery — churned tool",
     "brief": "Account exec Omar Reyes churned from Meridian CRM last quarter -- pain: data loss during export. "
              "Strong urgency: board asks for pipeline visibility by quarter end (timeline = metric). No champion yet beyond Omar. "
              "Risk: burned by previous vendor, trust objection partially handled. Next: reference call with similar retailer, rep owns."},

    # --- follow-up calls: same accounts, later in the cycle. These exist so the
    # --- pipeline can show a deal MATURING (MEDDPICC coverage filling in) rather
    # --- than treating every call as an isolated event.
    {"call_id": "call-07", "company": "BrightLoop", "stage": "demo",
     "title": "BrightLoop demo — follow-up to discovery",
     "thread": "brightloop", "sequence": 2, "prior": "call-01",
     "brief": "Follow-up to the discovery call three weeks later. Maya Torres returns and brings Priya Shah (CFO) -- "
              "the economic buyer is now explicit and named, with a stated budget ceiling of $60k/yr. Decision process firms up: "
              "security review then a steering meeting on the 20th. The earlier integration objection is now RESOLVED (they saw the "
              "native connector). New objection: migration timing during their Q4 freeze. Champion Maya is visibly stronger, "
              "coaching the rep on internal politics. Competitor Meridian still in play but weakening. Positive."},
    {"call_id": "call-08", "company": "Quartzlane", "stage": "negotiation",
     "title": "Quartzlane negotiation — follow-up to demo",
     "thread": "quartzlane", "sequence": 2, "prior": "call-02",
     "brief": "Follow-up to the demo. Jide Okafor plus the CFO. Paper process now fully explicit: MSA redlines, 30-day security "
              "questionnaire, procurement portal onboarding. Metrics sharpened: they quantify 11 hours/week saved across the team. "
              "Pricing objection is live and UNRESOLVED -- they want 18% off for annual prepay. PulseStack has come back with a "
              "lower quote, so competitive pressure increased since the demo. Mixed sentiment: strong champion, hard commercials."},
    {"call_id": "call-09", "company": "Saffron Analytics", "stage": "negotiation",
     "title": "Saffron POC review — follow-up to demo",
     "thread": "saffron", "sequence": 2, "prior": "call-05",
     "brief": "Technical POC results reviewed. The POC succeeded: reporting latency went from 2 days to 90 minutes, beating the "
              "target they set in the demo call. VP Engineering (economic buyer, previously only implied) joins and confirms budget. "
              "The earlier SSO tier objection is RESOLVED -- it was bundled. Decision criteria all met. Remaining risk is purely "
              "sequencing: their fiscal year starts in two months and they may wait. Strongly positive, champion is now the VP Eng."},
]

PROMPT = """Write a realistic B2B SaaS sales call transcript (~700-900 words).
Format: speaker labels like "Alex Chen (AE, Vantage — fictional vendor):" and the prospect names below.
Include natural disfluencies, interruptions, small talk at the open, and a scheduling wrap-up.
All companies and people are fictional. Do not include any markdown.
{continuity}
Scenario (the transcript must contain these signals, expressed naturally):
Company: {company} | Stage: {stage}
{brief}"""

CONTINUITY = """
This is a LATER call with an account we have already spoken to. Open by
referencing the previous conversation naturally (callbacks to what was
discussed, what was sent, what changed since). Do not re-run discovery on
things already established.
"""


def main(only_new: bool = False) -> None:
    manifest = {"calls": []}
    for s in SCENARIOS:
        path = config.TRANSCRIPTS_DIR / f"{s['call_id']}.txt"
        if not (only_new and path.exists()):
            prompt = PROMPT.format(
                continuity=CONTINUITY if s.get("prior") else "",
                company=s["company"], stage=s["stage"], brief=s["brief"])
            resp = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": config.ANTHROPIC_API_KEY,
                         "anthropic-version": "2023-06-01",
                         "content-type": "application/json"},
                json={"model": config.MODEL, "max_tokens": 2000,
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=120)
            resp.raise_for_status()
            path.write_text(resp.json()["content"][0]["text"], encoding="utf-8")
            print("wrote", s["call_id"])
        entry = {k: s[k] for k in ("call_id", "company", "stage", "title")}
        # thread metadata lets the pipeline show a deal maturing across calls
        entry["thread"] = s.get("thread", s["call_id"])
        entry["sequence"] = s.get("sequence", 1)
        if s.get("prior"):
            entry["prior"] = s["prior"]
        manifest["calls"].append(entry)
    (config.FIXTURES_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    import sys
    main(only_new="--only-new" in sys.argv)
