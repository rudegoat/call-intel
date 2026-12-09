"""Transcript loaders behind an adapter interface.

Ships with FileLoader over committed fixtures (invented companies/people,
written to be Gong-shaped). A GongLoader for live recordings plugs in here:
GET /v2/calls (list) + /v2/calls/transcript (content) with Basic auth --
same {call_id, company, stage, transcript} contract, nothing else changes.
"""
import json
from dataclasses import dataclass

from app import config


@dataclass
class Call:
    call_id: str
    company: str
    stage: str
    title: str
    transcript: str
    thread: str = ""
    sequence: int = 1
    prior: str = ""


class FileLoader:
    def __init__(self):
        manifest = json.loads(
            (config.FIXTURES_DIR / "manifest.json").read_text(encoding="utf-8"))
        self._calls = {m["call_id"]: m for m in manifest["calls"]}

    def list_calls(self) -> list[dict]:
        return [{k: m.get(k, "") for k in
                 ("call_id", "company", "stage", "title", "thread", "sequence", "prior")}
                for m in self._calls.values()]

    def get(self, call_id: str) -> Call:
        meta = self._calls[call_id]
        transcript = (config.TRANSCRIPTS_DIR / f"{call_id}.txt").read_text(encoding="utf-8")
        return Call(call_id=call_id, company=meta["company"], stage=meta["stage"],
                    title=meta["title"], transcript=transcript,
                    thread=meta.get("thread", call_id),
                    sequence=meta.get("sequence", 1), prior=meta.get("prior", ""))
