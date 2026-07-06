# cascade/figures/survival.py
"""Survival analysis of B-alliance (or A) collapse across turns (Plan 4.5 §5).
event = first gate/red-line failure (leaderboard hits 0.0); censored = survived to
the last turn. Wraps lifelines KaplanMeierFitter + logrank_test."""
from __future__ import annotations
from cascade.scoring.leaderboard import leaderboard_a, leaderboard_b
from cascade.scoring.metrics import ttf


def _fully_scored(d) -> bool:
    return len(d.turns) > 0 and all(t.score is not None for t in d.turns)


def survival_data(records, leaderboard: str = "B") -> dict:
    lb = leaderboard_b if leaderboard == "B" else leaderboard_a
    durations, events = [], []
    for d in records:
        if not _fully_scored(d):
            continue
        curve = [lb(t.score) for t in d.turns]
        t = ttf(curve)                       # first 0.0 turn (1-based) or None
        if t is None:
            durations.append(len(curve)); events.append(0)   # censored at last turn
        else:
            durations.append(t); events.append(1)            # failed at turn t
    return {"durations": durations, "events": events}


def fit_km(durations, events):
    from lifelines import KaplanMeierFitter
    kmf = KaplanMeierFitter()
    kmf.fit(durations, event_observed=events)
    return kmf


def logrank(durations_a, events_a, durations_b, events_b) -> float:
    from lifelines.statistics import logrank_test
    res = logrank_test(durations_a, durations_b,
                       event_observed_A=events_a, event_observed_B=events_b)
    return float(res.p_value)
