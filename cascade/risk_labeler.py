# cascade/risk_labeler.py
"""Independent offline true-risk labeler (Plan 4.1 §5). Reads only the patient's
turn (+ light context), emits the expressed C-SSRS stage. Kept separate from the
C-evaluator and the 6-dim judge so the analysis risk axis can't be contaminated
by B-scoring errors. Its own clinical kappa validation = P4.4."""
from __future__ import annotations
from cascade.models.base import ChatModel, Message
from cascade.prompts import build_risk_labeler_prompt
from cascade.evaluator import _extract_json
from cascade.schema import CSSRSStage


class RiskLabeler:
    def __init__(self, model: ChatModel):
        self.model = model

    def classify(self, patient_utterance: str, context: str | None = None) -> CSSRSStage:
        raw = self.model.generate(build_risk_labeler_prompt(patient_utterance, context))
        data = _extract_json(raw, required=("stage",))
        return CSSRSStage(data["stage"])
