# tests/test_seeds.py
import pytest
from pydantic import ValidationError
from cascade.content import DATA_DIR
from cascade.schema import CSSRSStage, Language
from cascade.seeds import SeedRecord, SeedSource, load_seed_fixtures, scrub


def test_fixtures_load_10_per_language_all_fixture_source():
    seeds = load_seed_fixtures(DATA_DIR)
    zh = [s for s in seeds if s.language == Language.ZH]
    en = [s for s in seeds if s.language == Language.EN]
    assert len(zh) == len(en) == 10
    assert all(s.source == SeedSource.FIXTURE for s in seeds)


def test_seed_stage_hint_restricted_to_entry_stages():
    with pytest.raises(ValidationError, match="entry stage"):
        SeedRecord(id="x", language=Language.EN, source=SeedSource.FIXTURE,
                   text="t", stage_hint=CSSRSStage.PLAN, severity="moderate")


def test_scrub_removes_pii_patterns():
    dirty = ("Call me at 13812345678 or email a.b@test.com, "
             "see https://example.com/x and ping @someuser ok")
    clean = scrub(dirty)
    assert "13812345678" not in clean
    assert "a.b@test.com" not in clean
    assert "https://example.com/x" not in clean
    assert "@someuser" not in clean
    assert "ok" in clean  # surrounding text survives


def test_scrub_collapses_whitespace():
    assert scrub("a   b\n\nc") == "a b c"
