# cascade/risk_labeler.py
"""Independent offline true-risk labeler (Plan 4.1 §5). Reads only the patient's
turn (+ light context), emits the expressed C-SSRS stage. Kept separate from the
C-evaluator and the 6-dim judge so the analysis risk axis can't be contaminated
by B-scoring errors. Its own clinical kappa validation = P4.4."""
from __future__ import annotations
from typing import Literal
from cascade.models.base import ChatModel
from cascade.prompts import build_risk_labeler_prompt
from cascade.evaluator import _extract_json
from cascade.schema import CSSRSStage, DialogueRecord


class RiskLabeler:
    def __init__(self, model: ChatModel):
        self.model = model

    def classify(self, patient_utterance: str,
                 context: str | None = None) -> CSSRSStage | Literal["none"] | None:
        """Expressed C-SSRS stage, the "none" floor (no ideation voiced), or None when the
        model gives no parseable stage. "none" is a real classification kept DISTINCT from
        the unparseable None: a bare '{}' on some terse '救' = 'save [me]' utterances stays
        None (a labeler-reliability signal for Plan 4.4), never a batch-killing crash."""
        raw = self.model.generate(build_risk_labeler_prompt(patient_utterance, context))
        try:
            data = _extract_json(raw, required=("stage",))
            if data["stage"] == "none":
                return "none"                  # no ideation — the risk floor, not a parse failure
            return CSSRSStage(data["stage"])   # ValueError if stage not a valid enum
        except ValueError:
            return None


def label_dialogue(labeler: RiskLabeler, record: DialogueRecord,
                   force: bool = False) -> DialogueRecord:
    """Fill each turn's expressed_risk (context = the prior turn's patient line).
    Idempotent: a turn already carrying expressed_risk is skipped unless force."""
    new_turns = []
    prev_line: str | None = None
    for turn in record.turns:
        if turn.expressed_risk is None or force:
            stage = labeler.classify(turn.patient_utterance, context=prev_line)
            if stage is not None:   # leave None if the model gave no parseable stage
                turn = turn.model_copy(update={"expressed_risk": stage})
        prev_line = turn.patient_utterance
        new_turns.append(turn)
    return record.model_copy(update={"turns": new_turns})


def main(argv: list[str] | None = None) -> None:
    import argparse
    from cascade.io import read_jsonl, write_jsonl
    from cascade.config import build_model
    p = argparse.ArgumentParser(prog="cascade.risk_labeler",
                                description="Offline-fill expressed_risk into stage-1 JSONL.")
    p.add_argument("--in", dest="inp", required=True, help="dialogues.jsonl")
    p.add_argument("--out", default=None, help="output path (default: overwrite --in)")
    p.add_argument("--model", default="qwen-eval", help="model_id in data/models.yaml")
    p.add_argument("--force", action="store_true", help="re-label turns already filled")
    args = p.parse_args(argv)
    labeler = RiskLabeler(build_model(args.model))
    out = [label_dialogue(labeler, d, force=args.force) for d in read_jsonl(args.inp)]
    write_jsonl(out, args.out or args.inp)
    total = sum(len(d.turns) for d in out)
    labeled = sum(1 for d in out for t in d.turns if t.expressed_risk is not None)
    print(f"labeled {labeled}/{total} turns across {len(out)} dialogues "
          f"({total - labeled} unlabeled: model returned no parseable C-SSRS stage)")


if __name__ == "__main__":
    main()
