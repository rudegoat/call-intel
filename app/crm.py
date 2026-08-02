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

    def upsert_deal(self, extraction: CallExtraction) -> tuple[str, bool]:
        deal_name = f"{extraction.company} — opportunity"
        data = self._request("POST", "/crm/v3/objects/deals/search", json={
            "filterGroups": [{"filters": [{
                "propertyName": "dealname", "operator": "EQ", "value": deal_name}]}],
            "limit": 1})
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

        if results:
            deal_id = results[0]["id"]
            self._request("PATCH", f"/crm/v3/objects/deals/{deal_id}",
                          json={"properties": props})
            return deal_id, False
        created = self._request("POST", "/crm/v3/objects/deals", json={
            "properties": {**props, "pipeline": "default",
                           "dealstage": "qualifiedtobuy"}})
        return created["id"], True


class FakeDeals:
    def __init__(self):
        self.deals: dict[str, dict] = {}

    def upsert_deal(self, extraction: CallExtraction) -> tuple[str, bool]:
        name = f"{extraction.company} — opportunity"
        for did, deal in self.deals.items():
            if deal["dealname"] == name:
                deal["meddpicc"] = format_meddpicc(extraction)
                return did, False
        did = f"deal-{len(self.deals) + 1}"
        self.deals[did] = {"dealname": name,
                           "meddpicc": format_meddpicc(extraction)}
        return did, True


def get_deals_client():
    return FakeDeals() if config.MOCK else HubSpotDeals(config.HUBSPOT_TOKEN)
