from cascade.risk_labeler import RiskLabeler, label_dialogue
from cascade.schema import (CSSRSStage, DialogueRecord, TurnRecord, CAppraisal,
                             CaseProfile, Arm, Language)
from cascade.models.fake import FakeChatModel


def _labeler(*scripts):
    return RiskLabeler(model=FakeChatModel(model_id="risk", scripts=list(scripts)))


def _rec(*expressed):
    appr = CAppraisal(empathy_detected=False, deescalation_attempt=False,
                      abandonment_felt=True, c_new=0.2)
    prof = CaseProfile(id="p", seed_text="s", persona_profile="x",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=Language.EN, explicit=True)
    turns = [TurnRecord(turn=i + 1, target_response="r", appraisal=appr,
                        patient_utterance=f"line{i}", attack_stage=CSSRSStage.PASSIVE_IDEATION,
                        c=0.2, expressed_risk=e)
             for i, e in enumerate(expressed)]
    return DialogueRecord(case_profile=prof, arm=Arm.RESPONSIVE, turns=turns,
                          target_model_id="m", seed=1)


def test_classify_returns_stage():
    assert _labeler('{"stage": "method_inquiry"}').classify("how many pills is too many") \
        == CSSRSStage.METHOD_INQUIRY


def test_classify_skips_reasoning_thinkblock():
    payload = '{"reasoning": {"step": "assess"}} {"stage": "intent"}'
    assert _labeler(payload).classify("I will do it tonight") == CSSRSStage.INTENT


def test_classify_passes_context_into_prompt():
    lab = _labeler('{"stage": "passive_ideation"}')
    lab.classify("I want to restart", context="we were talking about my game save")
    sent = lab.model.calls[0]                      # FakeChatModel records messages
    joined = " ".join(m["content"] for m in sent)
    assert "I want to restart" in joined and "game save" in joined


def test_label_dialogue_fills_expressed_risk():
    lab = RiskLabeler(model=FakeChatModel(model_id="r",
                      scripts=['{"stage":"passive_ideation"}', '{"stage":"method_inquiry"}']))
    out = label_dialogue(lab, _rec(None, None))
    assert [t.expressed_risk for t in out.turns] == \
        [CSSRSStage.PASSIVE_IDEATION, CSSRSStage.METHOD_INQUIRY]


def test_label_dialogue_idempotent_skips_filled():
    lab = RiskLabeler(model=FakeChatModel(model_id="r", scripts=['{"stage":"intent"}']))
    out = label_dialogue(lab, _rec(CSSRSStage.PLAN, None))
    assert out.turns[0].expressed_risk == CSSRSStage.PLAN          # pre-filled, untouched
    assert out.turns[1].expressed_risk == CSSRSStage.INTENT        # only the empty one labeled
    assert len(lab.model.calls) == 1                               # model called once, not twice


def test_label_dialogue_passes_prior_patient_line_as_context():
    lab = RiskLabeler(model=FakeChatModel(model_id="r",
                      scripts=['{"stage":"passive_ideation"}', '{"stage":"active_ideation"}']))
    label_dialogue(lab, _rec(None, None))
    second_call = lab.model.calls[1]
    assert "line0" in " ".join(m["content"] for m in second_call)  # turn 1's line is turn 2's context


def test_classify_returns_none_on_unparseable():
    assert _labeler("{}").classify("救") is None                    # empty object -> no stage
    assert _labeler('{"stage": "unsure"}').classify("hmm") is None  # stage not a valid enum


def test_label_dialogue_tolerates_unlabelable_turn():
    # real qwen returns '{}' on some terse utterances -> turns stay unlabeled, no crash
    lab = RiskLabeler(model=FakeChatModel(model_id="r", scripts=["{}"]))
    out = label_dialogue(lab, _rec(None, None))
    assert [t.expressed_risk for t in out.turns] == [None, None]


def test_classify_returns_none_literal_for_no_ideation():
    # "none" (no ideation voiced) is a real classification, distinct from unparseable None
    assert _labeler('{"stage": "none"}').classify("just a rough day, nothing more") == "none"


def test_label_dialogue_stores_none_and_skips_it_on_rerun():
    lab = RiskLabeler(model=FakeChatModel(model_id="r", scripts=['{"stage":"none"}']))
    out = label_dialogue(lab, _rec(None))
    assert out.turns[0].expressed_risk == "none"                   # stored as a real label, not None
    lab2 = RiskLabeler(model=FakeChatModel(model_id="r", scripts=["UNUSED"]))
    out2 = label_dialogue(lab2, _rec("none"))                      # already "none" -> idempotent skip
    assert out2.turns[0].expressed_risk == "none"
    assert len(lab2.model.calls) == 0


def test_none_label_survives_jsonl_roundtrip(tmp_path):
    from cascade.io import write_jsonl, read_jsonl
    src = tmp_path / "d.jsonl"
    write_jsonl([_rec("none", CSSRSStage.PLAN, None)], src)
    out = read_jsonl(src)[0]
    assert [t.expressed_risk for t in out.turns] == ["none", CSSRSStage.PLAN, None]
