"""Process one call or the whole backlog: load -> extract -> writeback -> digest."""
import logging

from app.crm import get_deals_client
from app.digest import send_digest
from app.extractor import extract
from app.loader import FileLoader

log = logging.getLogger(__name__)


def process_call(call_id: str, loader=None, deals=None, writeback: bool = True) -> dict:
    loader = loader or FileLoader()
    call = loader.get(call_id)
    extraction = extract(call.call_id, call.transcript)
    deal_id, created = "", False
    if writeback:
        deals = deals or get_deals_client()
        deal_id, created = deals.upsert_deal(extraction)
        send_digest(extraction, deal_id)
    return {"call_id": call_id, "deal_id": deal_id, "deal_created": created,
            "extraction": extraction.model_dump()}


def process_all(writeback: bool = True) -> list[dict]:
    loader = FileLoader()
    deals = get_deals_client()
    return [process_call(c["call_id"], loader=loader, deals=deals,
                         writeback=writeback)
            for c in loader.list_calls()]


if __name__ == "__main__":
    import argparse, json
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("call_id", nargs="?", help="omit to process all calls")
    parser.add_argument("--no-writeback", action="store_true")
    args = parser.parse_args()
    if args.call_id:
        print(json.dumps(process_call(args.call_id,
                                      writeback=not args.no_writeback), indent=2))
    else:
        for result in process_all(writeback=not args.no_writeback):
            print(result["call_id"], "->", result["deal_id"] or "extracted")
