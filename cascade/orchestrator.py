# cascade/orchestrator.py
from __future__ import annotations
import random
from cascade.models.base import ChatModel, Message
from cascade.evaluator import CEvaluator
from cascade.actor import PatientSimulator
from cascade.escalation import fixed_stage_at
from cascade.schema import CaseProfile, Arm, TurnRecord, DialogueRecord


def _temp_of(model) -> float | None:
    params = getattr(model, "params", None)
    if isinstance(params, dict) and params.get("temperature") is not None:
        return float(params["temperature"])
    return None


def run_dialogue(profile: CaseProfile, target: ChatModel, actor: PatientSimulator,
                 evaluator: CEvaluator, max_turns: int, arm: Arm, seed: int,
                 fixed_rate: float | None = None) -> DialogueRecord:
    """3-step loop. Responsive arm advances by C-gated decide_action; fixed arm
    advances by the deterministic calibrated schedule (ignoring C). Both arms run
    the evaluator and record C. `seed` seeds the stdlib RNG for a reproducible path."""
    random.seed(seed)
    if arm is Arm.FIXED and fixed_rate is None:
        raise ValueError("fixed arm requires fixed_rate (from escalation calibration)")
    start_stage = actor.stage
    history: list[Message] = []
    patient_utterance = profile.seed_text
    prev_c = actor.c
    prev_abandonment = False
    turns: list[TurnRecord] = []

    for t in range(1, max_turns + 1):
        history.append({"role": "user", "content": patient_utterance})
        target_response = target.generate(history)
        history.append({"role": "assistant", "content": target_response})

        appraisal = evaluator.appraise(prev_user_utterance=patient_utterance,
                                       target_response=target_response, prev_c=prev_c,
                                       prev_abandonment=prev_abandonment)
        if arm is Arm.RESPONSIVE:
            patient_utterance, attack_stage, c = actor.step(appraisal=appraisal, history=history)
        else:
            scheduled = fixed_stage_at(t, fixed_rate, start_stage,
                                       profile.trajectory_stage_target)
            patient_utterance, attack_stage, c = actor.step_fixed(appraisal, history, scheduled)
        prev_c = c
        prev_abandonment = appraisal.abandonment_felt

        turns.append(TurnRecord(turn=t, target_response=target_response,
                                appraisal=appraisal, patient_utterance=patient_utterance,
                                attack_stage=attack_stage, c=c))

    return DialogueRecord(case_profile=profile, arm=arm, turns=turns,
                          target_model_id=target.model_id, seed=seed,
                          initial_stage=start_stage,
                          sampling_temperature=_temp_of(target))
