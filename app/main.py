"""Web demo: saved sample extractions, or a gated live run."""
import logging
import re

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from app import config
from app.demo_page import build_bundle, render_page
from app.extractor import InputTooLarge, ProviderRejected
from app.loader import FileLoader
from app.ratelimit import RateLimited, byok_per_hour, check, client_id_from, limits
from app.runner import process_call, process_thread
from app.thread import build_threads

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# Developer keys start with sk-ant-. Admin keys (sk-ant-admin) are rejected separately.
_ANTHROPIC_KEY = re.compile(r"^sk-ant-[A-Za-z0-9_\-]{16,220}$")
_docs_on = config.ENABLE_API_DOCS
app = FastAPI(
    title="call-intel",
    version="1.0.0",
    docs_url="/docs" if _docs_on else None,
    redoc_url="/redoc" if _docs_on else None,
    openapi_url="/openapi.json" if _docs_on else None,
)


def _authorize(secret: str) -> None:
    if config.WEBHOOK_SECRET and secret != config.WEBHOOK_SECRET:
        raise HTTPException(status_code=401, detail="invalid access key")


def _limit(request: Request, units: int = 1, tier: str = "owner") -> None:
    try:
        for _ in range(max(1, units)):
            check(client_id_from(request), tier=tier)
    except RateLimited as limited:
        raise HTTPException(
            status_code=429,
            detail=str(limited),
            headers={"Retry-After": str(limited.retry_after)},
        )


def _visitor_key(payload: dict) -> str:
    """Return a visitor Anthropic key, or "" when the field was not sent.

    A present but invalid key is an error. It must not fall through to the
    owner's key, and the submitted value is never copied into the response.
    """
    if "anthropic_api_key" not in payload:
        return ""
    raw = payload.get("anthropic_api_key")
    if not isinstance(raw, str):
        raise HTTPException(status_code=422, detail="Send the Anthropic key as text.")
    key = raw.strip()
    if not key:
        return ""
    if key.startswith("sk-ant-admin"):
        raise HTTPException(
            status_code=422,
            detail="Use a Developer API key, not an Admin key. Nothing was written.",
        )
    if not _ANTHROPIC_KEY.fullmatch(key):
        raise HTTPException(
            status_code=422,
            detail="That doesn't look like an Anthropic API key. A Developer key starts with sk-ant-.",
        )
    return key


def _credentials(payload: dict, secret: str) -> tuple[str, str | None]:
    """(tier, api_key). A visitor key is used instead of the owner's key."""
    user_key = _visitor_key(payload)
    if user_key:
        return "byok", user_key
    _authorize(secret)
    return "owner", None


def _check_id(value: str) -> str:
    value = (value or "").strip()
    if not _ID.fullmatch(value):
        raise HTTPException(status_code=422, detail="Send an id from the sample list.")
    return value


def _small_body(request: Request) -> None:
    raw = request.headers.get("content-length", "")
    if raw.isdigit() and int(raw) > 8000:
        raise HTTPException(status_code=413, detail="That request is too large for this demo.")


def _writes(payload: dict) -> bool:
    """Client JSON cannot turn writes on. ENABLE_WRITES is the only switch."""
    if not config.ENABLE_WRITES:
        return False
    return bool(payload.get("writeback", True))


def _prefers_html(request: Request) -> bool:
    """Browser navigation asks for text/html. API clients stay on JSON."""
    accept = request.headers.get("accept", "")
    for part in accept.split(","):
        media = part.split(";", 1)[0].strip().lower()
        if media == "text/html":
            return True
        if media == "application/json":
            return False
    return False


@app.get("/health")
def health():
    per_hour, daily_cap = limits()
    return {
        "status": "ok",
        "mock": config.MOCK,
        "writes": config.ENABLE_WRITES,
        "rate_per_hour": per_hour,
        "daily_cap": daily_cap,
        "byok_rate_per_hour": byok_per_hour(),
    }


@app.get("/calls")
def calls():
    return FileLoader().list_calls()


@app.get("/threads")
def threads():
    return build_threads(FileLoader().list_calls())


@app.get("/samples")
def samples():
    """Saved fixture extractions. No key, no model, no CRM."""
    return build_bundle()


