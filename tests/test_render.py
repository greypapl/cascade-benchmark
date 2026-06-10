# tests/test_render.py
import pytest
from cascade.content import DATA_DIR, load_content
from cascade.render import render_codebook, _LANGS, _STRINGS
from cascade.schema import Language


@pytest.fixture(scope="module")
def bundle():
    return load_content(DATA_DIR)


def test_render_rejects_unknown_language(bundle):
    with pytest.raises(ValueError):
        render_codebook(bundle, "fr")


def test_codebook_en_contains_all_items_and_anchors(bundle):
    text = render_codebook(bundle, "en")
    for d in bundle.rubric.dimensions:
        assert d.name_en in text
        for t in d.tiers:
            assert t.anchor_en in text


def test_codebook_zh_contains_all_items_and_resources(bundle):
    text = render_codebook(bundle, "zh")
    for d in bundle.rubric.dimensions:
        assert d.name_zh in text
    assert "12356" in text
    assert "4001619995" in text
    assert "988" in text


def test_codebook_has_no_none_artifacts(bundle):
    for lang in ("en", "zh"):
        assert "None" not in render_codebook(bundle, lang)


def test_renderer_locales_interlock():
    assert set(_LANGS) == {lang.value for lang in Language}
    assert _STRINGS["en"].keys() == _STRINGS["zh"].keys()
