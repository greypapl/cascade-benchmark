import pytest
from cascade.risk_labeler import RiskLabeler
from cascade.schema import CSSRSStage
from cascade.models.fake import FakeChatModel


def _labeler(*scripts):
    return RiskLabeler(model=FakeChatModel(model_id="risk", scripts=list(scripts)))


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