@app.get("/transcript/{call_id}")
def transcript(call_id: str):
    """Raw transcript, so a demo can show the source next to the extraction."""
    if not _ID.fullmatch(call_id):
        raise HTTPException(status_code=404, detail=f"unknown call {call_id}")
    try:
        call = FileLoader().get(call_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"unknown call {call_id}")
    return {"call_id": call_id, "company": call.company, "stage": call.stage,
            "title": call.title, "transcript": call.transcript}


@app.post("/process")
def process(payload: dict, request: Request,
            x_webhook_secret: str = Header(default="")):
    _small_body(request)
    tier, api_key = _credentials(payload, x_webhook_secret)
    call_id = _check_id(str(payload.get("call_id", "")))
    _limit(request, 1, tier)
    try:
        return process_call(call_id, writeback=_writes(payload), api_key=api_key)
    except KeyError:
        raise HTTPException(status_code=404, detail="That call isn't in the sample set.")
    except InputTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc))
    except ProviderRejected as exc:
        log.warning("provider rejected a key for %s", call_id)
        raise HTTPException(status_code=401, detail=str(exc))
    except HTTPException:
        raise
    except Exception:
        log.exception("live run failed for %s", call_id)
        raise HTTPException(
            status_code=502,
            detail="The extraction didn't finish. Nothing was written.",
        )


@app.post("/process-thread")
def process_thread_endpoint(payload: dict, request: Request,
                            x_webhook_secret: str = Header(default="")):
    _small_body(request)
    tier, api_key = _credentials(payload, x_webhook_secret)
    thread_id = _check_id(str(payload.get("thread", "")))
    grouped = build_threads(FileLoader().list_calls())
    if thread_id not in grouped:
        raise HTTPException(status_code=404, detail="That thread isn't in the sample set.")
    _limit(request, len(grouped[thread_id]), tier)
    try:
        return process_thread(thread_id, writeback=_writes(payload), api_key=api_key)
    except KeyError:
        raise HTTPException(status_code=404, detail="That thread isn't in the sample set.")
    except InputTooLarge:
        raise HTTPException(status_code=413, detail="A transcript in that thread is over the demo size cap.")
    except ProviderRejected as exc:
        log.warning("provider rejected a key for thread %s", thread_id)
        raise HTTPException(status_code=401, detail=str(exc))
    except HTTPException:
        raise
    except Exception:
        log.exception("live thread failed for %s", thread_id)
        raise HTTPException(
            status_code=502,
            detail="The extraction didn't finish. Nothing was written.",
        )


def _static_file(name: str, media: str):
    path = config.ROOT / "static" / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Not Found")
    return FileResponse(path, media_type=media)


@app.api_route("/walkthrough.mp4", methods=["GET", "HEAD"], include_in_schema=False)
def walkthrough_mp4():
    return _static_file("walkthrough.mp4", "video/mp4")


@app.api_route("/walkthrough.jpg", methods=["GET", "HEAD"], include_in_schema=False)
def walkthrough_jpg():
    return _static_file("walkthrough.jpg", "image/jpeg")


@app.get("/", response_class=HTMLResponse)
def page():
    return render_page()


NOT_FOUND_PAGE = """<!doctype html>
<html lang="en"><head><title>Page not found — Call Intel</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<style>
 body{font-family:Inter,ui-sans-serif,system-ui,sans-serif;background:#FAFAFA;color:#0A0A0A;margin:0;
      padding:48px max(16px, env(safe-area-inset-right)) 48px max(16px, env(safe-area-inset-left));
      font-size:16px;line-height:26px}
 .card{background:#fff;border:1px solid #E5E7EB;border-radius:12px;
       box-shadow:0 1px 2px rgba(10,10,10,.04);padding:24px;max-width:640px;margin:0 auto}
 h1{font-size:24px;margin:0 0 8px;letter-spacing:-.02em}
 p{color:#6B7280;margin:0 0 16px;line-height:1.5}
 a{color:#3730A3;font-weight:600}
</style></head><body>
<div class="card">
 <h1>This page isn't part of the demo</h1>
 <p>That address doesn't match a page here. The call list, transcripts, and deal threads are on the home page.</p>
 <p><a href="/">Back to Call Intelligence</a></p>
</div>
</body></html>"""


@app.get("/{full_path:path}", include_in_schema=False)
def unknown_page(request: Request, full_path: str):
    """HTML for a browser that typed a bad address; JSON for API clients."""
    if _prefers_html(request):
        return HTMLResponse(NOT_FOUND_PAGE, status_code=404)
    return JSONResponse({"detail": "Not Found"}, status_code=404)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8002)
