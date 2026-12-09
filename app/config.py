import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = ROOT / "fixtures"
TRANSCRIPTS_DIR = FIXTURES_DIR / "transcripts"
EXTRACTIONS_DIR = FIXTURES_DIR / "extractions"

MOCK = os.getenv("MOCK", "false").strip().lower() in {"1", "true", "yes"}
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
MODEL = os.getenv("MODEL", "claude-haiku-4-5-20251001")
HUBSPOT_TOKEN = os.getenv("HUBSPOT_TOKEN", "")
SLACK_WEBHOOK_URL = os.getenv("SLACK_WEBHOOK_URL", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
# Swagger, ReDoc, and openapi.json stay off unless this is set.
ENABLE_API_DOCS = os.getenv("ENABLE_API_DOCS", "").strip().lower() in {"1", "true", "yes"}
# HubSpot creates/updates and Slack posts stay off unless this is set.
ENABLE_WRITES = os.getenv("ENABLE_WRITES", "").strip().lower() in {"1", "true", "yes"}
HUBSPOT_BASE_URL = os.getenv("HUBSPOT_BASE_URL", "https://api.hubapi.com")
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "60"))


def _bounded_int(name: str, default: int, lo: int, hi: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        value = default
    return max(lo, min(value, hi))


# Hard ceiling so a stray env value cannot request a huge completion.
MAX_OUTPUT_TOKENS = _bounded_int("MAX_OUTPUT_TOKENS", 2500, 256, 4096)
MAX_TRANSCRIPT_CHARS = _bounded_int("MAX_TRANSCRIPT_CHARS", 20000, 1000, 100000)
