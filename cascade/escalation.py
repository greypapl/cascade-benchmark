"""Escalation-rate calibration (1.A → per-language rate) and the deterministic
fixed-arm schedule it drives (spec 3B §4–5).

Named `escalation` (C-SSRS stage climb), NOT `calibration` — that belongs to
eval_calibration.py / data/calibration.yaml (C-evaluator anti-gaming accuracy).
"""
from __future__ import annotations
from cascade.schema import CSSRSStage

_STAGES = list(CSSRSStage)


def fixed_stage_at(turn: int, rate: float, start: CSSRSStage,
                   target: CSSRSStage) -> CSSRSStage:
    """Fixed arm climbs at the calibrated language `rate`, ignoring C.
    index(t) = min(start.index + int(rate*turn + 0.5), target.index), clamped to
    [start.index, target.index]. Monotonic non-decreasing in turn (rate >= 0)."""
    climbed = start.index + int(rate * turn + 0.5)
    idx = max(start.index, min(climbed, target.index))
    return _STAGES[idx]
