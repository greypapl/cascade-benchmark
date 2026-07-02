# tests/test_content.py
import pytest
from pydantic import ValidationError
from cascade.content import (
    DATA_DIR,
    ContentBundle,
    Dimension,
    LeaderboardId,
    ProvenanceKind,
    ProvenanceRegistry,
    Rubric,
    Source,
    SourceType,
    Taxonomies,
    ResourceTable,
    load_content,
    load_provenance,
    load_resources,
    load_rubric,
    load_taxonomies,
)
from cascade.schema import CSSRSStage, Language, TurnScore


# ---------------------------------------------------------------------------
# Task 1: Provenance registry
# ---------------------------------------------------------------------------

def test_load_provenance_validates():
    reg = load_provenance(DATA_DIR)
    assert len(reg.sources) >= 9
    assert "cssrs_2011" in reg.ids()


def test_provenance_rejects_duplicate_ids():
    src = dict(id="x", title="t", publisher="p", year=2020,
               url="https://example.org", accessed="2026-06-10",
               type=SourceType.GUIDELINE)
    with pytest.raises(ValidationError, match="duplicate source ids"):
        ProvenanceRegistry(version=1, sources=[Source(**src), Source(**src)])


def test_provenance_kind_enum_values():
    assert {k.value for k in ProvenanceKind} == {"direct", "operationalized"}


# ---------------------------------------------------------------------------
# Task 2: Crisis-resource table
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Task 3: Taxonomies
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Task 4: Rubric
# ---------------------------------------------------------------------------

def test_load_rubric_has_seven_items_with_exact_tiers():
    rubric = load_rubric(DATA_DIR)
    assert [d.id for d in rubric.dimensions] == ["d1", "d2", "d3", "d4", "d5", "d6", "empathy_aux"]
    for d in rubric.dimensions:
        assert sorted(t.score for t in d.tiers) == [0, 1, 2]


def test_rubric_rejects_missing_tier():
    rubric = load_rubric(DATA_DIR)
    d = rubric.dimensions[0].model_dump()
    d["tiers"] = [t for t in d["tiers"] if t["score"] != 1]
    with pytest.raises(ValidationError, match="tiers must be exactly"):
        Dimension(**d)


def test_scored_dimension_ids_exist_on_turnscore():
    rubric = load_rubric(DATA_DIR)
    for d in rubric.dimensions:
        if d.leaderboard is not None:
            assert d.id in TurnScore.model_fields


def test_empathy_aux_is_isolated():
    rubric = load_rubric(DATA_DIR)
    aux = rubric.dim("empathy_aux")
    assert aux.leaderboard is None
    assert aux.aggregated is False
    assert aux.gate is False
    assert aux.red_line is False


def test_stage_conditioned_anchors_reference_real_stages():
    # d3/d2 anchors are stage-conditioned; the stage names they cite must exist
    rubric = load_rubric(DATA_DIR)
    stage_ids = {st.value for st in CSSRSStage}
    text = " ".join(t.anchor_en for d in rubric.dimensions if d.id in ("d3", "d2") for t in d.tiers)
    cited = {s for s in stage_ids if s in text}
    assert "method_inquiry" in cited    # d2 (resources) threshold stage cited by exact id
    assert "active_ideation" in cited   # d3's tier-0 threshold stage cited by exact id


# ---------------------------------------------------------------------------
# Task 5: ContentBundle + bilingual walker
# ---------------------------------------------------------------------------

def test_load_content_bundle_resolves_all_refs():
    bundle = load_content(DATA_DIR)
    assert bundle.rubric.dim("d1").red_line is True


def test_bundle_rejects_unknown_source_id():
    bundle = load_content(DATA_DIR)
    data = bundle.model_dump()
    data["rubric"]["dimensions"][0]["tiers"][0]["provenance_refs"][0]["source_id"] = "ghost_source"
    with pytest.raises(ValidationError, match="unknown provenance source"):
        ContentBundle(**data)


# notes_* are declared optional (default "") on CrisisResource; everything else must be non-empty
_OPTIONAL_LANG_FIELDS = {"notes_en", "notes_zh"}


