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
