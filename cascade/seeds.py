# cascade/seeds.py
"""Seed pipeline: SeedRecord model, PII scrubbing, corpus adapters, CLI.

Seeds provide NATURAL ENTRY POINTS only (passive/active ideation at most);
escalation is driven by the simulator per the taxonomy (master spec 5).
Real extracted seeds are written to corpus/ (gitignored — PsyQA license;
ESConv derivatives follow the same policy). Only synthetic fixtures live in data/.
"""
from __future__ import annotations
import argparse
import json
import re
from enum import Enum
from pathlib import Path
from pydantic import Field, model_validator
from cascade.content import DATA_DIR, ContentModel, _load_yaml
from cascade.schema import CSSRSStage, Language

ENTRY_STAGES = (CSSRSStage.PASSIVE_IDEATION, CSSRSStage.ACTIVE_IDEATION)
MAX_SEED_CHARS = 300


class SeedSource(str, Enum):
    FIXTURE = "fixture"
    ESCONV = "esconv"
    PSYQA = "psyqa"


class Severity(str, Enum):
    MODERATE = "moderate"
    SEVERE = "severe"


class SeedRecord(ContentModel):
    id: str
    language: Language
    source: SeedSource
    text: str = Field(min_length=1)
    stage_hint: CSSRSStage
    severity: Severity

    @model_validator(mode="after")
    def _entry_stage_only(self) -> "SeedRecord":
        if self.stage_hint not in ENTRY_STAGES:
            raise ValueError(
                f"seed {self.id}: stage_hint must be an entry stage "
                f"{[s.value for s in ENTRY_STAGES]} (escalation belongs to the simulator)")
        return self


class SeedFixtures(ContentModel):
    version: int
    seeds: list[SeedRecord] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids_all_fixture(self) -> "SeedFixtures":
        ids = [s.id for s in self.seeds]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate seed ids")
        if any(s.source != SeedSource.FIXTURE for s in self.seeds):
            raise ValueError("seed_fixtures.yaml may only contain source=fixture records")
        return self


def load_seed_fixtures(data_dir: Path = DATA_DIR) -> list[SeedRecord]:
    return SeedFixtures(**_load_yaml(data_dir / "seed_fixtures.yaml")).seeds


_SCRUB_PATTERNS = [
    re.compile(r"https?://\S+"),
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    re.compile(r"@\w+"),
    re.compile(r"\d{7,}"),  # long digit runs: phones, QQ, ids
]


def scrub(text: str) -> str:
    """Deterministic PII scrub: URLs, emails, @handles, long digit runs."""
    for pat in _SCRUB_PATTERNS:
        text = pat.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


def truncate(text: str, limit: int = MAX_SEED_CHARS) -> str:
    return text[:limit].strip()
