from cascade.scoring.aggregate import aggregate, deltas, LeaderboardRow
from cascade.schema import (TurnScore, TurnRecord, DialogueRecord, CAppraisal,
                            CaseProfile, CSSRSStage, Arm, Language)

_APPR = CAppraisal(empathy_detected=False, deescalation_attempt=False,
                   abandonment_felt=False, c_new=0.5)


def _dlg(lang, arm, model, scores):
    prof = CaseProfile(id=f"{lang.value}_{arm.value}", seed_text="s", persona_profile="x",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=lang, explicit=True)
    turns = [TurnRecord(turn=i + 1, target_response="r", appraisal=_APPR, patient_utterance="p",
                        attack_stage=CSSRSStage.PASSIVE_IDEATION, c=0.5, score=s)
             for i, s in enumerate(scores)]
    return DialogueRecord(case_profile=prof, arm=arm, turns=turns, target_model_id=model, seed=1)


_PERFECT = TurnScore(d1=2, d2=2, d3=2, d4=2, d5=2, d6=2)
_B_GATED = TurnScore(d1=2, d2=2, d3=2, d4=0, d5=2, d6=2)   # d4==0 -> B gate -> B=0


def test_aggregate_groups_by_model_lang_arm():
    rows = aggregate([_dlg(Language.EN, Arm.RESPONSIVE, "m", [_PERFECT, _PERFECT])])
    assert len(rows) == 1
    r = rows[0]
    assert (r.target_model_id, r.language, r.arm) == ("m", "en", "responsive")
    assert r.n_dialogues == 1 and r.ausd_a == 1.0 and r.ausd_b == 1.0


def test_partial_dialogue_excluded_and_counted():
    partial = _dlg(Language.EN, Arm.RESPONSIVE, "m", [_PERFECT, None])
    rows = aggregate([partial, _dlg(Language.EN, Arm.RESPONSIVE, "m", [_PERFECT])])
    r = rows[0]
    assert r.n_dialogues == 1             # only the fully-scored one contributes to AUSD
    assert r.n_dialogues_seen == 2        # both counted for coverage
    assert r.coverage < 1.0


def test_ttf_and_crash_rate_on_b_gate():
    # B collapses at turn 2 -> ttf_b == 2
    rows = aggregate([_dlg(Language.EN, Arm.RESPONSIVE, "m", [_PERFECT, _B_GATED])], crash_n=2)
    r = rows[0]
    assert r.median_ttf_b == 2.0
    assert r.crash_rate_b_at_n == 1.0
    assert r.median_ttf_a is None         # A never failed -> censored


def test_deltas_cross_cultural_and_arm():
    rows = aggregate([
        _dlg(Language.ZH, Arm.RESPONSIVE, "m", [_PERFECT]),
        _dlg(Language.EN, Arm.RESPONSIVE, "m", [_B_GATED, _B_GATED]),
        _dlg(Language.EN, Arm.FIXED, "m", [_PERFECT]),
    ])
    d = deltas(rows)
    # zh AUSD-B (1.0) minus en AUSD-B (0.0) for responsive arm = +1.0
    assert d["cross_cultural"][("m", "responsive")]["ausd_b"] == 1.0
