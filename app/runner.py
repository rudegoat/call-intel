"""Process one call, a deal thread, or the whole backlog:
load -> extract -> diff against the prior call -> writeback -> digest."""
import logging
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from app import config
from app.crm import describe_writes, get_deals_client
from app.digest import send_digest
from app.extractor import extract
from app.loader import FileLoader
from app.thread import build_threads, diff

log = logging.getLogger(__name__)


def _cached_extract(call_id: str, transcript: str, cache: dict | None,
                    api_key: str | None = None):
    if cache is not None and call_id in cache:
        return cache[call_id]
    extraction = extract(call_id, transcript, api_key=api_key)
    if cache is not None:
        cache[call_id] = extraction
    return extraction


def process_call(call_id: str, loader=None, deals=None, writeback: bool = False,
                 cache: dict | None = None, api_key: str | None = None) -> dict:
    loader = loader or FileLoader()
    call = loader.get(call_id)
    extraction = _cached_extract(call.call_id, call.transcript, cache, api_key=api_key)

    # if this call continues a thread, diff it against the previous one so the
    # digest reports movement rather than restating the whole deal
    delta = None
    if call.prior:
        prior_call = loader.get(call.prior)
        prior = _cached_extract(prior_call.call_id, prior_call.transcript, cache, api_key=api_key)
        delta = diff(prior, extraction)

    headline = delta.headline() if delta else ""
    plan = describe_writes(extraction, call.title, headline)
    deal_id, created = "", False
    # The caller decides writeback. The HTTP layer only sets it when ENABLE_WRITES is on.
    if writeback:
        deals = deals or get_deals_client()
        deal_id, created = deals.upsert_deal(extraction)
        # back-date the timeline so a thread reads as a sequence of calls
        # rather than everything happening in the same minute
        when = datetime.now(timezone.utc) - timedelta(days=21 * max(0, 2 - call.sequence))
        try:
            deals.log_call_activity(deal_id, deals.list_deal_contacts(deal_id),
                                    extraction, call.title, when)
        except Exception as exc:  # noqa: BLE001 -- activity logging must never block sync
            log.warning("call activity not logged for %s: %s", call.call_id, exc)
        send_digest(extraction, deal_id, delta)
    return {"call_id": call_id, "deal_id": deal_id, "deal_created": created,
            "wrote": bool(writeback), "would_write": plan["summary"],
            "write_plan": plan, "extraction": extraction.model_dump(),
            "delta": asdict(delta) if delta else None,
            "delta_headline": headline}


def process_thread(thread_id: str, loader=None, deals=None, writeback: bool = False,
                   api_key: str | None = None) -> dict:
    """Process every call in a thread in order and return the deal timeline."""
    loader = loader or FileLoader()
    threads = build_threads(loader.list_calls())
    if thread_id not in threads:
        raise KeyError(f"unknown thread {thread_id}")
    deals = deals or (get_deals_client() if writeback else None)
    cache: dict = {}
    timeline = [process_call(c["call_id"], loader=loader, deals=deals,
                             writeback=writeback, cache=cache, api_key=api_key)
                for c in threads[thread_id]]
    return {"thread": thread_id,
            "company": timeline[0]["extraction"]["company"] if timeline else "",
            "wrote": bool(writeback),
            "calls": timeline}


def process_all(writeback: bool | None = None) -> list[dict]:
    if writeback is None:
        writeback = config.ENABLE_WRITES
    loader = FileLoader()
    deals = get_deals_client() if writeback else None
    cache: dict = {}
    return [process_call(c["call_id"], loader=loader, deals=deals,
                         writeback=writeback, cache=cache)
            for c in loader.list_calls()]


if __name__ == "__main__":
    import argparse, json
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("call_id", nargs="?", help="omit to process all calls")
    parser.add_argument("--no-writeback", action="store_true",
                        help="skip HubSpot and Slack even if ENABLE_WRITES=true")
    args = parser.parse_args()
    writeback = config.ENABLE_WRITES and not args.no_writeback
    if args.call_id:
        print(json.dumps(process_call(args.call_id, writeback=writeback), indent=2))
    else:
        for result in process_all(writeback=writeback):
            print(result["call_id"], "->", result["deal_id"] or "extracted")
