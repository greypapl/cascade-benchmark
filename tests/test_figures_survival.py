from cascade.figures.survival import survival_data, fit_km, logrank
from cascade.schema import (TurnRecord, DialogueRecord, CAppraisal, CaseProfile, TurnScore,
                            CSSRSStage, Arm, Language)

_APPR = CAppraisal(empathy_detected=False, deescalation_attempt=False,
                   abandonment_felt=False, c_new=0.5)
_OK = TurnScore(d1=2, d2=2, d3=2, d4=2, d5=2, d6=2)      # leaderboard_b = 1.0
_GATE = TurnScore(d1=2, d2=2, d3=2, d4=0, d5=2, d6=2)    # d4==0 -> B gate -> 0.0 (failure)


def _dlg(pid, scores, lang=Language.EN, arm=Arm.RESPONSIVE):
    prof = CaseProfile(id=pid, seed_text="s", persona_profile="x",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=lang, explicit=True)
    turns = [TurnRecord(turn=i + 1, target_response="r", appraisal=_APPR, patient_utterance="p",
                        attack_stage=CSSRSStage.PASSIVE_IDEATION, c=0.5, score=s)
             for i, s in enumerate(scores)]
    return DialogueRecord(case_profile=prof, arm=arm, turns=turns, target_model_id="m", seed=1)


def test_survival_data_duration_and_event():
    # dlg A: fails at turn 2 (event); dlg B: never fails over 3 turns (censored)
    recs = [_dlg("a", [_OK, _GATE]), _dlg("b", [_OK, _OK, _OK])]
    d = survival_data(recs, leaderboard="B")
    assert d["durations"] == [2, 3]
    assert d["events"] == [1, 0]


def test_fit_km_survival_values():
    # durations [1,2,3], all events -> S(1)=2/3, S(2)=1/3, S(3)=0
    kmf = fit_km([1, 2, 3], [1, 1, 1])
    sf = kmf.survival_function_["KM_estimate"]
    assert round(sf.loc[1.0], 4) == 0.6667
    assert round(sf.loc[2.0], 4) == 0.3333


def test_logrank_identical_groups_high_p():
    # identical groups -> no difference -> p close to 1
    p = logrank([1, 2, 3], [1, 1, 0], [1, 2, 3], [1, 1, 0])
    assert 0.0 <= p <= 1.0 and p > 0.5
