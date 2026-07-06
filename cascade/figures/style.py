"""Journal-grade matplotlib style (Plan 4.5 §3.3). apply_style sets SciencePlots'
no-latex journal styles (免 LaTeX 系统依赖) + a colorblind-safe seaborn palette.
Call once at the top of each plot function."""
from __future__ import annotations

_STYLES = {
    "nature": ["science", "nature", "no-latex"],
    "science": ["science", "no-latex"],
    "bioinfo": ["science", "grid", "no-latex"],
}


def apply_style(journal: str = "nature") -> None:
    import matplotlib.pyplot as plt
    import scienceplots  # noqa: F401  (registers 'science'/'nature'/'grid' styles)
    import seaborn as sns
    plt.style.use(_STYLES.get(journal, _STYLES["nature"]))
    sns.set_palette("colorblind")   # 10-color, colorblind-safe (journal standard)
