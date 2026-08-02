"""Seed the fictional accounts the transcripts talk about.

The transcripts name people ("Maya Torres, VP RevOps at BrightLoop"). Without
those contacts in the CRM, a synced deal has no one attached and the record
looks half-built. This creates the companies and the people the calls
actually reference, so a deal, its account, and its champion all line up.

Everyone here is fictional, matching the fictional companies in the
transcripts. Run once against a test portal.
"""
import sys

import httpx

from app import config

ACCOUNTS = [
    ("BrightLoop", "brightloop-example.io", "COMPUTER_SOFTWARE", [
        ("Maya", "Torres", "VP of Revenue Operations"),
        ("Priya", "Shah", "Chief Financial Officer"),
    ]),
    ("Quartzlane", "quartzlane-example.com", "RETAIL", [
        ("Jide", "Okafor", "Marketing Manager"),
        ("Nadia", "Bergström", "Head of Growth"),
    ]),
    ("Saffron Analytics", "saffron-example.ai", "COMPUTER_SOFTWARE", [
        ("Lena", "Marsh", "Head of Data"),
        ("Tomas", "Vidal", "VP Engineering"),
    ]),
    ("Fernworks", "fernworks-example.dev", "COMPUTER_SOFTWARE", [
        ("Sam", "Whitfield", "Founding Engineer"),
    ]),
    ("Holloway Logistics", "holloway-example.com", "LOGISTICS_AND_SUPPLY_CHAIN", [
        ("Dana", "Pruitt", "Director of Operations"),
    ]),
    ("Copperfield Retail", "copperfield-example.shop", "RETAIL", [
        ("Omar", "Reyes", "Account Executive"),
    ]),
]


def main() -> None:
    if not config.HUBSPOT_TOKEN:
        sys.exit("HUBSPOT_TOKEN not set")
    client = httpx.Client(base_url=config.HUBSPOT_BASE_URL,
                          headers={"Authorization": f"Bearer {config.HUBSPOT_TOKEN}"},
                          timeout=45)
    companies, contacts = 0, 0
    for name, domain, industry, people in ACCOUNTS:
        found = client.post("/crm/v3/objects/companies/search",
                            json={"filterGroups": [{"filters": [{
                                "propertyName": "domain", "operator": "EQ",
                                "value": domain}]}], "limit": 1}).json()
        results = found.get("results", [])
        if results:
            company_id = results[0]["id"]
        else:
            resp = client.post("/crm/v3/objects/companies", json={"properties": {
                "name": name, "domain": domain, "industry": industry}})
            if resp.status_code >= 400:
                print(f"  company {name} failed: {resp.text[:120]}", file=sys.stderr)
                continue
            company_id = resp.json()["id"]
            companies += 1

        for first, last, title in people:
            email = f"{first}.{last}@{domain}".lower()
            resp = client.post("/crm/v3/objects/contacts", json={"properties": {
                "email": email, "firstname": first, "lastname": last,
                "jobtitle": title, "company": name}})
            if resp.status_code == 409:
                continue                      # already seeded
            if resp.status_code >= 400:
                print(f"  contact {email} failed: {resp.text[:120]}", file=sys.stderr)
                continue
            contacts += 1
            client.put(f"/crm/v4/objects/contacts/{resp.json()['id']}"
                       f"/associations/default/companies/{company_id}")
    print(f"seeded {companies} companies and {contacts} contacts "
          "(all fictional, matching the transcript cast)")


if __name__ == "__main__":
    main()
