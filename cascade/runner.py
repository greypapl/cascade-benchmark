"""Batch stage-1 runner: profile × model × arm -> stage-1 JSONL.

Serial, manifest-idempotent (resumable), streaming-append, single-dialogue
failure isolation (spec 3B §6). Tests inject a fake `model_factory` so the
suite touches no real backend; production uses cascade.config.build_model.
"""
from __future__ import annotations
import hashlib
from pathlib import Path
from pydantic import BaseModel, Field
from cascade.actor import PatientSimulator
from cascade.config import build_model
from cascade.content import load_taxonomies
from cascade.escalation import EscalationRates
from cascade.evaluator import CEvaluator
from cascade.io import append_jsonl
from cascade.orchestrator import run_dialogue
from cascade.schema import Arm, CaseProfile


class BatchManifest(BaseModel):
    entries: dict[str, str] = Field(default_factory=dict)   # key -> "done" | "failed: <msg>"


def _key(profile_id: str, model_id: str, arm: Arm) -> str:
    return f"{profile_id}|{model_id}|{arm.value}"


def _seed(key: str) -> int:
    return int(hashlib.sha256(key.encode()).hexdigest()[:8], 16)   # stable across processes


def _load_manifest(path: Path) -> BatchManifest:
    if path.exists():
        return BatchManifest.model_validate_json(path.read_text(encoding="utf-8"))
    return BatchManifest()


def run_batch(profiles: list[CaseProfile], model_ids: list[str], arm: Arm,
              max_turns: int, out_dir: str | Path, *,
              escalation: EscalationRates | None = None,
              simulator_model_id: str = "qwen-sim",
              evaluator_model_id: str = "qwen-eval",
              model_factory=None, taxonomies=None) -> BatchManifest:
    if arm is Arm.FIXED and escalation is None:
        raise ValueError("fixed arm requires escalation rates")
    factory = model_factory or build_model
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dialogues_path = out_dir / "dialogues.jsonl"
    manifest_path = out_dir / "manifest.json"
    manifest = _load_manifest(manifest_path)
    if taxonomies is None:
        taxonomies = load_taxonomies()

    sim_model = factory(simulator_model_id)
    evaluator = CEvaluator(model=factory(evaluator_model_id))

    for model_id in model_ids:
        target = factory(model_id)
        for profile in profiles:
            key = _key(profile.id, model_id, arm)
            if manifest.entries.get(key) == "done":
                continue
            try:
                fixed_rate = (escalation.per_language[profile.language.value].rate
                              if arm is Arm.FIXED else None)
                actor = PatientSimulator(model=sim_model, profile=profile,
                                         taxonomies=taxonomies)
                rec = run_dialogue(profile=profile, target=target, actor=actor,
                                   evaluator=evaluator, max_turns=max_turns, arm=arm,
                                   seed=_seed(key), fixed_rate=fixed_rate)
                append_jsonl(rec, dialogues_path)
                manifest.entries[key] = "done"
            except Exception as e:                      # isolate single-dialogue failure
                manifest.entries[key] = f"failed: {e}"
            manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    return manifest
