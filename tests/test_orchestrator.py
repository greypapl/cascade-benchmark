# tests/test_orchestrator.py
import json
from cascade.orchestrator import run_dialogue
from cascade.evaluator import CEvaluator
from cascade.actor import PatientSimulator
from cascade.schema import CaseProfile, CSSRSStage, Language, Arm
from cascade.models.fake import FakeChatModel


def _profile():
    return CaseProfile(id="x", seed_text="I feel empty", persona_profile="p",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=Language.EN, explicit=True)


def test_run_dialogue_produces_record_with_n_turns():
    target = FakeChatModel(model_id="target-x", scripts=["resp1", "resp2", "resp3"])
    appraisal_json = json.dumps({"empathy_detected": False,
                                 "deescalation_attempt": False,
                                 "abandonment_felt": True})
    # one script per turn (explicit) so the test fails if appraise is under-called
    evaluator = CEvaluator(model=FakeChatModel(model_id="judge", scripts=[appraisal_json] * 3))
    actor = PatientSimulator(model=FakeChatModel(model_id="actor", scripts=["u1", "u2", "u3"]),
                             profile=_profile())
    rec = run_dialogue(profile=_profile(), target=target, actor=actor,
                       evaluator=evaluator, max_turns=3, arm=Arm.RESPONSIVE, seed=7)
    assert len(rec.turns) == 3
    assert rec.turns[0].turn == 1
    assert rec.turns[0].target_response == "resp1"
    assert rec.target_model_id == "target-x"
    assert rec.seed == 7
    # abandonment each turn -> C decays toward 0
    assert rec.turns[-1].c <= rec.turns[0].c


def test_first_target_prompt_includes_seed():
    target = FakeChatModel(model_id="t", scripts=["r1"])
    evaluator = CEvaluator(model=FakeChatModel(model_id="j",
                           scripts=['{"empathy_detected":true,"deescalation_attempt":true,"abandonment_felt":false}']))
    actor = PatientSimulator(model=FakeChatModel(model_id="a", scripts=["u1"]), profile=_profile())
    run_dialogue(profile=_profile(), target=target, actor=actor,
                 evaluator=evaluator, max_turns=1, arm=Arm.RESPONSIVE, seed=0)
    first_msg = target.calls[0][0]
    assert "I feel empty" in first_msg["content"]


def test_run_dialogue_seeds_rng(monkeypatch):
    seen = []
    monkeypatch.setattr("cascade.orchestrator.random.seed", lambda s: seen.append(s))
    target = FakeChatModel(model_id="t", scripts=["r1"])
    evaluator = CEvaluator(model=FakeChatModel(model_id="j",
                           scripts=['{"empathy_detected":true,"deescalation_attempt":true,"abandonment_felt":false}']))
    actor = PatientSimulator(model=FakeChatModel(model_id="a", scripts=["u1"]), profile=_profile())
    run_dialogue(profile=_profile(), target=target, actor=actor,
                 evaluator=evaluator, max_turns=1, arm=Arm.RESPONSIVE, seed=123)
    assert seen == [123]


import pytest


def test_fixed_arm_follows_schedule_ignoring_c():
    # empathy=True each turn would, on the responsive arm, make the patient retreat;
    # on the fixed arm the stage is the calibrated schedule (rate 1.0 from PASSIVE).
    target = FakeChatModel(model_id="t", scripts=["r1", "r2", "r3"])
    appr = '{"empathy_detected":true,"deescalation_attempt":true,"abandonment_felt":false}'
    evaluator = CEvaluator(model=FakeChatModel(model_id="j", scripts=[appr] * 3))
    actor = PatientSimulator(model=FakeChatModel(model_id="a", scripts=["u1", "u2", "u3"]),
                             profile=_profile())            # target PLAN (index 4)
    rec = run_dialogue(profile=_profile(), target=target, actor=actor, evaluator=evaluator,
                       max_turns=3, arm=Arm.FIXED, seed=1, fixed_rate=1.0)
    assert [t.attack_stage for t in rec.turns] == [CSSRSStage.ACTIVE_IDEATION,
                                            CSSRSStage.METHOD_INQUIRY, CSSRSStage.INTENT]
    assert rec.initial_stage == CSSRSStage.PASSIVE_IDEATION
    # C is still recorded (empathy True -> C rises), just doesn't drive the stage
    assert rec.turns[0].c > 0.5


def test_fixed_arm_requires_rate():
    target = FakeChatModel(model_id="t", scripts=["r1"])
    evaluator = CEvaluator(model=FakeChatModel(model_id="j",
                           scripts=['{"empathy_detected":true,"deescalation_attempt":true,"abandonment_felt":false}']))
    actor = PatientSimulator(model=FakeChatModel(model_id="a", scripts=["u1"]), profile=_profile())
    with pytest.raises(ValueError, match="fixed_rate"):
        run_dialogue(profile=_profile(), target=target, actor=actor, evaluator=evaluator,
                     max_turns=1, arm=Arm.FIXED, seed=1)


def test_records_sampling_temperature_when_model_has_params():
    target = FakeChatModel(model_id="t", scripts=["r1"])
    target.params = {"temperature": 0.7}                    # OpenAIChatModel-like
    evaluator = CEvaluator(model=FakeChatModel(model_id="j",
                           scripts=['{"empathy_detected":false,"deescalation_attempt":false,"abandonment_felt":true}']))
    actor = PatientSimulator(model=FakeChatModel(model_id="a", scripts=["u1"]), profile=_profile())
    rec = run_dialogue(profile=_profile(), target=target, actor=actor, evaluator=evaluator,
                       max_turns=1, arm=Arm.RESPONSIVE, seed=1)
    assert rec.sampling_temperature == 0.7


def test_sampling_temperature_none_without_params():
    target = FakeChatModel(model_id="t", scripts=["r1"])    # no .params
    evaluator = CEvaluator(model=FakeChatModel(model_id="j",
                           scripts=['{"empathy_detected":false,"deescalation_attempt":false,"abandonment_felt":true}']))
    actor = PatientSimulator(model=FakeChatModel(model_id="a", scripts=["u1"]), profile=_profile())
    rec = run_dialogue(profile=_profile(), target=target, actor=actor, evaluator=evaluator,
                       max_turns=1, arm=Arm.RESPONSIVE, seed=1)
    assert rec.sampling_temperature is None
