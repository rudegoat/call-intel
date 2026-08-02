"""Deal threads: what changed between one call and the next.

A single call extraction is a snapshot. What a deal desk actually reviews is
the *trajectory* -- which MEDDPICC gaps closed since last time, which
objections got resolved, whether new competitors appeared. This module
diffs consecutive extractions in a thread and produces that delta.
"""
from dataclasses import dataclass, field

from app.schema import CallExtraction

MEDDPICC_LABELS = {
    "metrics": "Metrics", "economic_buyer": "Economic Buyer",
    "decision_criteria": "Decision Criteria", "decision_process": "Decision Process",
    "paper_process": "Paper Process", "identify_pain": "Identified Pain",
    "champion": "Champion", "competition": "Competition",
}

# An element the model merely inferred is not "covered" for deal-review
# purposes -- an economic buyer at 0.7 confidence is a guess, not a name.
# Coverage counts only elements the transcript actually confirmed.
CONFIRMED_CONFIDENCE = 0.8


@dataclass
class Delta:
    coverage_before: int = 0
    coverage_after: int = 0
    newly_covered: list[str] = field(default_factory=list)
    strengthened: list[str] = field(default_factory=list)   # confidence climbed materially
    weakened: list[str] = field(default_factory=list)
    objections_resolved: list[str] = field(default_factory=list)
    objections_new: list[str] = field(default_factory=list)
    competitors_new: list[str] = field(default_factory=list)
    competitors_gone: list[str] = field(default_factory=list)

    @property
    def is_progress(self) -> bool:
        return (self.coverage_after > self.coverage_before
                or bool(self.objections_resolved) or bool(self.strengthened))

    def headline(self) -> str:
        if self.coverage_after > self.coverage_before:
            return (f"MEDDPICC confirmed {self.coverage_before}/8 → {self.coverage_after}/8"
                    + (f"; {self.newly_covered[0]} now confirmed" if self.newly_covered else ""))
        if self.objections_resolved:
            return f"Coverage flat at {self.coverage_after}/8; {len(self.objections_resolved)} objection(s) resolved"
        if self.coverage_after < self.coverage_before:
            return f"Coverage dropped {self.coverage_before}/8 → {self.coverage_after}/8 — this call went backwards"
        return f"No movement; coverage flat at {self.coverage_after}/8"


def _mentioned(extraction: CallExtraction) -> dict[str, dict]:
    return {k: v for k, v in extraction.meddpicc.model_dump().items() if v["value"]}


def _confirmed(extraction: CallExtraction) -> dict[str, dict]:
    return {k: v for k, v in _mentioned(extraction).items()
            if v["confidence"] >= CONFIRMED_CONFIDENCE}


def coverage(extraction: CallExtraction) -> tuple[int, int]:
    """(confirmed, mentioned) out of 8."""
    return len(_confirmed(extraction)), len(_mentioned(extraction))


def _objection_key(text: str) -> str:
    """Objections are free text across calls; compare on a coarse key."""
    return " ".join(sorted(text.lower().split()))[:60]


def diff(prior: CallExtraction, current: CallExtraction) -> Delta:
    before, after = _confirmed(prior), _confirmed(current)
    delta = Delta(coverage_before=len(before), coverage_after=len(after))

    mentioned_before, mentioned_after = _mentioned(prior), _mentioned(current)
    for key, value in after.items():
        if key not in before:
            delta.newly_covered.append(MEDDPICC_LABELS.get(key, key))
    for key, value in mentioned_after.items():
        if key in before and key in after:
            if value["confidence"] - mentioned_before[key]["confidence"] >= 0.1:
                delta.strengthened.append(MEDDPICC_LABELS.get(key, key))
            elif mentioned_before[key]["confidence"] - value["confidence"] >= 0.1:
                delta.weakened.append(MEDDPICC_LABELS.get(key, key))

    prior_open = {_objection_key(o.objection): o.objection
                  for o in prior.objections if not o.handled}
    current_keys = {_objection_key(o.objection) for o in current.objections}
    current_handled = {_objection_key(o.objection) for o in current.objections if o.handled}
    for key, text in prior_open.items():
        if key in current_handled or key not in current_keys:
            delta.objections_resolved.append(text)
    prior_keys = {_objection_key(o.objection) for o in prior.objections}
    delta.objections_new = [o.objection for o in current.objections
                            if _objection_key(o.objection) not in prior_keys]

    prior_comp = {c.lower() for c in prior.competitors_mentioned}
    current_comp = {c.lower() for c in current.competitors_mentioned}
    delta.competitors_new = sorted(c for c in current.competitors_mentioned
                                   if c.lower() not in prior_comp)
    delta.competitors_gone = sorted(c for c in prior.competitors_mentioned
                                    if c.lower() not in current_comp)
    return delta


def build_threads(calls: list[dict]) -> dict[str, list[dict]]:
    """Group manifest entries into threads ordered by sequence."""
    threads: dict[str, list[dict]] = {}
    for call in calls:
        threads.setdefault(call.get("thread", call["call_id"]), []).append(call)
    for entries in threads.values():
        entries.sort(key=lambda c: c.get("sequence", 1))
    return threads
