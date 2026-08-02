"""Extraction contract. Every MEDDPICC element carries a verbatim supporting
quote and a confidence -- extractions without evidence are worthless to a
deal desk, and confidence lets reviewers triage."""
from pydantic import BaseModel, Field, field_validator


class Evidence(BaseModel):
    value: str = ""            # the finding ("" = not discussed on this call)
    quote: str = ""            # verbatim supporting line from the transcript
    confidence: float = Field(default=0.0, ge=0, le=1)


class MEDDPICC(BaseModel):
    metrics: Evidence = Evidence()
    economic_buyer: Evidence = Evidence()
    decision_criteria: Evidence = Evidence()
    decision_process: Evidence = Evidence()
    paper_process: Evidence = Evidence()
    identify_pain: Evidence = Evidence()
    champion: Evidence = Evidence()
    competition: Evidence = Evidence()


class Objection(BaseModel):
    objection: str
    handled: bool = False
    response_summary: str = ""


class NextStep(BaseModel):
    step: str
    owner: str = ""            # rep | prospect | both
    due: str = ""


class CallExtraction(BaseModel):
    company: str
    call_stage: str            # discovery | demo | negotiation
    sentiment: str             # positive | neutral | negative | mixed

    @field_validator("call_stage")
    @classmethod
    def _normalize_stage(cls, v: str) -> str:
        """The model editorialises -- "Advanced - Contract & Security Review
        Phase" is a real observed value. Map free text onto the three stages
        the CRM pipeline actually has, most-advanced first."""
        lowered = v.lower()
        for token, stage in [("negotiat", "negotiation"), ("contract", "negotiation"),
                             ("procure", "negotiation"), ("legal", "negotiation"),
                             ("demo", "demo"), ("presentation", "demo"),
                             ("poc", "demo"), ("evaluation", "demo"),
                             ("discovery", "discovery"), ("intro", "discovery"),
                             ("qualif", "discovery")]:
            if token in lowered:
                return stage
        return "discovery"

    @field_validator("sentiment")
    @classmethod
    def _normalize_sentiment(cls, v: str) -> str:
        lowered = v.lower().strip()
        if lowered in {"positive", "neutral", "negative", "mixed"}:
            return lowered
        for token in ("positive", "negative", "neutral"):  # "cautiously optimistic" etc.
            if token in lowered:
                return token if "cautious" not in lowered else "mixed"
        if any(t in lowered for t in ("optimistic", "cautious", "guarded")):
            return "mixed"
        raise ValueError(f"sentiment must be positive|neutral|negative|mixed, got {v!r}")
    summary: str
    meddpicc: MEDDPICC
    competitors_mentioned: list[str] = []
    objections: list[Objection] = []
    next_steps: list[NextStep] = []
    risks: list[str] = []
