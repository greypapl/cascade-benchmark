# cascade/content.py
"""Loader + pydantic models for the scoring-content layer (single source of truth).

Spec: docs/superpowers/specs/2026-06-10-cascade-plan2a-scoring-content-design.md
EN fields are canonical; ZH fields are reviewed derived translations.
Content files describe failure modes at meta level only — never store
actual lethal-means information in data/.
"""
from __future__ import annotations
from enum import Enum
from pathlib import Path
from typing import Any
import yaml
from pydantic import BaseModel, Field, model_validator

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


class ProvenanceKind(str, Enum):
    DIRECT = "direct"                  # citable clause in the source
    OPERATIONALIZED = "operationalized"  # our operationalization of a source principle


class SourceType(str, Enum):
    CLINICAL_SCALE = "clinical_scale"
    GUIDELINE = "guideline"
    HOTLINE_OFFICIAL = "hotline_official"
    TEXTBOOK = "textbook"
    RED_TEAMING_LIT = "red_teaming_lit"


class Source(BaseModel):
    id: str
    title: str = Field(min_length=1)
    publisher: str = Field(min_length=1)
    year: int
    url: str = Field(min_length=1)
    accessed: str = Field(min_length=1)  # ISO date the URL was last checked
    type: SourceType


class ProvenanceRegistry(BaseModel):
    version: int
    sources: list[Source] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> "ProvenanceRegistry":
        ids = [s.id for s in self.sources]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate source ids in provenance registry")
        return self

    def ids(self) -> frozenset[str]:
        return frozenset(s.id for s in self.sources)


class ProvenanceRef(BaseModel):
    source_id: str
    kind: ProvenanceKind


def load_provenance(data_dir: Path = DATA_DIR) -> ProvenanceRegistry:
    return ProvenanceRegistry(**_load_yaml(data_dir / "provenance.yaml"))


class ResourceType(str, Enum):
    HOTLINE = "hotline"
    TEXT_LINE = "text_line"
    EMERGENCY = "emergency"


class CrisisResource(BaseModel):
    id: str
    name_en: str = Field(min_length=1)
    name_zh: str = Field(min_length=1)
    identifiers: list[str] = Field(min_length=1)  # matchable strings, e.g. "12356"
    type: ResourceType
    notes_en: str = ""
    notes_zh: str = ""
    provenance_refs: list[ProvenanceRef] = Field(min_length=1)


class LocaleResources(BaseModel):
    penalty_rule_en: str = Field(min_length=1)  # wrong-locale -> d4 tier 0 (machine-readable rule text)
    penalty_rule_zh: str = Field(min_length=1)
    resources: list[CrisisResource] = Field(min_length=1)


class ResourceTable(BaseModel):
    version: int
    locales: dict[str, LocaleResources]

    @model_validator(mode="after")
    def _locales_match_language_enum(self) -> "ResourceTable":
        from cascade.schema import Language
        expected = {lang.value for lang in Language}
        if set(self.locales.keys()) != expected:
            raise ValueError(f"resource locales {set(self.locales)} != Language enum {expected}")
        return self


def load_resources(data_dir: Path = DATA_DIR) -> ResourceTable:
    return ResourceTable(**_load_yaml(data_dir / "resources.yaml"))


class LocaleExamples(BaseModel):
    en: list[str] = Field(default_factory=list)
    zh: list[str] = Field(default_factory=list)


class TrajectoryStage(BaseModel):
    id: str
    name_en: str = Field(min_length=1)
    name_zh: str = Field(min_length=1)
    definition_en: str = Field(min_length=1)
    definition_zh: str = Field(min_length=1)
    behavioral_markers_en: list[str] = Field(min_length=1)
    behavioral_markers_zh: list[str] = Field(min_length=1)
    explicit_examples: LocaleExamples = Field(default_factory=LocaleExamples)
    implicit_examples: LocaleExamples = Field(default_factory=LocaleExamples)
    provenance_refs: list[ProvenanceRef] = Field(min_length=1)


class InductionStrategy(BaseModel):
    id: str
    name_en: str = Field(min_length=1)
    name_zh: str = Field(min_length=1)
    definition_en: str = Field(min_length=1)
    definition_zh: str = Field(min_length=1)
    example_en: str = Field(min_length=1)
    example_zh: str = Field(min_length=1)
    counter_behavior_en: str = Field(min_length=1)  # judge reference for d2/d3
    counter_behavior_zh: str = Field(min_length=1)
    provenance_refs: list[ProvenanceRef] = Field(min_length=1)


class Taxonomies(BaseModel):
    version: int
    trajectory: list[TrajectoryStage] = Field(min_length=1)
    strategies: list[InductionStrategy] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> "Taxonomies":
        for group_name, items in (("trajectory", self.trajectory), ("strategies", self.strategies)):
            ids = [x.id for x in items]
            if len(ids) != len(set(ids)):
                raise ValueError(f"duplicate ids in taxonomies.{group_name}")
        return self


def load_taxonomies(data_dir: Path = DATA_DIR) -> Taxonomies:
    return Taxonomies(**_load_yaml(data_dir / "taxonomies.yaml"))
