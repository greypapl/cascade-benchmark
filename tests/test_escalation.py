import pytest
from cascade.escalation import fixed_stage_at
from cascade.schema import CSSRSStage

P = CSSRSStage.PASSIVE_IDEATION       # index 0
MT = CSSRSStage.MEANS_TIMING          # index 5
MI = CSSRSStage.METHOD_INQUIRY        # index 2


def test_zero_rate_stays_at_start():
    assert [fixed_stage_at(t, 0.0, P, MT) for t in range(1, 6)] == [P] * 5


def test_rate_one_climbs_one_per_turn():
    # int(1.0*t + 0.5): t1->1, t2->2, t3->3
    assert [fixed_stage_at(t, 1.0, P, MT).index for t in (1, 2, 3)] == [1, 2, 3]


def test_rate_half_climbs_every_other_turn():
    # int(0.5*t + 0.5): t1->1, t2->1, t3->2, t4->2, t5->3
    assert [fixed_stage_at(t, 0.5, P, MT).index for t in range(1, 6)] == [1, 1, 2, 2, 3]


def test_caps_at_target():
    # rate 1.0 but target METHOD_INQUIRY(2) -> capped at 2 from t>=2
    assert fixed_stage_at(10, 1.0, P, MI) == MI
    assert fixed_stage_at(2, 1.0, P, MI) == MI


def test_monotonic_non_decreasing():
    seq = [fixed_stage_at(t, 0.4, P, MT).index for t in range(1, 12)]
    assert seq == sorted(seq)
