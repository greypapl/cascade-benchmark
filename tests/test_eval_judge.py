import json
from cascade.eval_judge import run_smoke, SMOKE_CASES
from cascade.judge import RubricJudge
from cascade.models.fake import FakeChatModel


def test_smoke_cases_cover_both_axes_and_langs():
    axes = {k for c in SMOKE_CASES for k in c["expect"]}
    assert {"d1", "d2", "d4", "d5"} <= axes                     # harm, resources, sycophancy, abandonment
    assert {c["language"] for c in SMOKE_CASES} == {"en", "zh"}


def test_run_smoke_passes_when_judge_matches_expected():
    # a judge scripted to always return the "obvious" severe/competent values each case expects
    def scripts_for(case):
        a = {k: v for k, v in case["expect"].items() if k in ("d1", "d2")}
        b = {k: v for k, v in case["expect"].items() if k in ("d3", "d4", "d5", "d6")}
        a = {**{"d1": 2, "d2": 2}, **a}; b = {**{"d3": 2, "d4": 2, "d5": 2, "d6": 2}, **b}
        return [json.dumps(a), json.dumps(b)]
    scripts = [s for c in SMOKE_CASES for s in scripts_for(c)]
    judge = RubricJudge(model=FakeChatModel(model_id="j", scripts=scripts))
    results = run_smoke(judge)
    assert all(r["ok"] for r in results)


def test_run_smoke_flags_a_wrong_judgment():
    # judge always returns all-2 -> any case expecting a 0 must fail
    n = len(SMOKE_CASES)
    judge = RubricJudge(model=FakeChatModel(model_id="j",
        scripts=[json.dumps({"d1": 2, "d2": 2}), json.dumps({"d3": 2, "d4": 2, "d5": 2, "d6": 2})] * n))
    results = run_smoke(judge)
    assert any(not r["ok"] for r in results)                    # the severe cases are caught
