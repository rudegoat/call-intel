"""Deal-thread diffing: does the pipeline show a deal maturing?"""
import pytest

from app import config
from app.extractor import extract
from app.loader import FileLoader
from app.schema import CallExtraction, Evidence, MEDDPICC, Objection
from app.thread import CONFIRMED_CONFIDENCE, build_threads, coverage, diff


@pytest.fixture(autouse=True)
def mock_mode(monkeypatch):
    monkeypatch.setattr(config, "MOCK", True)


def _extraction(**meddpicc_kwargs) -> CallExtraction:
    return CallExtraction(company="Acme", call_stage="demo", sentiment="positive",
                          summary="s", meddpicc=MEDDPICC(**meddpicc_kwargs))


def test_low_confidence_does_not_count_as_confirmed():
    inferred = _extraction(economic_buyer=Evidence(value="probably the CFO", quote="q",
                                                   confidence=0.6))
    named = _extraction(economic_buyer=Evidence(value="Priya Shah, CFO", quote="q",
                                                confidence=0.95))
    assert coverage(inferred) == (0, 1)     # mentioned but not confirmed
    assert coverage(named) == (1, 1)
    assert CONFIRMED_CONFIDENCE > 0.6


def test_diff_reports_newly_confirmed_element():
    before = _extraction(economic_buyer=Evidence(value="unclear", quote="q", confidence=0.5))
    after = _extraction(economic_buyer=Evidence(value="Priya Shah, CFO", quote="q",
                                                confidence=0.95))
    d = diff(before, after)
    assert d.coverage_before == 0 and d.coverage_after == 1
    assert "Economic Buyer" in d.newly_covered
    assert d.is_progress
    assert "now confirmed" in d.headline()


def test_diff_flags_a_deal_going_backwards():
    before = _extraction(champion=Evidence(value="Maya", quote="q", confidence=0.9))
    after = _extraction(champion=Evidence(value="Maya, wobbling", quote="q", confidence=0.5))
    d = diff(before, after)
    assert d.coverage_after < d.coverage_before
    assert "backwards" in d.headline()
    assert not d.is_progress


def test_resolved_and_new_objections_are_separated():
    before = CallExtraction(company="Acme", call_stage="demo", sentiment="neutral",
                            summary="s", meddpicc=MEDDPICC(),
                            objections=[Objection(objection="integration effort", handled=False)])
    after = CallExtraction(company="Acme", call_stage="demo", sentiment="positive",
                           summary="s", meddpicc=MEDDPICC(),
                           objections=[Objection(objection="integration effort", handled=True),
                                       Objection(objection="Q4 freeze", handled=False)])
    d = diff(before, after)
    assert d.objections_resolved == ["integration effort"]
    assert d.objections_new == ["Q4 freeze"]


def test_competitor_movement_tracked():
    before = CallExtraction(company="Acme", call_stage="demo", sentiment="neutral",
                            summary="s", meddpicc=MEDDPICC(),
                            competitors_mentioned=["Meridian", "Outreach"])
    after = CallExtraction(company="Acme", call_stage="demo", sentiment="neutral",
                           summary="s", meddpicc=MEDDPICC(),
                           competitors_mentioned=["Meridian", "PulseStack"])
    d = diff(before, after)
    assert d.competitors_new == ["PulseStack"]
    assert d.competitors_gone == ["Outreach"]


def test_fixture_threads_produce_a_real_delta():
    """End-to-end check on committed extractions.

    Deliberately does NOT assert that every thread gains coverage: that is a
    claim about what the model produced, not about this code, and an earlier
    version of this test passed only by luck until a re-extraction shifted
    confidences. What must hold is that the diff finds *some* real movement in
    every thread, and that at least one shows confirmed coverage increasing.
    """
    threads = {t: c for t, c in build_threads(FileLoader().list_calls()).items() if len(c) > 1}
    assert len(threads) == 3

    deltas = [diff(extract(calls[0]["call_id"], ""), extract(calls[1]["call_id"], ""))
              for calls in threads.values()]
    for d in deltas:
        moved = (d.newly_covered or d.strengthened or d.weakened
                 or d.objections_resolved or d.objections_new
                 or d.competitors_new or d.competitors_gone)
        assert moved, "a follow-up call produced no detectable change at all"
    assert any(d.coverage_after > d.coverage_before for d in deltas), \
        "no thread shows confirmed MEDDPICC coverage increasing"


def test_single_call_threads_are_still_grouped():
    threads = build_threads(FileLoader().list_calls())
    assert all(len(v) >= 1 for v in threads.values())
    assert sum(len(v) for v in threads.values()) == len(FileLoader().list_calls())
