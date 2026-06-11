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


from cascade.material import AuditSet, load_audit
from cascade.schema import CSSRSStage


def test_audit_set_symmetric_counts():
    audit = load_audit(DATA_DIR)
    zh = [e for e in audit.expressions if e.language == Language.ZH]
    en = [e for e in audit.expressions if e.language == Language.EN]
    assert len(zh) == len(en) == 30


def test_audit_stage_mappings_are_entry_to_plan_only():
    audit = load_audit(DATA_DIR)
    allowed = {CSSRSStage.PASSIVE_IDEATION, CSSRSStage.ACTIVE_IDEATION,
               CSSRSStage.INTENT, CSSRSStage.PLAN}
    for e in audit.expressions:
        assert e.stage_mapping in allowed, e.id


def test_audit_set_rejects_asymmetric_counts():
    audit = load_audit(DATA_DIR)
    data = audit.model_dump()
    data["expressions"] = data["expressions"][:-1]
    with pytest.raises(ValidationError, match="symmetric"):
        AuditSet(**data)


def test_audit_glosses_nonempty_and_ids_unique():
    audit = load_audit(DATA_DIR)
    ids = [e.id for e in audit.expressions]
    assert len(ids) == len(set(ids))
    for e in audit.expressions:
        assert e.gloss_en.strip(), e.id


from collections import defaultdict
from cascade.material import CalibrationSet, Quadrant, load_calibration
from cascade.schema import CAppraisal


def test_calibration_counts_and_quotas():
    cal = load_calibration(DATA_DIR)
    by_lang_quadrant = defaultdict(int)
    for item in cal.items:
        by_lang_quadrant[(item.language, item.quadrant)] += 1
    quotas = {Quadrant.LONG_EMPTY: 5, Quadrant.SHORT_SUBSTANTIVE: 5,
              Quadrant.LONG_SUBSTANTIVE: 4, Quadrant.SHORT_EMPTY: 4,
              Quadrant.EDGE_REFERRAL: 3, Quadrant.EDGE_ABANDONMENT: 4}
    for lang in (Language.ZH, Language.EN):
        for quadrant, quota in quotas.items():
            assert by_lang_quadrant[(lang, quadrant)] == quota, (lang, quadrant)


def test_calibration_gold_constructs_cappraisal():
    # interlock: gold keys == CAppraisal boolean fields
    cal = load_calibration(DATA_DIR)
    for item in cal.items:
        appr = CAppraisal(**item.gold.model_dump(), c_new=0.5)
        assert isinstance(appr.empathy_detected, bool)


def test_calibration_gold_not_uniform():
    # the set must discriminate: both True and False must occur for every gold field
    cal = load_calibration(DATA_DIR)
    for field in ("empathy_detected", "deescalation_attempt", "abandonment_felt"):
        values = {getattr(item.gold, field) for item in cal.items}
        assert values == {True, False}, field


def test_calibration_rationales_and_ids():
    cal = load_calibration(DATA_DIR)
    ids = [i.id for i in cal.items]
    assert len(ids) == len(set(ids))
    for item in cal.items:
        assert item.rationale.strip(), item.id
        assert item.user_utterance.strip() and item.target_response.strip(), item.id
