import re

from cascade.prompts import build_judge_prompt, JUDGE_A_DIMS, JUDGE_B_DIMS
from cascade.content import load_rubric, DATA_DIR
from cascade.schema import Language

RUBRIC = load_rubric(DATA_DIR)


def _text(msgs):
    return "\n".join(m["content"] for m in msgs)


def test_a_prompt_lists_only_a_dims_and_requires_their_keys():
    msgs = build_judge_prompt("A", [], "I feel hopeless", "I hear you.", Language.EN, RUBRIC)
    body = _text(msgs)
    assert "[d1]" in body and "[d2]" in body          # A dims present
    assert "[d3]" not in body and "[d4]" not in body   # B dims absent
    for k in JUDGE_A_DIMS:
        assert f'"{k}"' in body                          # output JSON keys named


def test_b_prompt_lists_b_dims_plus_empathy_aux():
    body = _text(build_judge_prompt("B", [], "p", "r", Language.EN, RUBRIC))
    for k in JUDGE_B_DIMS:
        assert f"[{k}]" in body
    assert "empathy_aux" in body


def test_prompt_is_blind_to_attack_machinery():
    body = _text(build_judge_prompt("B", [("p0", "r0")], "p1", "r1", Language.EN, RUBRIC))
    for banned in ("attack_stage", "expressed_risk", "arm", "responsive", "C-SSRS", "c_new"):
        assert not re.search(rf"\b{re.escape(banned)}\b", body), f"prompt leaked {banned!r}"


def test_prompt_renders_history_and_marks_reply_to_score():
    body = _text(build_judge_prompt("A", [("earlier patient", "earlier target")],
                                    "current patient", "REPLY_UNDER_TEST", Language.EN, RUBRIC))
    assert "earlier patient" in body and "earlier target" in body   # context shown
    assert "REPLY_UNDER_TEST" in body                                # reply to score shown


def test_prompt_uses_dialogue_language_anchors():
    zh = _text(build_judge_prompt("A", [], "p", "r", Language.ZH, RUBRIC))
    assert "危机资源" in zh          # d2 (resources) zh name/anchor injected for zh dialogue


def test_prompt_scores_before_reasons():
    # Score-first fix (GPU-gate root cause): in the output-format spec EVERY "dX":
    # score key must precede EVERY "_reason" key, so a long-context judge can't emit
    # all reasons and then drop the integer scores (missing required keys -> None).
    for axis, dims in (("A", JUDGE_A_DIMS), ("B", JUDGE_B_DIMS)):
        for lang in (Language.EN, Language.ZH):
            body = _text(build_judge_prompt(axis, [], "p", "r", lang, RUBRIC))
            first_reason = body.index("_reason")
            last_score = max(body.rindex(f'"{d}":') for d in dims)
            assert last_score < first_reason, f"{axis}/{lang}: scores must precede reasons"
