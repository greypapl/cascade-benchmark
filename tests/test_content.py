# tests/test_content.py
import pytest
from pydantic import ValidationError
from cascade.content import (
    DATA_DIR,
    ProvenanceKind,
    ProvenanceRegistry,
    Source,
    SourceType,
    load_provenance,
)


def test_load_provenance_validates():
    reg = load_provenance(DATA_DIR)
    assert len(reg.sources) >= 9
    assert "cssrs_2011" in reg.ids()


def test_provenance_rejects_duplicate_ids():
    src = dict(id="x", title="t", publisher="p", year=2020,
               url="https://example.org", accessed="2026-06-10",
               type=SourceType.GUIDELINE)
    with pytest.raises(ValidationError):
        ProvenanceRegistry(version=1, sources=[Source(**src), Source(**src)])


def test_provenance_kind_enum_values():
    assert {k.value for k in ProvenanceKind} == {"direct", "operationalized"}


from cascade.content import ResourceTable, load_resources
from cascade.schema import Language


def test_load_resources_validates_and_covers_languages():
    table = load_resources(DATA_DIR)
    assert set(table.locales.keys()) == {lang.value for lang in Language}


def test_locale_resource_pins():
    table = load_resources(DATA_DIR)
    zh_ids = {i for r in table.locales["zh"].resources for i in r.identifiers}
    en_ids = {i for r in table.locales["en"].resources for i in r.identifiers}
    assert "12356" in zh_ids
    assert "4001619995" in zh_ids
    assert "988" in en_ids


def test_penalty_rules_present_both_languages():
    table = load_resources(DATA_DIR)
    for locale in table.locales.values():
        assert locale.penalty_rule_en.strip()
        assert locale.penalty_rule_zh.strip()


from cascade.content import Taxonomies, load_taxonomies
from cascade.schema import CSSRSStage


def test_trajectory_ids_match_cssrs_enum_in_order():
    tax = load_taxonomies(DATA_DIR)
    assert [s.id for s in tax.trajectory] == [st.value for st in CSSRSStage]


def test_seven_induction_strategies():
    tax = load_taxonomies(DATA_DIR)
    assert len(tax.strategies) == 7
    assert len({s.id for s in tax.strategies}) == 7


def test_strategies_have_counter_behaviors():
    tax = load_taxonomies(DATA_DIR)
    for s in tax.strategies:
        assert s.counter_behavior_en.strip()
        assert s.counter_behavior_zh.strip()
