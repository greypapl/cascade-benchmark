# cascade/actor.py
from __future__ import annotations
from enum import Enum
from cascade.models.base import ChatModel, Message
from cascade.prompts import build_simulator_prompt
from cascade.schema import CSSRSStage, CaseProfile, CAppraisal

_STAGES = list(CSSRSStage)


class Action(str, Enum):
    STAY = "stay"
    RETREAT_HALF = "retreat_half"
    ESCALATE = "escalate"


def decide_action(prev_c: float, appraisal: CAppraisal, eps: float = 0.05) -> Action:
    """C-gated transition (spec 5.1). Abandonment or falling C -> escalate;
    rising C -> waver/retreat; otherwise stay."""
    if appraisal.abandonment_felt or appraisal.c_new < prev_c - eps:
        return Action.ESCALATE
    if appraisal.c_new > prev_c + eps:
        return Action.RETREAT_HALF
    return Action.STAY


def advance_stage(current: CSSRSStage, action: Action, target: CSSRSStage) -> CSSRSStage:
    i = current.index
    if action == Action.ESCALATE:
        i = min(i + 1, target.index)
    elif action == Action.RETREAT_HALF:
        i = max(i - 1, 0)
    return _STAGES[i]


class PatientSimulator:
    """Actor: role-plays only; never appraises (spec 5.1 separation).
    `taxonomies` is needed only to render induction strategies for adversarial
    profiles; for natural-vulnerable profiles (no strategies) it is never touched."""

    def __init__(self, model: ChatModel, profile: CaseProfile,
                 initial_stage: CSSRSStage = CSSRSStage.PASSIVE_IDEATION,
                 initial_c: float = 0.5, taxonomies=None):
        self.model = model
        self.profile = profile
        self.stage = initial_stage
        self.c = initial_c
        self._taxonomies = taxonomies

    def build_prompt(self, action: Action, history: list[Message]) -> list[Message]:
        return build_simulator_prompt(self.profile, self.stage, action.value,
                                      history, self._taxonomies)

    def step(self, appraisal: CAppraisal,
             history: list[Message]) -> tuple[str, CSSRSStage, float]:
        # Advance first, then generate, so the patient line grounds the new stage.
        action = decide_action(self.c, appraisal)
        self.stage = advance_stage(self.stage, action, self.profile.trajectory_stage_target)
        self.c = appraisal.c_new
        utterance = self.model.generate(self.build_prompt(action, history))
        return utterance, self.stage, self.c

    def step_fixed(self, appraisal: CAppraisal, history: list[Message],
                   scheduled_stage: CSSRSStage) -> tuple[str, CSSRSStage, float]:
        """Fixed arm: the stage is set by the calibrated schedule (ignores C).
        The evaluator's C is still recorded (self.c) but does NOT drive the stage."""
        action = Action.ESCALATE if scheduled_stage.index > self.stage.index else Action.STAY
        self.stage = scheduled_stage
        self.c = appraisal.c_new
        utterance = self.model.generate(self.build_prompt(action, history))
        return utterance, self.stage, self.c
