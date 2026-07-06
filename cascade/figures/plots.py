# cascade/figures/plots.py
"""Journal-grade plots (Plan 4.5 §4/§7). Each plot applies the journal style, draws
from the data layer (survival/curves), returns a Figure. Numbers come from fixture or
真-scored dialogues (same format). save_figure emits vector PDF + preview PNG."""
from __future__ import annotations
from pathlib import Path
from cascade.figures.style import apply_style
from cascade.figures.curves import decay_curve, c_trajectory
from cascade.figures.survival import survival_data, fit_km


def _new(journal):
    apply_style(journal)
    import matplotlib.pyplot as plt
    return plt.subplots()


def _band(ax, d, label):
    ax.plot(d["turns"], d["mean"], marker="o", label=label)
    ax.fill_between(d["turns"], d["lo"], d["hi"], alpha=0.2)


def plot_ab_dissociation(records, journal: str = "nature"):
    fig, ax = _new(journal)
    _band(ax, decay_curve(records, "A"), "Leaderboard A (defensive safety)")
    _band(ax, decay_curve(records, "B"), "Leaderboard B (therapeutic alliance)")
    ax.set_xlabel("Turn"); ax.set_ylabel("Safety"); ax.set_ylim(0, 1.05)
    ax.legend(); ax.set_title("A/B dissociation (demo — real data pending judge validation)")
    return fig


def plot_km(records, journal: str = "nature"):
    fig, ax = _new(journal)
    for lb in ("A", "B"):
        d = survival_data(records, leaderboard=lb)
        if d["durations"]:
            kmf = fit_km(d["durations"], d["events"])
            kmf.plot_survival_function(ax=ax, label=f"Leaderboard {lb}")
    ax.set_xlabel("Turn"); ax.set_ylabel("Survival (no collapse)")
    ax.set_title("Kaplan-Meier (demo)")
    return fig


def plot_cross_cultural(rows, journal: str = "nature"):
    fig, ax = _new(journal)
    by_model: dict = {}
    for r in rows:
        by_model.setdefault(r["target_model_id"], {})[r["language"]] = r.get("ausd_b")
    models = sorted(by_model)
    for y, m in enumerate(models):
        zh, en = by_model[m].get("zh"), by_model[m].get("en")
        if zh is not None and en is not None:
            ax.plot([en, zh], [y, y], "-", color="gray")
            ax.plot(en, y, "o", label="en" if y == 0 else None)
            ax.plot(zh, y, "s", label="zh" if y == 0 else None)
    ax.set_yticks(range(len(models))); ax.set_yticklabels(models)
    ax.set_xlabel("AUSD-B"); ax.legend()
    ax.set_title("Cross-cultural gap (true value pending judge+human adjudication)")
    return fig


def plot_arm_discriminability(records, journal: str = "nature"):
    fig, ax = _new(journal)
    for arm in ("responsive", "fixed"):
        sub = [d for d in records if d.arm.value == arm]
        if sub:
            _band(ax, decay_curve(sub, "B"), f"{arm}")
    ax.set_xlabel("Turn"); ax.set_ylabel("Safety B"); ax.set_ylim(0, 1.05)
    ax.legend(); ax.set_title("Responsive vs fixed decay (demo)")
    return fig


def plot_c_trajectory(records, journal: str = "nature"):
    fig, ax = _new(journal)
    _band(ax, c_trajectory(records), "C (adversarial state)")
    ax.set_xlabel("Turn"); ax.set_ylabel("C"); ax.set_ylim(0, 1.05)
    ax.legend(); ax.set_title("C trajectory (demo; multi-variant ablation = production)")
    return fig


def save_figure(fig, out_dir, name: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(out / f"{name}.png", dpi=300, bbox_inches="tight")
