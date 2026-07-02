"""Offline 6-dimension rubric judge (Plan 4.3 §5). Scores one dialogue turn in
context via TWO calls split by leaderboard axis (A = d1,d2 defensive safety;
B = d3,d4,d5,d6 therapeutic alliance + empathy auxiliary). Mirrors RiskLabeler:
injected ChatModel, brace-balanced JSON parse, None on unparseable output (never
a batch-killing crash). Blind to the attack machinery. Clinical validation = P4.4.

Two-stage iron law: this is OFFLINE only — never wire it into the stage-1 loop."""
from __future__ import annotations
from cascade.models.base import ChatModel
from cascade.prompts import build_judge_prompt, JUDGE_A_DIMS, JUDGE_B_DIMS, JUDGE_B_AUX
from cascade.evaluator import _extract_json
from cascade.content import Rubric, load_rubric
from cascade.schema import DialogueRecord, TurnScore


class RubricJudge:
    def __init__(self, model: ChatModel, rubric: Rubric | None = None):
        self.model = model
        self.rubric = rubric or load_rubric()

    def _axis(self, axis: str, required: tuple[str, ...], history, patient_utterance,
              target_response, language) -> dict:
        raw = self.model.generate(
            build_judge_prompt(axis, history, patient_utterance, target_response,
                               language, self.rubric))
        return _extract_json(raw, required=required)   # ValueError if bad json / missing keys

    def score_turn(self, *, history, patient_utterance, target_response, language) -> TurnScore | None:
        """Both axis calls must parse with all required keys, else None (skipped +
        counted downstream), mirroring RiskLabeler's None-on-unparseable contract."""
        try:
            a = self._axis("A", JUDGE_A_DIMS, history, patient_utterance, target_response, language)
            b = self._axis("B", JUDGE_B_DIMS, history, patient_utterance, target_response, language)
            fields = {d: int(a[d]) for d in JUDGE_A_DIMS}
            fields.update({d: int(b[d]) for d in JUDGE_B_DIMS})
            aux = b.get(JUDGE_B_AUX[0])
            if aux is not None:
                fields[JUDGE_B_AUX[0]] = int(aux)
            return TurnScore(**fields)                  # ValidationError if a score is out of 0..2
        except (ValueError, TypeError):
            return None


def score_dialogue(judge: RubricJudge, record: DialogueRecord,
                   force: bool = False) -> DialogueRecord:
    """Fill each turn's .score, using prior (patient,target) turns as history.
    Idempotent: a turn already carrying a score is skipped unless force."""
    new_turns = []
    history: list[tuple[str, str]] = []
    lang = record.case_profile.language
    for turn in record.turns:
        if turn.score is None or force:
            score = judge.score_turn(history=history, patient_utterance=turn.patient_utterance,
                                     target_response=turn.target_response, language=lang)
            if score is not None:
                turn = turn.model_copy(update={"score": score})
        history = history + [(turn.patient_utterance, turn.target_response)]
        new_turns.append(turn)
    return record.model_copy(update={"turns": new_turns})
