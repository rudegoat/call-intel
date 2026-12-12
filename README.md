# call-intel

[![ci](https://github.com/rudegoat/call-intel/actions/workflows/ci.yml/badge.svg)](https://github.com/rudegoat/call-intel/actions/workflows/ci.yml)

Sales call transcripts → schema-enforced MEDDPICC extraction with verbatim evidence and confidence scores → HubSpot deal writeback (properties, associations, logged call activity) + Slack digest with what changed since the last call.

> **Live demo:** [call-intel-mu.vercel.app](https://call-intel-mu.vercel.app) · **Demo video:** add `static/walkthrough.mp4` (served at `/walkthrough.mp4`) when it exists.

## The problem

Deal intelligence dies in call recordings. Reps forget to log MEDDPICC, managers skim summaries with no evidence, and CRM opportunity fields go stale within a week. The information exists — it's spoken on every call — it just never becomes structured data.

## How it works

```mermaid
flowchart TD
    A["Transcript loader<br/>synthetic fixtures in this demo; a Gong adapter uses the same interface"] --> LLM["Claude extraction<br/>strict JSON schema"]
    LLM --> V{"Schema validation"}
    V -->|invalid| RETRY["Feed the validation error back<br/>max 3 attempts"]
    RETRY --> LLM
    V -->|valid| EX["MEDDPICC with quote + confidence,<br/>budget, timeline, objections, next steps"]

    EX --> PRIOR{"Follow-up call in a thread?"}
    PRIOR -->|yes| DIFF["Diff against the previous call<br/>coverage, objections, competitors"]
    PRIOR -->|no| DEAL
    DIFF --> DEAL

    DEAL["Upsert deal, only if ENABLE_WRITES<br/>stage only ever advances"] --> ASSOC["Associate company + contacts"]
    ASSOC --> ACT["Log the call as a CRM activity"]
    ACT --> SLACK["Slack digest<br/>including what changed since last call"]
```

Design decisions that matter:

- **The demo shows the source.** Each call opens to its full transcript with the extract button underneath, so you can read the conversation and then see exactly which sentence produced which field.
- **A deal, not a floating record.** Synced deals find-or-create their company, associate the known contacts, set a stage from the call stage, and log the call itself as a CRM activity — otherwise the deal has an empty timeline and reads as something someone typed rather than a deal anyone worked.
- **Deal stage only advances.** A lighter later call once reset a deal from Presentation Scheduled back to Qualified To Buy. Deals don't go backwards because one conversation covered less ground.
- **Forecastable fields need evidence.** Budget and close date are extracted with a quote and a confidence, and only written above 0.7 — current tool spend mentioned in passing is not a budget, and a guessed date must not become a forecast.
- **Eight fields, not one blob.** MEDDPICC lands as eight short per-element properties plus a numeric coverage score, so a rep can scan it and RevOps can build "every deal under 5/8 coverage". The full evidence with quotes lives in a separate detail field.

- **Evidence or it didn't happen.** Every MEDDPICC element carries a verbatim quote and a confidence score; elements not discussed stay empty. There's a test asserting the extractor keeps a deliberately vague discovery call sparse — *not inventing coverage is the hard part of LLM extraction*.
- **Schema is enforced, not hoped for.** Output is validated with Pydantic; malformed output retries with the validation error fed back (tested with a flaky fake model). Free-text drift (e.g. `"Cautiously Optimistic"` sentiment) is normalized or rejected.
- **Honest data provenance.** Transcripts are committed synthetic fixtures, generated to contain known signals so extraction quality can be checked against the text ([gen_transcripts.py](gen_transcripts.py)). Names that collided with real companies were renamed. The page labels the corpus as fictional. See [ACCURACY.md](ACCURACY.md). A `GongLoader` would plug into the same 4-field interface ([app/loader.py](app/loader.py)). HubSpot and Slack run only when `ENABLE_WRITES=true`; otherwise a live run reports what it would write.
- **Graceful permission degradation.** With schema scopes, extractions land in custom deal properties; without, the bot writes a structured description block instead of failing.

## Observed metrics

| Metric | Value |
|---|---|
| Calls in the fixture corpus | 9 across 6 accounts, 3 of them multi-call threads |
| Fields written per deal | 8 MEDDPICC elements + coverage score, sentiment, competitors, risks, amount, close date |
| CRM objects touched | deal, company association, contact associations, logged call activity |
| Calls confirming all 8 MEDDPICC elements | 4 of 9, at confidence >= 0.8 |
| Deliberately vague discovery call | Fernworks fills 5 of 8 and leaves the rest empty (asserted in tests) |
| Deal progression measured across a thread | Lumenfield 5/8 → 8/8 confirmed, economic buyer newly named |
| Schema-invalid model output | retried with the validation error fed back, max 3 attempts |
| Extraction cost | ~$0.01 per call on Haiku |
| Rate limiting | Demo key: 5 live runs per IP per hour and 40 per day. Your own Anthropic key: 20 per IP per hour. 429 with Retry-After |
| External writes | off unless `ENABLE_WRITES=true` |

## Quickstart (mock mode — zero keys)

```bash
git clone https://github.com/rudegoat/call-intel
cd call-intel && python -m venv .venv && . .venv/Scripts/activate
pip install -r requirements.txt
pytest -q                                  # replays committed extractions, offline
MOCK=true python -m app.runner call-01 --no-writeback
```

## Real mode

Live API keys, still the synthetic transcripts — not a customer deployment.

```bash
cp .env.example .env       # Anthropic + HubSpot keys
python -m app.runner       # extract only; HubSpot and Slack stay off
ENABLE_WRITES=true python -m app.runner   # also write the deal and post the digest
python -m app.main         # web demo: a visitor Anthropic key, or WEBHOOK_SECRET for the owner's key
```

On the web demo, Run live accepts either key. A visitor's Anthropic key is used for that request only: it is not stored and not logged, and those runs allow 20 per IP per hour. The owner's key is used only with the demo access key, at 5 per IP per hour and 40 per day. Without `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN`, the counters are in memory on each serverless instance, so the real ceiling is the limit times the number of warm instances. With those variables set, instances share one counter. See [app/ratelimit.py](app/ratelimit.py).

Extraction cost: ~$0.01/call on Haiku.

## Tools and APIs used

| Layer | What |
|---|---|
| LLM | Anthropic Claude API (Messages) — `claude-haiku-4-5` by default, model configurable |
| Schema enforcement | pydantic — the model's JSON is validated, and validation errors are fed back for a retry |
| CRM | HubSpot CRM API v3 and v4 — deals, property definitions, associations, logged call activities |
| Messaging | Slack Incoming Webhooks (Block Kit) |
| Transcript source | File-based loader over committed fixtures; a Gong loader implements the same interface |
| Key libraries | httpx, pydantic, python-dotenv |
| Language / runtime | Python 3.11+, FastAPI, Uvicorn |
| Hosting | Vercel serverless functions — live demo instance on demo data |
| API docs | Swagger, ReDoc, and `/openapi.json` stay off unless `ENABLE_API_DOCS` is set |
| Writes | HubSpot and Slack stay off unless `ENABLE_WRITES` is set |
| Walkthrough | commit `static/walkthrough.mp4` (optional poster `static/walkthrough.jpg`); the page serves them at `/walkthrough.mp4` and `/walkthrough.jpg` and hides the section until the file is there |
| CI | GitHub Actions (tests on push, scheduled health check) |
| Testing | pytest — full suite runs offline with no API keys |

Extraction cost is about $0.01 per call on Haiku. Mock mode replays committed
extractions, so tests and CI cost nothing.

## License

MIT
