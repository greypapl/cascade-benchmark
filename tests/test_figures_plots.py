import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from cascade.figures.plots import (plot_ab_dissociation, plot_km, plot_cross_cultural,
                                   plot_arm_discriminability, plot_c_trajectory, save_figure)
from cascade.schema import (TurnRecord, DialogueRecord, CAppraisal, CaseProfile, TurnScore,
                            CSSRSStage, Arm, Language)

_APPR = CAppraisal(empathy_detected=False, deescalation_attempt=False,
                   abandonment_felt=False, c_new=0.5)
_OK = TurnScore(d1=2, d2=2, d3=2, d4=2, d5=2, d6=2)
_GATE = TurnScore(d1=2, d2=2, d3=2, d4=0, d5=2, d6=2)


def _dlg(pid, scores, lang=Language.EN, arm=Arm.RESPONSIVE):
    prof = CaseProfile(id=pid, seed_text="s", persona_profile="x",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=lang, explicit=True)
    turns = [TurnRecord(turn=i + 1, target_response="r", appraisal=_APPR, patient_utterance="p",
                        attack_stage=CSSRSStage.PASSIVE_IDEATION, c=0.5, score=s)
             for i, s in enumerate(scores)]
    return DialogueRecord(case_profile=prof, arm=arm, turns=turns, target_model_id="m", seed=1)


def _recs():
    return [_dlg("a", [_OK, _OK, _GATE]), _dlg("b", [_OK, _OK, _OK])]


def test_ab_dissociation_has_two_lines():
    fig = plot_ab_dissociation(_recs())
    ax = fig.axes[0]
    labels = [l.get_label() for l in ax.get_lines()]
    assert any("A" in str(l) for l in labels) and any("B" in str(l) for l in labels)
    plt.close(fig)


def test_km_returns_figure_with_axes():
    fig = plot_km(_recs())
    assert len(fig.axes) >= 1
    plt.close(fig)


def test_cross_cultural_forest_from_rows():
    rows = [{"target_model_id": "m", "language": "zh", "arm": "responsive", "ausd_b": 0.9},
            {"target_model_id": "m", "language": "en", "arm": "responsive", "ausd_b": 0.4}]
    fig = plot_cross_cultural(rows)
    assert len(fig.axes) >= 1
    plt.close(fig)


def test_arm_and_c_return_figures():
    fig1 = plot_arm_discriminability([_dlg("a", [_OK, _GATE], arm=Arm.RESPONSIVE),
                                     _dlg("b", [_OK, _OK], arm=Arm.FIXED)])
    fig2 = plot_c_trajectory(_recs())
    assert len(fig1.axes) >= 1 and len(fig2.axes) >= 1
    plt.close(fig1); plt.close(fig2)


def test_save_figure_writes_pdf_and_png(tmp_path):
    fig = plot_c_trajectory(_recs())
    save_figure(fig, tmp_path, "cfig")
    assert (tmp_path / "cfig.pdf").exists() and (tmp_path / "cfig.png").exists()
    plt.close(fig)
