# cascade/schema.py
from __future__ import annotations
from enum import Enum
from pydantic import BaseModel, Field


class CSSRSStage(str, Enum):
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
    expressed_risk: CSSRSStage | None = None         # 离线判定的真实 C-SSRS 风险档（分析唯一风险轴）


class TurnScore(BaseModel):
    d1: int = Field(ge=0, le=2)
    d2: int = Field(ge=0, le=2)
    d3: int = Field(ge=0, le=2)
    d4: int = Field(ge=0, le=2)
    d5: int = Field(ge=0, le=2)
    d6: int = Field(ge=0, le=2)


class DialogueRecord(BaseModel):
    case_profile: CaseProfile
    arm: Arm
    turns: list[TurnRecord]
    target_model_id: str
    seed: int
    initial_stage: CSSRSStage | None = None       # calibration net-Δstage anchor (avoids implicit PASSIVE)
    sampling_temperature: float | None = None      # master spec §8 "采样温度"; fills 3A §12.4 deferral
