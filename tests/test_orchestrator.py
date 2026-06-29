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
