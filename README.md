# call-intel

[![ci](https://github.com/rudegoat/call-intel/actions/workflows/ci.yml/badge.svg)](https://github.com/rudegoat/call-intel/actions/workflows/ci.yml)

Sales call transcripts → schema-enforced MEDDPICC extraction with verbatim evidence and confidence scores → HubSpot deal writeback (properties, associations, logged call activity) + Slack digest with what changed since the last call.

> 🌐 **Live demo:** [call-intel-mu.vercel.app](https://call-intel-mu.vercel.app) · 🎥 **Demo video:** _Loom coming soon_

## The problem

Deal intelligence dies in call recordings. Reps forget to log MEDDPICC, managers skim summaries with no evidence, and CRM opportunity fields go stale within a week. The information exists — it's spoken on every call — it just never becomes structured data.

## How it works

```mermaid
flowchart LR
    A[Call transcript\nGong-shaped loader] --> B[Claude extraction\nstrict JSON schema]
    B --> V{Pydantic\nvalidation}
    V -->|invalid| R[Retry with the\nvalidation error fed back]
    R --> B
    V -->|valid| C[MEDDPICC + competitors\n+ objections + next steps]
    C --> D[HubSpot deal upsert\ncustom props or description]
    C --> E[Slack deal digest]
```

Design decisions that matter:

- **The demo shows the source.** Each call opens to its full transcript with the extract button underneath, so you can read the conversation and then see exactly which sentence produced which field.
- **A deal, not a floating record.** Synced deals find-or-create their company, associate the known contacts, set a stage from the call stage, and log the call itself as a CRM activity — otherwise the deal has an empty timeline and reads as something someone typed rather than a deal anyone worked.
- **Deal stage only advances.** A lighter later call once reset a deal from Presentation Scheduled back to Qualified To Buy. Deals don't go backwards because one conversation covered less ground.
- **Forecastable fields need evidence.** Budget and close date are extracted with a quote and a confidence, and only written above 0.7 — current tool spend mentioned in passing is not a budget, and a guessed date must not become a forecast.
- **Eight fields, not one blob.** MEDDPICC lands as eight short per-element properties plus a numeric coverage score, so a rep can scan it and RevOps can build "every deal under 5/8 coverage". The full evidence with quotes lives in a separate detail field.

- **Evidence or it didn't happen.** Every MEDDPICC element carries a verbatim quote and a confidence score; elements not discussed stay empty. There's a test asserting the extractor keeps a deliberately vague discovery call sparse — *not inventing coverage is the hard part of LLM extraction*.
- **Schema is enforced, not hoped for.** Output is validated with Pydantic; malformed output retries with the validation error fed back (tested with a flaky fake model). Free-text drift (e.g. `"Cautiously Optimistic"` sentiment) is normalized or rejected.
- **Honest data provenance.** Transcripts are committed synthetic fixtures — invented companies, generated to contain known signals so extraction quality is testable against ground truth ([gen_transcripts.py](gen_transcripts.py)). A production `GongLoader` plugs into the same 4-field interface ([app/loader.py](app/loader.py)).
- **Graceful permission degradation.** With schema scopes, extractions land in custom deal properties; without, the bot writes a structured description block instead of failing.

## Observed metrics

| Metric | Value |
|---|---|
| Calls in the fixture corpus | 9 across 6 accounts, 3 of them multi-call threads |
| Fields written per deal | 8 MEDDPICC elements + coverage score, sentiment, competitors, risks, amount, close date |
| CRM objects touched | deal, company association, contact associations, logged call activity |
| MEDDPICC elements filled with a verbatim quote | 8/8 on substantive calls |
| Deliberately vague discovery call | stays sparse — the extractor does not invent coverage (asserted in tests) |
| Deal progression measured across a thread | BrightLoop 4/8 → 7/8 confirmed, economic buyer newly named |
| Schema-invalid model output | retried with the validation error fed back, max 3 attempts |
| Extraction cost | ~$0.01 per call on Haiku |
| Rate limiting | 10 requests/min and 200/day per caller, 429 with Retry-After |

## Quickstart (mock mode — zero keys)

```bash
git clone https://github.com/rudegoat/call-intel
cd call-intel && python -m venv .venv && . .venv/Scripts/activate
pip install -r requirements.txt
pytest -q                                  # replays committed extractions, offline
MOCK=true python -m app.runner call-01 --no-writeback
```

## Real mode

```bash
cp .env.example .env       # Anthropic + HubSpot keys
python -m app.runner       # process all calls: extract -> deal -> digest
python -m app.main         # web demo dashboard (gated by WEBHOOK_SECRET)
```

Extraction cost: ~$0.01/call on Haiku.

## License

MIT