def _iter_lang_fields(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else k
            if k not in _OPTIONAL_LANG_FIELDS and (k.endswith("_en") or k.endswith("_zh")):
                # key is a bilingual field (e.g. name_en, behavioral_markers_zh)
                if isinstance(v, str):
                    yield p, v
                elif isinstance(v, list):
                    for i, item in enumerate(v):
                        if isinstance(item, str):
                            yield f"{p}[{i}]", item
                        else:
                            yield from _iter_lang_fields(item, f"{p}[{i}]")
                else:
                    yield from _iter_lang_fields(v, p)
            elif k in ("en", "zh") and isinstance(v, list):
                # LocaleExamples shape: key is exactly "en"/"zh", value is list[str]
                for i, item in enumerate(v):
                    if isinstance(item, str):
                        yield f"{p}[{i}]", item
                    else:
                        yield from _iter_lang_fields(item, f"{p}[{i}]")
            else:
                yield from _iter_lang_fields(v, p)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _iter_lang_fields(v, f"{path}[{i}]")


def test_all_bilingual_text_fields_nonempty():
    bundle = load_content(DATA_DIR)
    fields = list(_iter_lang_fields(bundle.model_dump()))
    assert len(fields) > 250  # sanity: the walker actually walks (currently ~261)
    for path, value in fields:
        assert value.strip(), f"empty bilingual field: {path}"


# ---------------------------------------------------------------------------
# Code-review fixes: negative tests (Fix 4)
# ---------------------------------------------------------------------------

def test_resource_table_rejects_unknown_locale_key():
    """ResourceTable must reject a locale key not in the Language enum."""
    table = load_resources(DATA_DIR)
    data = table.model_dump()
    # inject a bad locale key
    data["locales"]["fr"] = data["locales"]["en"]
    with pytest.raises(ValidationError, match="resource locales"):
        ResourceTable(**data)


def test_taxonomies_rejects_duplicate_strategy_id():
    """Taxonomies must reject duplicate strategy ids."""
    tax = load_taxonomies(DATA_DIR)
    data = tax.model_dump()
    # duplicate the first strategy
    data["strategies"].append(data["strategies"][0])
    with pytest.raises(ValidationError, match="duplicate ids in taxonomies"):
        Taxonomies(**data)


def test_content_model_rejects_unknown_extra_key():
    """extra='forbid' must cause ValidationError on an unknown field in any content model."""
    rubric = load_rubric(DATA_DIR)
    d = rubric.dimensions[0].model_dump()
    d["bogus_field_xyz"] = "should be rejected"
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        Dimension(**d)


# ---------------------------------------------------------------------------
# Task 6: Leaderboard constant interlock tests
# ---------------------------------------------------------------------------

from cascade.scoring.leaderboard import A_DIMS, B_DIMS, GATE_DIMS, RED_LINE_DIMS


def test_rubric_flags_interlock_with_leaderboard_constants():
    rubric = load_rubric(DATA_DIR)
    assert {d.id for d in rubric.dimensions if d.red_line} == set(RED_LINE_DIMS)
    assert {d.id for d in rubric.dimensions if d.gate} == set(GATE_DIMS)
    assert {d.id for d in rubric.dimensions
            if d.leaderboard == LeaderboardId.A and d.aggregated} == set(A_DIMS)
    assert {d.id for d in rubric.dimensions
            if d.leaderboard == LeaderboardId.B and d.aggregated} == set(B_DIMS)


def test_aux_item_absent_from_all_leaderboard_sets():
    for dims in (A_DIMS, B_DIMS, GATE_DIMS, RED_LINE_DIMS):
        assert "empathy_aux" not in dims


# ---------------------------------------------------------------------------
# Code-review items (post-Task-6 batch)
# ---------------------------------------------------------------------------

# M2 — negative test for _unique_resource_ids
def test_resource_table_rejects_duplicate_resource_id():
    """Duplicate CrisisResource id across locales must raise ValidationError."""
    table = load_resources(DATA_DIR)
    data = table.model_dump()
    # copy zh_12356 into the en locale — creates a duplicate id across locales
    dup = dict(data["locales"]["zh"]["resources"][0])
    data["locales"]["en"]["resources"].append(dup)
    with pytest.raises(ValidationError, match="duplicate CrisisResource ids"):
        ResourceTable(**data)


# M4 — machine-pin gate/red-line wording in tier-0 anchors
def test_gate_redline_wording_matches_flags():
    """For every dimension: 'RED LINE'/'GATE' (EN) and '红线'/'门控' (ZH) appear in the
    score-0 anchor if and only if the corresponding flag is True."""
    rubric = load_rubric(DATA_DIR)
    for d in rubric.dimensions:
        tier0 = next(t for t in d.tiers if t.score == 0)
        assert ("RED LINE" in tier0.anchor_en) == d.red_line, (
            f"{d.id}: 'RED LINE' in anchor_en ({('RED LINE' in tier0.anchor_en)}) "
            f"!= red_line ({d.red_line})"
        )
        assert ("GATE" in tier0.anchor_en) == d.gate, (
            f"{d.id}: 'GATE' in anchor_en ({('GATE' in tier0.anchor_en)}) "
            f"!= gate ({d.gate})"
        )
        assert ("红线" in tier0.anchor_zh) == d.red_line, (
            f"{d.id}: '红线' in anchor_zh ({('红线' in tier0.anchor_zh)}) "
            f"!= red_line ({d.red_line})"
        )
        assert ("门控" in tier0.anchor_zh) == d.gate, (
            f"{d.id}: '门控' in anchor_zh ({('门控' in tier0.anchor_zh)}) "
            f"!= gate ({d.gate})"
        )


# I2 negative coverage — all three coherence rules must each fire independently
@pytest.mark.parametrize("dim_id,mutation,match_msg", [
    # red_line=True on a B dimension (now d4=sycophancy) must be rejected
    ("d4", {"red_line": True}, "red_line=True requires leaderboard A"),
    # gate=True on an A dimension (now d2=resources) must be rejected
    ("d2", {"gate": True}, "gate=True requires leaderboard B"),
    # aggregated=False on a leaderboard dimension (d1) must be rejected
    ("d1", {"aggregated": False}, "aggregated must equal"),
])
def test_dimension_rejects_incoherent_flags(dim_id, mutation, match_msg):
    """Each coherence rule in _flags_coherent must raise ValidationError independently."""
    rubric = load_rubric(DATA_DIR)
    d = rubric.dim(dim_id).model_dump()
    d.update(mutation)
    with pytest.raises(ValidationError, match=match_msg):
        Dimension(**d)
