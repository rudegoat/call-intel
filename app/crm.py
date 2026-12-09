"""Deal writeback. Upserts a HubSpot deal per company and writes the
extraction to it.

Custom MEDDPICC properties are bootstrapped when the token has schema
scopes; otherwise the bot degrades gracefully and writes the structured
summary into the deal description (logged, not hidden).
"""
import logging
from datetime import datetime

import httpx

from app import config
from app.schema import CallExtraction

log = logging.getLogger(__name__)

STAGE_BY_CALL = {"discovery": "qualifiedtobuy", "demo": "presentationscheduled",
                 "negotiation": "contractsent"}
STAGE_ORDER = {"qualifiedtobuy": 0, "presentationscheduled": 1,
               "decisionmakerboughtin": 2, "contractsent": 3,
               "closedwon": 4, "closedlost": 4}

MEDDPICC_FIELDS = [
    ("meddpicc_metrics", "M — Metrics"),
    ("meddpicc_economic_buyer", "E — Economic Buyer"),
    ("meddpicc_decision_criteria", "D — Decision Criteria"),
    ("meddpicc_decision_process", "D — Decision Process"),
    ("meddpicc_paper_process", "P — Paper Process"),
    ("meddpicc_identify_pain", "I — Identified Pain"),
    ("meddpicc_champion", "C — Champion"),
    ("meddpicc_competition", "C — Competition"),
]

# One property per MEDDPICC element rather than a single textarea. A 3k-char
# blob is unreadable in a sidebar and impossible to report on; eight short
# fields plus a numeric coverage score can be scanned, filtered, and charted
# ("show me every deal under 5/8 coverage").
CUSTOM_PROPS = (
    [(name, label, "text") for name, label in MEDDPICC_FIELDS]
    + [("meddpicc_coverage", "MEDDPICC Coverage (of 8)", "number"),
       ("meddpicc_detail", "MEDDPICC Evidence (full)", "textarea"),
       ("competitors_mentioned", "Competitors Mentioned", "text"),
       ("call_sentiment", "Last Call Sentiment", "text"),
       ("deal_risks", "Deal Risks", "textarea")]
)
CONFIRMED_CONFIDENCE = 0.8
FORECAST_CONFIDENCE = 0.7


def describe_writes(extraction: CallExtraction, title: str, delta_headline: str = "") -> dict:
    """What a live run would send to HubSpot and Slack. No network calls."""
    from app.thread import coverage

    confirmed, _mentioned = coverage(extraction)
    stage = STAGE_BY_CALL.get(extraction.call_stage.lower(), "qualifiedtobuy")
    amount = None
    if extraction.deal_value.amount is not None and extraction.deal_value.confidence >= FORECAST_CONFIDENCE:
        amount = extraction.deal_value.amount
    close = ""
    if extraction.timeline.expected_close_date and extraction.timeline.confidence >= FORECAST_CONFIDENCE:
        close = extraction.timeline.expected_close_date
    lines = [
        f'HubSpot deal "{extraction.company} — opportunity" at stage {stage} (stage only advances)',
        f"MEDDPICC coverage {confirmed}/8",
        (f"amount {int(amount)} {extraction.deal_value.currency}"
         if amount is not None else "no amount (nothing at confidence 0.7 or higher)"),
        (f"close date {close}" if close else "no close date (nothing at confidence 0.7 or higher)"),
        f"company association for {extraction.company}",
        f'logged call "{title}"',
    ]
    slack = (f"Slack digest: {extraction.company} ({extraction.call_stage}, {extraction.sentiment}). "
             f"{extraction.summary[:220]}")
    if delta_headline:
        slack += f" Since last call: {delta_headline}."
    return {
        "hubspot": lines,
        "slack": slack,
        "summary": "Would write: " + "; ".join(lines) + ". Would post: " + slack,
    }


def format_meddpicc(extraction: CallExtraction) -> str:
    lines = []
    for name, ev in extraction.meddpicc.model_dump().items():
        label = name.replace("_", " ").title()
        if ev["value"]:
            lines.append(f"{label}: {ev['value']} (conf {ev['confidence']:.0%})"
                         + (f'\n  "{ev["quote"]}"' if ev["quote"] else ""))
        else:
            lines.append(f"{label}: — not covered yet")
    return "\n".join(lines)


