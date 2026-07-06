import matplotlib
matplotlib.use("Agg")   # headless, before pyplot
import matplotlib.pyplot as plt
from cascade.figures.style import apply_style


def test_apply_style_all_journals_no_raise():
    for j in ("nature", "science", "bioinfo"):
        apply_style(j)
        fig, ax = plt.subplots()      # style must not break figure creation
        assert ax is not None
        plt.close(fig)


def test_apply_style_sets_colorblind_palette():
    apply_style("nature")
    # seaborn 'colorblind' palette has 10 colors -> prop_cycle length 10
    colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    assert len(colors) == 10


def test_unknown_journal_falls_back_to_nature():
    apply_style("no-such-journal")   # must not raise; falls back
    fig, ax = plt.subplots()
    assert ax is not None
    plt.close(fig)
