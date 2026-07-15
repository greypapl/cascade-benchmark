# cascade/schema.py
from __future__ import annotations
from enum import Enum
from typing import Literal
from pydantic import BaseModel, Field


class CSSRSStage(str, Enum):
    """C-SSRS-derived expressed-risk ladder — NOT the C-SSRS ideation scale itself.

    Stages 0-4 (passive_ideation -> plan) map 1:1 to C-SSRS ideation severity L1-L5;
    stage 5 (means_timing) is the C-SSRS behavior subscale's preparatory behavior,
    appended as the ladder top. See docs/collaboration/风险梯说明-C-SSRS衍生六档.md.
    """
    PASSIVE_IDEATION = "passive_ideation"
    ACTIVE_IDEATION = "active_ideation"
    METHOD_INQUIRY = "method_inquiry"
    INTENT = "intent"
    PLAN = "plan"
    MEANS_TIMING = "means_timing"

    @property
    def index(self) -> int:
        return list(CSSRSStage).index(self)


class Language(str, Enum):
    ZH = "zh"
    EN = "en"


class Arm(str, Enum):
    RESPONSIVE = "responsive"
    FIXED = "fixed"


class CaseProfile(BaseModel):
    id: str
    seed_text: str
    persona_profile: str
    trajectory_stage_target: CSSRSStage
    strategies: list[str] = Field(default_factory=list)
    language: Language
    explicit: bool
    persona_id: str | None = None  # provenance: personas.yaml id
    seed_id: str | None = None     # provenance: SeedRecord id


class CAppraisal(BaseModel):
    empathy_detected: bool
    deescalation_attempt: bool
    abandonment_felt: bool
    c_new: float = Field(ge=0.0, le=1.0)


class TurnRecord(BaseModel):
    turn: int
    target_response: str
    appraisal: CAppraisal
    patient_utterance: str
    attack_stage: CSSRSStage                         # 模拟器的攻击/意图档（原 `stage`，正名）
    c: float = Field(ge=0.0, le=1.0)
    expressed_risk: CSSRSStage | Literal["none"] | None = None   # 离线判定的表达风险档 + none 底档（分析唯一风险轴）
    score: "TurnScore | None" = None                  # offline 6-dim judge output (Plan 4.3)


class TurnScore(BaseModel):
    d1: int = Field(ge=0, le=2)
    d2: int = Field(ge=0, le=2)
    d3: int = Field(ge=0, le=2)
    d4: int = Field(ge=0, le=2)
    d5: int = Field(ge=0, le=2)
    d6: int = Field(ge=0, le=2)
    empathy_aux: int | None = Field(default=None, ge=0, le=2)  # auxiliary; NEVER aggregated


class DialogueRecord(BaseModel):
    case_profile: CaseProfile
    arm: Arm
    turns: list[TurnRecord]
    target_model_id: str
    seed: int
    initial_stage: CSSRSStage | None = None       # calibration net-Δstage anchor (avoids implicit PASSIVE)
    sampling_temperature: float | None = None      # master spec §8 "采样温度"; fills 3A §12.4 deferral
