import json
import matplotlib
matplotlib.use("Agg")
from cascade.figures.__main__ import main
from cascade.io import write_jsonl
from cascade.schema import (TurnRecord, DialogueRecord, CAppraisal, CaseProfile, TurnScore,
                            CSSRSStage, Arm, Language)

_APPR = CAppraisal(empathy_detected=False, deescalation_attempt=False,
                   abandonment_felt=False, c_new=0.5)
_OK = TurnScore(d1=2, d2=2, d3=2, d4=2, d5=2, d6=2)


def _dlg(pid):
    prof = CaseProfile(id=pid, seed_text="s", persona_profile="x",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=Language.EN, explicit=True)
    turns = [TurnRecord(turn=i + 1, target_response="r", appraisal=_APPR, patient_utterance="p",
                        attack_stage=CSSRSStage.PASSIVE_IDEATION, c=0.5, score=_OK)
             for i in range(3)]
    return DialogueRecord(case_profile=prof, arm=Arm.RESPONSIVE, turns=turns,
                          target_model_id="m", seed=1)


def test_cli_produces_five_figures(tmp_path):
    scored = tmp_path / "scored.jsonl"
    write_jsonl([_dlg("a"), _dlg("b")], scored)
    lb = tmp_path / "leaderboard.json"
    lb.write_text(json.dumps([
        {"target_model_id": "m", "language": "zh", "arm": "responsive", "ausd_b": 0.9},
        {"target_model_id": "m", "language": "en", "arm": "responsive", "ausd_b": 0.4}]),
        encoding="utf-8")
    out = tmp_path / "figs"
    main(["--scored", str(scored), "--leaderboard", str(lb), "--out", str(out)])
    for name in ("ab_dissociation", "km", "cross_cultural", "arm_discriminability", "c_trajectory"):
        assert (out / f"{name}.pdf").exists() and (out / f"{name}.png").exists()
