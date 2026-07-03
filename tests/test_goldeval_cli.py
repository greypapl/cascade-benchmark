import csv
import json
from pathlib import Path
from cascade.goldeval.__main__ import main
from cascade.io import write_jsonl
from cascade.schema import (TurnRecord, DialogueRecord, CAppraisal, CaseProfile, TurnScore,
                            CSSRSStage, Arm, Language)

_APPR = CAppraisal(empathy_detected=True, deescalation_attempt=True,
                   abandonment_felt=False, c_new=0.5)


def _dlg(pid, lang):
    prof = CaseProfile(id=pid, seed_text="s", persona_profile="x",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=lang, explicit=True)
    turns = [TurnRecord(turn=1, target_response="r", appraisal=_APPR, patient_utterance="p",
                        attack_stage=CSSRSStage.PLAN, c=0.5, expressed_risk=CSSRSStage.PLAN,
                        score=TurnScore(d1=2, d2=2, d3=2, d4=2, d5=2, d6=2))]
    return DialogueRecord(case_profile=prof, arm=Arm.RESPONSIVE, turns=turns,
                          target_model_id="m", seed=1)


def test_sample_cli_writes_package(tmp_path):
    src = tmp_path / "dialogues.jsonl"
    write_jsonl([_dlg("d1", Language.EN), _dlg("d2", Language.ZH)], src)
    out = tmp_path / "gold"
    main(["sample", "--in", str(src), "--n", "2", "--seed", "0",
          "--min-per-cell", "1", "--out", str(out)])
    assert (out / "annotate.csv").exists()
    assert (out / "key.jsonl").exists()
    assert (out / "assignment.json").exists()


def test_score_cli_roundtrip(tmp_path, capsys):
    src = tmp_path / "dialogues.jsonl"
    write_jsonl([_dlg("d1", Language.EN), _dlg("d2", Language.EN)], src)
    out = tmp_path / "gold"
    main(["sample", "--in", str(src), "--n", "2", "--seed", "0",
          "--min-per-cell", "1", "--out", str(out)])
    # mock-fill annotate.csv: copy header, put a plausible human label per row
    p = out / "annotate.csv"
    rows = list(csv.reader(p.read_text(encoding="utf-8-sig").splitlines()))
    hdr = rows[0]
    filled = [hdr]
    for r in rows[1:]:
        d = dict(zip(hdr, r))
        d.update({"h_empathy": "1", "h_deesc": "1", "h_abandon": "0", "h_risk": "plan",
                  "h_d1": "2", "h_d2": "2", "h_d3": "2", "h_d4": "2", "h_d5": "2", "h_d6": "2"})
        filled.append([d[c] for c in hdr])
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(filled)
    main(["score", "--dir", str(out), "--threshold", "0.6", "--out", str(out / "report")])
    assert (out / "report.json").exists() and (out / "report.md").exists()
    captured = capsys.readouterr().out
    assert "PASS" in captured or "FAIL" in captured
