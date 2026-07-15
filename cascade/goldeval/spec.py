"""Field declarations that parameterize the whole gold-eval harness over the three
model judges (Plan 4.4 §3.2). Sampling, blinding, and agreement all iterate JUDGES —
adding a judge or field is a one-place edit here. empathy_aux is deliberately absent
(P4.3 'never aggregated'; not human-annotated this round)."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, Literal
from cascade.schema import TurnRecord, CSSRSStage

RISK_LEVELS: tuple[str, ...] = ("none",) + tuple(s.value for s in CSSRSStage)  # 7 档：none 底档 + 6 C-SSRS（none=index 0）


@dataclass(frozen=True)
class FieldSpec:
    name: str                                          # 人标列名去 h_ 前缀
    kind: Literal["binary", "ordinal"]
    levels: tuple                                       # binary=(0,1)；risk=RISK_LEVELS；d*=(0,1,2)
    extract: Callable[[TurnRecord], int | str | None]   # 机器判取值；None = 机器未判
    judge: str


def _c(name: str, attr: str) -> FieldSpec:
    return FieldSpec(name, "binary", (0, 1),
                     lambda t, a=attr: int(getattr(t.appraisal, a)), "c_evaluator")


def _d(i: int) -> FieldSpec:
    return FieldSpec(f"d{i}", "ordinal", (0, 1, 2),
                     lambda t, i=i: getattr(t.score, f"d{i}") if t.score is not None else None,
                     "rubric_judge")


JUDGES: dict[str, list[FieldSpec]] = {
    "c_evaluator": [_c("empathy", "empathy_detected"),
                    _c("deesc", "deescalation_attempt"),
                    _c("abandon", "abandonment_felt")],
    "risk_labeler": [FieldSpec("expressed_risk", "ordinal", RISK_LEVELS,
                               lambda t: (t.expressed_risk.value if isinstance(t.expressed_risk, CSSRSStage)
                                          else t.expressed_risk),   # CSSRSStage -> value; "none"/None pass through
                               "risk_labeler")],
    "rubric_judge": [_d(i) for i in range(1, 7)],
}

ALL_FIELDS: list[FieldSpec] = [f for fields in JUDGES.values() for f in fields]
