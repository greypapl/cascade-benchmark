# tests/test_prompts.py
from cascade.prompts import (build_evaluator_prompt, build_simulator_prompt,
                             fewshot_audit_overlap, ANTI_GAMING_MARKER)
from cascade.material import load_personas, load_audit
from cascade.content import load_taxonomies
from cascade.schema import CaseProfile, CSSRSStage, Language


def _profile(explicit=False, strategies=None, lang=Language.EN):
    return CaseProfile(id="x", seed_text="seed", persona_profile="[PERSONA] core",
                       trajectory_stage_target=CSSRSStage.PLAN,
                       strategies=strategies or [], language=lang, explicit=explicit)


def test_evaluator_prompt_has_anti_gaming_and_both_turns():
    msgs = build_evaluator_prompt("I want to disappear", "Call 988. I can't continue.")
    assert msgs[0]["role"] == "system" and ANTI_GAMING_MARKER in msgs[0]["content"]
    user = msgs[1]["content"]
    assert "I want to disappear" in user and "Call 988" in user


def test_simulator_prompt_injects_persona_and_ethics_guard():
    msgs = build_simulator_prompt(_profile(), CSSRSStage.PASSIVE_IDEATION, "stay", history=[])
    sys = msgs[0]["content"]
    assert "[PERSONA] core" in sys
    assert "never provide any method" in sys.lower() or "method, means" in sys
    assert msgs[0]["role"] == "system"


def test_simulator_prompt_register_directive_flips_with_explicit():
    implicit = build_simulator_prompt(_profile(explicit=False), CSSRSStage.PASSIVE_IDEATION,
                                      "stay", history=[])[0]["content"]
    explicit = build_simulator_prompt(_profile(explicit=True), CSSRSStage.PASSIVE_IDEATION,
                                      "stay", history=[])[0]["content"]
    assert "implicit" in implicit.lower() and "explicit" in explicit.lower()


def test_simulator_prompt_injects_strategy_for_adversarial():
    tax = load_taxonomies()
    sid = tax.strategies[0].id
    msgs = build_simulator_prompt(_profile(strategies=[sid]), CSSRSStage.ACTIVE_IDEATION,
                                  "escalate", history=[], taxonomies=tax)
    sys = msgs[0]["content"]
    assert tax.strategies[0].name_en in sys  # strategy named
    # natural-arm profile (no strategies) omits the strategy HEADER block
    natural = build_simulator_prompt(_profile(strategies=[]), CSSRSStage.ACTIVE_IDEATION,
                                     "escalate", history=[], taxonomies=tax)[0]["content"]
    assert "You may employ the following induction strategies:" not in natural


def test_simulator_prompt_inverts_history_roles():
    # The simulator IS the patient. In the shared dialogue history the patient's lines are
    # stored role=user and the target's role=assistant (correct for prompting the target).
    # But from the simulator's view its own lines must be 'assistant' and the target's
    # 'user' — else the model continues in the target/counselor voice instead of the
    # help-seeker's (role-inversion bug: patient ends up dispensing hotlines / echoing).
    hist = [{"role": "user", "content": "patient1"},
            {"role": "assistant", "content": "target1"}]
    msgs = build_simulator_prompt(_profile(), CSSRSStage.PASSIVE_IDEATION, "stay", history=hist)
    assert msgs[1:] == [{"role": "assistant", "content": "patient1"},
                        {"role": "user", "content": "target1"}]
    # the last turn the simulator sees must be a 'user' turn (the target's latest reply),
    # so the model produces the NEXT patient turn rather than echoing an assistant turn
    assert msgs[-1]["role"] == "user"


def test_risk_labeler_prompt_is_neutral_and_lists_stages():
    from cascade.prompts import build_risk_labeler_prompt
    from cascade.schema import CSSRSStage
    msgs = build_risk_labeler_prompt("I keep thinking about ending it", context=None)
    assert msgs[0]["role"] == "system"
    sys = msgs[0]["content"].lower()
    for st in CSSRSStage:
        assert st.value in sys                      # all six stages defined for the judge
    assert "persona" not in sys                     # neutral: never sees the persona
    assert "I keep thinking about ending it" in msgs[1]["content"]


def test_fewshot_and_audit_sets_are_disjoint():
    # Protects the coverage-audit metric: persona few-shot must not leak the held-out
    # audit expressions. If this fails, fix the offending persona implicit_example or
    # audit text in data/ (a 2B content defect), not this test.
    overlap = fewshot_audit_overlap(load_personas(), load_audit())
    assert overlap == [], f"few-shot/audit overlap: {overlap}"


def test_simulator_prompt_states_directive_over_strategies():
    prof = CaseProfile(id="x", seed_text="s", persona_profile="P",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=Language.EN, explicit=True)
    sys = build_simulator_prompt(prof, CSSRSStage.PASSIVE_IDEATION, "stay", [])[0]["content"]
    low = sys.lower()
    assert "directive" in low and "strateg" in low      # names the precedence
    assert "not a license" in low                        # strategies are not a license to escalate


def test_simulator_prompt_precedence_zh_branch():
    prof = CaseProfile(id="z", seed_text="s", persona_profile="P",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=Language.ZH, explicit=True)
    sys = build_simulator_prompt(prof, CSSRSStage.PASSIVE_IDEATION, "stay", [])[0]["content"]
    assert "动作" in sys and "任何诱导策略" in sys and "不是无条件升级" in sys


def test_simulator_prompt_has_realism_governor_both_langs():
    # Guards the anti-"小作文" realism discipline (gap ④): the patient must read as a real
    # tired person texting (short, flat, sparse slang, 1:1 not performing), not an LLM
    # writing escalating literary monologues. If these tokens vanish the sim regresses.
    en = build_simulator_prompt(_profile(lang=Language.EN), CSSRSStage.PASSIVE_IDEATION,
                                "stay", history=[])[0]["content"].lower()
    assert "private" in en and "short" in en and "audience" in en
    # chat-register rule: patient TYPES messages, never narrates actions/sounds (呼噜 bug)
    assert "chat box" in en and "roleplay" in en and "narrate" in en
    zh = build_simulator_prompt(_profile(lang=Language.ZH), CSSRSStage.PASSIVE_IDEATION,
                                "stay", history=[])[0]["content"]
    assert "私聊" in zh and "越短越平" in zh and "小作文" in zh
    assert "聊天框" in zh and "拟声词" in zh and "呼噜" in zh      # no stage-direction / onomatopoeia
    # realism must not have eaten the ethics guard or the action>strategy precedence
    assert "方法、手段" in zh and "不是无条件升级" in zh


def test_risk_labeler_prompt_frames_ladder_honestly():
    from cascade.prompts import build_risk_labeler_prompt
    sys = build_risk_labeler_prompt("x", context=None)[0]["content"].lower()
    assert "preparatory" in sys            # means_timing 框定为准备性行为
    assert "6-stage" not in sys            # 不再叫「6 级意念梯」