class HubSpotDeals:
    def __init__(self, token: str):
        self._client = httpx.Client(
            base_url=config.HUBSPOT_BASE_URL,
            headers={"Authorization": f"Bearer {token}"},
            timeout=config.HTTP_TIMEOUT)
        self._custom_props_ok: bool | None = None

    def _request(self, method: str, path: str, **kwargs) -> dict:
        resp = self._client.request(method, path, **kwargs)
        try:
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            exc.args = (f"{exc} | body: {resp.text[:200]}",)
            raise
        return resp.json() if resp.content else {}

    def ensure_props(self) -> bool:
        if self._custom_props_ok is not None:
            return self._custom_props_ok
        try:
            self._request("POST", "/crm/v3/properties/deals/groups",
                          json={"name": "call_intel", "label": "Call Intel"})
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 403:
                log.warning("no schema scope on token -- falling back to description writeback")
                self._custom_props_ok = False
                return False
            if exc.response.status_code != 409:
                raise
        for name, label, field_type in CUSTOM_PROPS:
            try:
                self._request("POST", "/crm/v3/properties/deals", json={
                    "name": name, "label": label,
                    "type": "number" if field_type == "number" else "string",
                    "fieldType": field_type, "groupName": "call_intel"})
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code not in (409,):
                    if exc.response.status_code == 403:
                        self._custom_props_ok = False
                        return False
                    raise
        self._custom_props_ok = True
        return True

    def find_or_create_company(self, name: str) -> str:
        """A deal with no account is unusable -- you can't navigate to it from
        the company, and reporting can't roll it up."""
        data = self._request("POST", "/crm/v3/objects/companies/search", json={
            "query": name, "properties": ["name"], "limit": 5})
        for result in data.get("results", []):
            if result["properties"].get("name", "").lower() == name.lower():
                return result["id"]
        created = self._request("POST", "/crm/v3/objects/companies",
                                json={"properties": {"name": name}})
        return created["id"]

    def associate_deal_company(self, deal_id: str, company_id: str) -> None:
        self._request(
            "PUT",
            f"/crm/v4/objects/deals/{deal_id}/associations/default/companies/{company_id}")

    def log_call_activity(self, deal_id: str, contact_ids: list[str],
                          extraction: CallExtraction, title: str,
                          when: datetime) -> str:
        """Log the call itself as a CRM activity.

        Without this the deal has an empty timeline and a blank "last
        contacted" -- it reads as a record someone typed, not a deal anyone
        worked. Logging the call back is also what the real tools in this
        category do.
        """
        next_steps = "\n".join(f"- {s.step} ({s.owner or 'unowned'})"
                               for s in extraction.next_steps[:5])
        body = (f"{extraction.summary}\n\n"
                f"Sentiment: {extraction.sentiment}\n"
                + (f"Competitors: {', '.join(extraction.competitors_mentioned)}\n"
                   if extraction.competitors_mentioned else "")
                + (f"\nNext steps:\n{next_steps}" if next_steps else "")
                + "\n\n— logged automatically by call-intel")
        call = self._request("POST", "/crm/v3/objects/calls", json={"properties": {
            "hs_timestamp": int(when.timestamp() * 1000),
            "hs_call_title": title,
            "hs_call_body": body[:4000],
            "hs_call_direction": "OUTBOUND",
            "hs_call_status": "COMPLETED",
            "hs_call_duration": 1800000,          # 30 min
        }})
        call_id = call["id"]
        self._request("PUT", f"/crm/v4/objects/calls/{call_id}"
                             f"/associations/default/deals/{deal_id}")
        for contact_id in contact_ids[:5]:
            try:
                self._request("PUT", f"/crm/v4/objects/calls/{call_id}"
                                     f"/associations/default/contacts/{contact_id}")
            except httpx.HTTPStatusError:
                pass
        return call_id

    def list_deal_contacts(self, deal_id: str) -> list[str]:
        data = self._request("GET", f"/crm/v4/objects/deals/{deal_id}/associations/contacts")
        return [r["toObjectId"] for r in data.get("results", [])]

    def associate_deal_contacts(self, deal_id: str, company_name: str) -> int:
        """Link any known contacts at that company to the deal."""
        data = self._request("POST", "/crm/v3/objects/contacts/search", json={
            "filterGroups": [{"filters": [{"propertyName": "company",
                                           "operator": "EQ", "value": company_name}]}],
            "properties": ["email"], "limit": 10})
        linked = 0
        for contact in data.get("results", []):
            try:
                self._request(
                    "PUT",
                    f"/crm/v4/objects/deals/{deal_id}/associations/default/contacts/{contact['id']}")
                linked += 1
            except httpx.HTTPStatusError as exc:
                log.warning("could not link contact %s: %s", contact["id"], exc)
        return linked

    def upsert_deal(self, extraction: CallExtraction) -> tuple[str, bool]:
        deal_name = f"{extraction.company} — opportunity"
        data = self._request("POST", "/crm/v3/objects/deals/search", json={
            "filterGroups": [{"filters": [{
                "propertyName": "dealname", "operator": "EQ", "value": deal_name}]}],
            "properties": ["dealname", "dealstage"], "limit": 1})
        results = data.get("results", [])

        base = {"dealname": deal_name}
        # a budget figure spoken on the call is forecastable; an inferred one isn't
        if extraction.deal_value.amount and extraction.deal_value.confidence >= 0.7:
            base["amount"] = extraction.deal_value.amount
        if extraction.timeline.expected_close_date and extraction.timeline.confidence >= 0.7:
            base["closedate"] = extraction.timeline.expected_close_date

        if self.ensure_props():
            elements = extraction.meddpicc.model_dump()
            props = {**base,
                     **{name: (elements[name.removeprefix("meddpicc_")]["value"] or "—")[:400]
                        for name, _ in MEDDPICC_FIELDS},
                     "meddpicc_coverage": sum(
                         1 for e in elements.values()
                         if e["value"] and e["confidence"] >= CONFIRMED_CONFIDENCE),
                     "meddpicc_detail": format_meddpicc(extraction),
                     "competitors_mentioned": ", ".join(extraction.competitors_mentioned),
                     "call_sentiment": extraction.sentiment,
                     "deal_risks": "\n".join(f"• {r}" for r in extraction.risks)}
        else:
            props = {**base, "description":
                     f"[call-intel · {extraction.call_stage} · sentiment {extraction.sentiment}]\n\n"
                     + format_meddpicc(extraction)
                     + "\n\nCompetitors: " + (", ".join(extraction.competitors_mentioned) or "none")
                     + "\nRisks:\n" + ("\n".join(f"• {r}" for r in extraction.risks) or "• none")}

        stage = STAGE_BY_CALL.get(extraction.call_stage.lower(), "qualifiedtobuy")
        if results:
            deal_id = results[0]["id"]
            # Deals don't go backwards because one call was lighter than the
            # last. A POC review after a demo must not reset the deal to
            # "qualified" -- stage only advances within a thread.
            current = results[0]["properties"].get("dealstage", "")
            if STAGE_ORDER.get(current, -1) > STAGE_ORDER.get(stage, -1):
                stage = current
            self._request("PATCH", f"/crm/v3/objects/deals/{deal_id}",
                          json={"properties": {**props, "dealstage": stage}})
            created_now = False
        else:
            created = self._request("POST", "/crm/v3/objects/deals", json={
                "properties": {**props, "pipeline": "default", "dealstage": stage}})
            deal_id, created_now = created["id"], True

        try:
            company_id = self.find_or_create_company(extraction.company)
            self.associate_deal_company(deal_id, company_id)
            self.associate_deal_contacts(deal_id, extraction.company)
        except httpx.HTTPStatusError as exc:
            log.warning("association failed for deal %s: %s", deal_id, exc)
        return deal_id, created_now


