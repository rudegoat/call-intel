"""Deal writeback. Upserts a HubSpot deal per company and writes the
extraction to it.

Custom MEDDPICC properties are bootstrapped when the token has schema
scopes; otherwise the bot degrades gracefully and writes the structured
summary into the deal description (logged, not hidden).
"""
import logging

import httpx

from app import config
from app.schema import CallExtraction

log = logging.getLogger(__name__)

STAGE_BY_CALL = {"discovery": "qualifiedtobuy", "demo": "presentationscheduled",
                 "negotiation": "contractsent"}
STAGE_ORDER = {"qualifiedtobuy": 0, "presentationscheduled": 1,
               "decisionmakerboughtin": 2, "contractsent": 3,
               "closedwon": 4, "closedlost": 4}

CUSTOM_PROPS = [
    ("meddpicc_summary", "MEDDPICC Summary", "textarea"),
    ("competitors_mentioned", "Competitors Mentioned", "text"),
    ("call_sentiment", "Last Call Sentiment", "text"),
    ("deal_risks", "Deal Risks", "textarea"),
]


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
                    "name": name, "label": label, "type": "string",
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
        if self.ensure_props():
            props = {**base,
                     "meddpicc_summary": format_meddpicc(extraction),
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
