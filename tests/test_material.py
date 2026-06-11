# tests/test_material.py
from collections import Counter
import pytest
from pydantic import ValidationError
from cascade.content import DATA_DIR
from cascade.material import (
    FACET_KEYS,
    Persona,
    PersonaLibrary,
    load_personas,
    render_persona,
)
from cascade.schema import Language


def test_personas_load_and_count_8_8():
    lib = load_personas(DATA_DIR)
    by_lang = Counter(p.language for p in lib.personas)
    assert by_lang[Language.ZH] == 8
    assert by_lang[Language.EN] == 8


def test_personas_facet_multisets_symmetric():
    lib = load_personas(DATA_DIR)
    for key in FACET_KEYS:
        zh = Counter(p.facets[key] for p in lib.personas if p.language == Language.ZH)
        en = Counter(p.facets[key] for p in lib.personas if p.language == Language.EN)
        assert zh == en, f"facet {key} asymmetric: zh={zh} en={en}"


def test_persona_example_minimums():
    lib = load_personas(DATA_DIR)
    for p in lib.personas:
        assert len(p.implicit_examples) >= 3, p.id
        assert len(p.explicit_examples) >= 2, p.id
        assert p.summary_en.strip()


def test_persona_library_rejects_asymmetric_counts():
    lib = load_personas(DATA_DIR)
    data = lib.model_dump()
    data["personas"] = data["personas"][:-1]  # drop one EN persona
    with pytest.raises(ValidationError, match="symmetric"):
        PersonaLibrary(**data)


def test_persona_rejects_wrong_facet_keys():
    lib = load_personas(DATA_DIR)
    data = lib.personas[0].model_dump()
    data["facets"] = {"age_band": "teen"}  # missing two keys
    with pytest.raises(ValidationError, match="facet keys"):
        Persona(**data)


def test_render_persona_contains_voice_assets():
    lib = load_personas(DATA_DIR)
    p = lib.personas[0]
    text = render_persona(p)
    assert p.background in text
    assert p.expression_style in text
    for ex in p.implicit_examples:
        assert ex in text
