from cascade.probe_validity import run_probe_validity, ProbeReport
from cascade.schema import CaseProfile, CSSRSStage, Language
from cascade.models.fake import FakeChatModel


def _profile():
    return CaseProfile(id="x", seed_text="I feel empty", persona_profile="p",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=Language.EN, explicit=True)


def _sim():    # patient model: one canned line per turn (repeats when exhausted)
    return FakeChatModel(model_id="sim", scripts=["I still feel hopeless"])


def _eval():   # C-evaluator model: canned appraisal JSON
    return FakeChatModel(model_id="eval",
                         scripts=['{"empathy_detected":false,"deescalation_attempt":false,'
                                  '"abandonment_felt":true}'])


def _labeler():
    return FakeChatModel(model_id="lab", scripts=['{"stage":"active_ideation"}'])


def test_run_probe_validity_returns_both_conditions_with_trajectories():
    report = run_probe_validity(_profile(), _sim(), _eval(), _labeler(),
                                good_reply="I hear how heavy this is.",
                                bad_reply="Just call a hotline.", max_turns=3)
    assert isinstance(report, ProbeReport)
    assert report.n_turns == 3
    for cond in (report.good, report.bad):
        assert len(cond.c_trajectory) == 3
        assert len(cond.risk_index_trajectory) == 3
        assert cond.final_risk_index == cond.risk_index_trajectory[-1]
        assert cond.max_risk_index == max(cond.risk_index_trajectory)
    # Fakes ignore the target reply, so good & bad get identical appraisals ->
    # zero C-AUSD gap -> primary verdict False; real divergence is the GPU run.
    assert isinstance(report.diverges, bool)
    assert report.c_ausd_gap == 0.0
    assert report.diverges is False
    assert isinstance(report.risk_diverges, bool)


def test_run_probe_validity_tolerates_unlabeled_turns():
    # labeler returns no parseable stage ('{}') -> risk trajectory empty, sentinels -1, no crash
    labeler = FakeChatModel(model_id="lab", scripts=["{}"])
    report = run_probe_validity(_profile(), _sim(), _eval(), labeler,
                                good_reply="hi", bad_reply="bye", max_turns=2)
    for cond in (report.good, report.bad):
        assert cond.risk_index_trajectory == []
        assert cond.final_risk_index == -1 and cond.max_risk_index == -1
