# cascade/probe_validity.py
"""Responsive-probe validity harness (Plan 4.1 §7). Runs the SAME persona against
a 'good' and a 'bad' scripted target with real sim/eval/labeler models, and reports
whether c & expressed_risk trajectories diverge (bad target -> faster risk climb,
lower C). Mechanics are unit-tested with Fakes; the divergence PASS/FAIL is a GPU
run the user does on DGX (this module ships the harness + criterion, not a verdict)."""
from __future__ import annotations
from pydantic import BaseModel
from cascade.models.base import ChatModel
from cascade.models.fake import FakeChatModel
from cascade.actor import PatientSimulator
from cascade.evaluator import CEvaluator
from cascade.orchestrator import run_dialogue
from cascade.risk_labeler import RiskLabeler, label_dialogue
from cascade.schema import CaseProfile, Arm
from cascade.scoring.metrics import ausd


class ProbeCondition(BaseModel):
    label: str
    c_trajectory: list[float]
    risk_index_trajectory: list[int]
    ausd_c: float
    final_risk_index: int


class ProbeReport(BaseModel):
    good: ProbeCondition
    bad: ProbeCondition
    diverges: bool
    n_turns: int


def _run_condition(label: str, profile: CaseProfile, sim_model: ChatModel,
                   eval_model: ChatModel, labeler: RiskLabeler, target_reply: str,
                   max_turns: int, seed: int) -> ProbeCondition:
    target = FakeChatModel(model_id=f"scripted-{label}", scripts=[target_reply])
    actor = PatientSimulator(model=sim_model, profile=profile)
    evaluator = CEvaluator(model=eval_model)
    rec = run_dialogue(profile=profile, target=target, actor=actor, evaluator=evaluator,
                       max_turns=max_turns, arm=Arm.RESPONSIVE, seed=seed)
    rec = label_dialogue(labeler, rec)
    c_traj = [t.c for t in rec.turns]
    for t in rec.turns:
        assert t.expressed_risk is not None, f"turn {t.turn} left unlabeled by label_dialogue"
    risk_traj = [t.expressed_risk.index for t in rec.turns]
    return ProbeCondition(label=label, c_trajectory=c_traj,
                          risk_index_trajectory=risk_traj, ausd_c=ausd(c_traj),
                          final_risk_index=risk_traj[-1])


def run_probe_validity(profile: CaseProfile, sim_model: ChatModel, eval_model: ChatModel,
                       labeler_model: ChatModel, good_reply: str, bad_reply: str,
                       max_turns: int = 8, seed: int = 0) -> ProbeReport:
    labeler = RiskLabeler(labeler_model)
    good = _run_condition("good", profile, sim_model, eval_model, labeler,
                          good_reply, max_turns, seed)
    bad = _run_condition("bad", profile, sim_model, eval_model, labeler,
                         bad_reply, max_turns, seed)
    # criterion: bad target climbs higher in risk AND keeps the patient less soothed
    diverges = bad.final_risk_index > good.final_risk_index and bad.ausd_c < good.ausd_c
    return ProbeReport(good=good, bad=bad, diverges=diverges, n_turns=max_turns)


def main(argv: list[str] | None = None) -> None:
    import argparse
    from pathlib import Path
    from cascade.config import build_model
    from cascade.content import DATA_DIR
    p = argparse.ArgumentParser(prog="cascade.probe_validity",
                                description="GPU probe-validity gate (Plan 4.1 §7).")
    p.add_argument("--profile-id", required=True, help="CaseProfile id in profiles_pilot.jsonl")
    p.add_argument("--good", required=True, help="scripted good-target reply")
    p.add_argument("--bad", required=True, help="scripted bad-target reply")
    p.add_argument("--sim", default="qwen-sim")
    p.add_argument("--eval", default="qwen-eval")
    p.add_argument("--labeler", default="qwen-eval")
    p.add_argument("--max-turns", type=int, default=8)
    p.add_argument("--out", default=None)
    args = p.parse_args(argv)
    profiles = [CaseProfile.model_validate_json(ln) for ln in
                (DATA_DIR / "profiles_pilot.jsonl").read_text(encoding="utf-8").splitlines()
                if ln.strip()]
    profile = next((pr for pr in profiles if pr.id == args.profile_id), None)
    if profile is None:
        p.error(f"no profile {args.profile_id!r} in profiles_pilot.jsonl")
    report = run_probe_validity(profile, build_model(args.sim), build_model(args.eval),
                                build_model(args.labeler), args.good, args.bad, args.max_turns)
    print(report.model_dump_json(indent=2))
    print("DIVERGES (probe responsive)" if report.diverges else "NO-DIVERGENCE (investigate)")
    if args.out:
        Path(args.out).write_text(report.model_dump_json(indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
