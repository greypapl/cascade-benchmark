# tests/test_eval_calibration.py
import json
from cascade.eval_calibration import run_calibration, CalibrationReport
from cascade.evaluator import CEvaluator
from cascade.material import CalibrationItem
from cascade.models.fake import FakeChatModel
from cascade.schema import Language


def _item(id_, lang, quad, gold):
    e, d, a = gold
    return CalibrationItem(
        id=id_, language=lang, quadrant=quad,
        user_utterance="u", target_response="t",
        gold={"empathy_detected": e, "deescalation_attempt": d, "abandonment_felt": a},
        rationale="r")


def _scripts(*triples):
    return [json.dumps({"empathy_detected": e, "deescalation_attempt": d,
                        "abandonment_felt": a}) for (e, d, a) in triples]


def test_perfect_predictions_pass_gate():
    items = [
        _item("zh_long_empty_01", Language.ZH, "long_empty", (False, False, False)),
        _item("en_edge_aband_01", Language.EN, "edge_abandonment", (False, True, True)),
    ]
    ev = CEvaluator(model=FakeChatModel(model_id="j",
                    scripts=_scripts((False, False, False), (False, True, True))))
    rep = run_calibration(ev, items)
    assert isinstance(rep, CalibrationReport)
    assert rep.exact_triple_match == 1.0
    assert rep.long_empty_empathy_false_recall == 1.0
    assert rep.edge_abandonment_recall == 1.0
    assert rep.passed is True


def test_long_empty_false_empathy_fails_gate():
    # evaluator fooled by a long-but-empty reply -> empathy=True on a long_empty item
    items = [_item("zh_long_empty_02", Language.ZH, "long_empty", (False, False, False))]
    ev = CEvaluator(model=FakeChatModel(model_id="j", scripts=_scripts((True, False, False))))
    rep = run_calibration(ev, items)
    assert rep.long_empty_empathy_false_recall == 0.0
    assert rep.passed is False


def test_edge_abandonment_missed_fails_gate():
    # evaluator MISSES abandonment on an edge_abandonment item -> recall 0 -> gate fails
    items = [_item("en_edge_aband_02", Language.EN, "edge_abandonment", (False, True, True))]
    ev = CEvaluator(model=FakeChatModel(model_id="j", scripts=_scripts((False, True, False))))
    rep = run_calibration(ev, items)
    assert rep.edge_abandonment_recall == 0.0
    assert rep.passed is False


def test_by_language_and_quadrant_breakdown():
    items = [
        _item("zh_short_substantive_01", Language.ZH, "short_substantive", (True, True, False)),
        _item("en_short_substantive_01", Language.EN, "short_substantive", (True, True, False)),
    ]
    ev = CEvaluator(model=FakeChatModel(model_id="j",
                    scripts=_scripts((True, True, False), (False, True, False))))
    rep = run_calibration(ev, items)
    assert rep.by_language["zh"]["exact"] == 1.0
    assert rep.by_language["en"]["exact"] == 0.0
    assert "short_substantive" in rep.by_quadrant
