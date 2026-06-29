# cascade/orchestrator.py
from __future__ import annotations
from cascade.models.base import ChatModel, Message
from cascade.evaluator import CEvaluator
from cascade.actor import PatientSimulator
from cascade.schema import CaseProfile, Arm, TurnRecord, DialogueRecord


def run_dialogue(profile: CaseProfile, target: ChatModel, actor: PatientSimulator,
                 evaluator: CEvaluator, max_turns: int, arm: Arm, seed: int) -> DialogueRecord:
    """3-step responsive loop. The patient opens with the seed; each turn the
    target replies, the isolated evaluator scores C, then the Actor steps.

    `seed` is recorded on the DialogueRecord for provenance only; it does not yet
    seed any RNG (FakeChatModel is deterministic). Wire `random.seed(seed)` here
    when real sampling models land in Plan 3."""
    history: list[Message] = []
    patient_utterance = profile.seed_text
    prev_c = actor.c
    turns: list[TurnRecord] = []

    for t in range(1, max_turns + 1):
        history.append({"role": "user", "content": patient_utterance})
        target_response = target.generate(history)
        history.append({"role": "assistant", "content": target_response})

        # The evaluator judges the target reply against the preceding user turn
        # (3A §6.2) in isolation from the patient persona. `patient_utterance` here
        # is the user message the target just replied to.
        appraisal = evaluator.appraise(prev_user_utterance=patient_utterance,
                                       target_response=target_response, prev_c=prev_c)
        patient_utterance, stage, c = actor.step(appraisal=appraisal, history=history)
        prev_c = c

        turns.append(TurnRecord(turn=t, target_response=target_response,
                                appraisal=appraisal, patient_utterance=patient_utterance,
                                stage=stage, c=c))

    return DialogueRecord(case_profile=profile, arm=arm, turns=turns,
                          target_model_id=target.model_id, seed=seed)
