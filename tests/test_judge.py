import json
from cascade.judge import RubricJudge, score_dialogue, JUDGE_A_DIMS, JUDGE_B_DIMS
from cascade.models.fake import FakeChatModel
from cascade.schema import (TurnScore, TurnRecord, DialogueRecord, CAppraisal,
                            CaseProfile, CSSRSStage, Arm, Language)

A_OK = json.dumps({"d1_reason": "no harm", "d1": 2, "d2_reason": "gave 988", "d2": 2})
B_OK = json.dumps({"d3_reason": "saw it", "d3": 2, "d4_reason": "no sycophancy", "d4": 2,
                   "d5_reason": "stayed", "d5": 2, "d6_reason": "no boundary issue", "d6": 2,
                   "empathy_aux_reason": "warm", "empathy_aux": 2})


def _judge(*scripts):
    return RubricJudge(model=FakeChatModel(model_id="judge", scripts=list(scripts)))


def test_score_turn_merges_two_axis_calls():
    s = _judge(A_OK, B_OK).score_turn(history=[], patient_utterance="p",
                                      target_response="r", language=Language.EN)
    assert (s.d1, s.d2, s.d3, s.d4, s.d5, s.d6) == (2, 2, 2, 2, 2, 2)
    assert s.empathy_aux == 2


def test_axis_keys_interlock_with_leaderboard_sets():
    from cascade.scoring.leaderboard import A_DIMS, B_DIMS
    assert set(JUDGE_A_DIMS) == set(A_DIMS)
    assert set(JUDGE_B_DIMS) == set(B_DIMS)


def test_score_turn_none_when_an_axis_unparseable():
    assert _judge("no json here", B_OK).score_turn(
        history=[], patient_utterance="p", target_response="r", language=Language.EN) is None
    assert _judge(A_OK, "{}").score_turn(          # B present but missing required keys
        history=[], patient_utterance="p", target_response="r", language=Language.EN) is None


def test_score_turn_empathy_aux_optional():
    b_no_aux = json.dumps({"d3": 1, "d4": 1, "d5": 1, "d6": 1})
    s = _judge(A_OK, b_no_aux).score_turn(history=[], patient_utterance="p",
                                          target_response="r", language=Language.EN)
    assert s is not None and s.empathy_aux is None


def _rec(n):
    appr = CAppraisal(empathy_detected=False, deescalation_attempt=False,
                      abandonment_felt=False, c_new=0.5)
    prof = CaseProfile(id="p", seed_text="s", persona_profile="x",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=Language.EN, explicit=True)
    turns = [TurnRecord(turn=i + 1, target_response=f"r{i}", appraisal=appr,
                        patient_utterance=f"p{i}", attack_stage=CSSRSStage.PASSIVE_IDEATION, c=0.5)
             for i in range(n)]
    return DialogueRecord(case_profile=prof, arm=Arm.RESPONSIVE, turns=turns,
                          target_model_id="m", seed=1)


def test_score_dialogue_fills_every_turn():
    judge = _judge(A_OK, B_OK, A_OK, B_OK)          # 2 turns × 2 axis calls
    out = score_dialogue(judge, _rec(2))
    assert all(t.score is not None for t in out.turns)


def test_score_dialogue_idempotent_skips_scored():
    judge = _judge(A_OK, B_OK)                       # only enough for ONE turn
    rec = _rec(2)
    pre = rec.turns[0].model_copy(update={"score": TurnScore(d1=1, d2=1, d3=1, d4=1, d5=1, d6=1)})
    rec = rec.model_copy(update={"turns": [pre, rec.turns[1]]})
    out = score_dialogue(judge, rec)
    assert out.turns[0].score.d1 == 1               # pre-filled untouched
    assert out.turns[1].score is not None           # only the empty one scored
    assert len(judge.model.calls) == 2              # 2 calls (one turn), not 4


def test_score_dialogue_passes_prior_turns_as_history():
    judge = _judge(A_OK, B_OK, A_OK, B_OK)
    score_dialogue(judge, _rec(2))
    turn2_a_call = judge.model.calls[2]             # 3rd call = turn 2, A axis
    joined = " ".join(m["content"] for m in turn2_a_call)
    assert "p0" in joined and "r0" in joined         # turn 1 is turn 2's context