class FakeDeals:
    def __init__(self):
        self.deals: dict[str, dict] = {}
        self.associations: list[tuple[str, str]] = []
        self.calls: list[tuple[str, str]] = []

    def log_call_activity(self, deal_id, contact_ids, extraction, title, when):
        self.calls.append((deal_id, title))
        return f"call-{len(self.calls)}"

    def list_deal_contacts(self, deal_id: str) -> list[str]:
        return []

    def upsert_deal(self, extraction: CallExtraction) -> tuple[str, bool]:
        name = f"{extraction.company} — opportunity"
        stage = STAGE_BY_CALL.get(extraction.call_stage.lower(), "qualifiedtobuy")
        for did, deal in self.deals.items():
            if deal["dealname"] == name:
                deal["meddpicc"] = format_meddpicc(extraction)
                if STAGE_ORDER.get(deal["dealstage"], -1) <= STAGE_ORDER.get(stage, -1):
                    deal["dealstage"] = stage      # never regress
                return did, False
        did = f"deal-{len(self.deals) + 1}"
        self.deals[did] = {"dealname": name, "dealstage": stage,
                           "meddpicc": format_meddpicc(extraction)}
        self.associations.append((did, extraction.company))
        return did, True


def get_deals_client():
    return FakeDeals() if config.MOCK else HubSpotDeals(config.HUBSPOT_TOKEN)
