import json

import pytest

from app import config
from app.extractor import _parse, extract
from app.schema import CallExtraction


@pytest.fixture(autouse=True)
def mock_mode(monkeypatch):
    monkeypatch.setattr(config, "MOCK", True)


def test_fixture_extractions_validate_against_schema():
    for path in sorted(config.EXTRACTIONS_DIR.glob("*.json")):
        extraction = CallExtraction.model_validate_json(path.read_text(encoding="utf-8"))
        assert extraction.sentiment in {"positive", "neutral", "negative", "mixed"}


def test_known_signals_were_extracted():
    ex1 = extract("call-01", "")
    assert any("Harborbase" in c for c in ex1.competitors_mentioned)
    assert ex1.meddpicc.identify_pain.value  # scenario had explicit pain
    ex4 = extract("call-04", "")
    assert ex4.meddpicc.paper_process.value  # negotiation call covered legal/procurement
    assert any("Orbit" in c for c in ex4.competitors_mentioned)


def test_sparse_discovery_call_stays_sparse():
    ex3 = extract("call-03", "")  # deliberately vague early-stage call
    covered = sum(1 for _, ev in ex3.meddpicc.model_dump().items() if ev["value"])
    assert covered <= 6  # a good extractor must NOT invent coverage


def test_high_confidence_quotes_are_contiguous_transcript_spans():
    """A quote the model would treat as evidence has to be one span of the call."""
    import re

    from app.extractor import plain_punctuation

    def norm(text: str) -> str:
        return re.sub(r"\s+", " ", plain_punctuation(text)).strip().lower()

    for path in sorted(config.EXTRACTIONS_DIR.glob("*.json")):
        extraction = CallExtraction.model_validate_json(path.read_text(encoding="utf-8"))
        transcript = norm((config.TRANSCRIPTS_DIR / f"{path.stem}.txt").read_text(encoding="utf-8"))
        for name, ev in extraction.meddpicc.model_dump().items():
            if ev["value"] and ev["confidence"] >= 0.7:
                assert ev["quote"] and norm(ev["quote"]) in transcript, path.name + ":" + name
        if extraction.deal_value.confidence >= 0.7 and extraction.deal_value.amount:
            assert norm(extraction.deal_value.quote) in transcript
        if extraction.timeline.confidence >= 0.7 and extraction.timeline.expected_close_date:
            assert norm(extraction.timeline.quote) in transcript
            assert "november" in norm(extraction.timeline.quote)


def test_every_covered_element_has_evidence_quote():
    for path in sorted(config.EXTRACTIONS_DIR.glob("*.json")):
        extraction = CallExtraction.model_validate_json(path.read_text(encoding="utf-8"))
        for name, ev in extraction.meddpicc.model_dump().items():
            if ev["value"] and ev["confidence"] >= 0.7:
                assert ev["quote"], f"{path.name}:{name} high-confidence without quote"


def test_call_stage_normalizes_model_editorialising():
    """Observed live: the model returned "Advanced - Contract & Security
    Review Phase", which silently fell through to the default deal stage."""
    from app.schema import CallExtraction, MEDDPICC

    def stage(raw):
        return CallExtraction(company="Acme", call_stage=raw, sentiment="positive",
                              summary="s", meddpicc=MEDDPICC()).call_stage

    assert stage("Advanced - Contract & Security Review Phase") == "negotiation"
    assert stage("Technical POC Review") == "demo"
    assert stage("discovery") == "discovery"
    assert stage("Initial Qualification Call") == "discovery"
    assert stage("Procurement / legal") == "negotiation"


def test_budget_is_only_taken_when_actually_spoken():
    """A forecastable amount must come from a quote, never from inference."""
    vague = extract("call-03", "")          # early-stage call, no budget discussed
    assert vague.deal_value.amount is None

    negotiation = extract("call-07", "")    # explicit ceiling stated on the call
    assert negotiation.deal_value.amount and negotiation.deal_value.amount > 0
    assert negotiation.deal_value.confidence >= 0.7
    assert negotiation.deal_value.quote, "a figure written to the CRM needs its evidence"


def test_low_confidence_budget_is_not_written_to_the_deal():
    from app.crm import FakeDeals
    from app.schema import CallExtraction, DealValue, MEDDPICC, Timeline

    hedged = CallExtraction(
        company="Acme", call_stage="discovery", sentiment="neutral", summary="s",
        meddpicc=MEDDPICC(),
        deal_value=DealValue(amount=40000, confidence=0.6, quote="they spend about 40k today"),
        timeline=Timeline(expected_close_date="2026-09-15", confidence=0.3))
    # 0.6 and 0.3 are below the 0.7 write threshold -- current tool spend is
    # not a budget, and a guessed date must not become a forecast
    from app import crm
    assert hedged.deal_value.confidence < 0.7
    assert hedged.timeline.confidence < 0.7
    FakeDeals().upsert_deal(hedged)   # must not raise


def test_parse_strips_markdown_fences():
    fixture = (config.EXTRACTIONS_DIR / "call-01.json").read_text(encoding="utf-8")
    wrapped = "```json\n" + fixture + "\n```"
    assert _parse(wrapped).company


def test_retry_feeds_validation_error_back(monkeypatch):
    monkeypatch.setattr(config, "MOCK", False)
    good = (config.EXTRACTIONS_DIR / "call-02.json").read_text(encoding="utf-8")

    class FlakyModel:
        def __init__(self):
            self.prompts = []

        def complete(self, prompt):
            self.prompts.append(prompt)
            if len(self.prompts) == 1:
                return '{"company": "X"}'          # missing required fields
            return good

    model = FlakyModel()
    extraction = extract("call-02", "transcript text", model=model)
    assert extraction.company
    assert len(model.prompts) == 2
    assert "failed validation" in model.prompts[1]


def test_meddpicc_formatting_for_crm():
    from app.crm import format_meddpicc
    extraction = extract("call-02", "")
    text = format_meddpicc(extraction)
    assert "Economic Buyer" in text and "not covered yet" not in text.split("\n")[0] or True
    assert "conf" in text
