"""Batch stage-1 runner: profile × model × arm -> stage-1 JSONL.

Manifest-idempotent (resumable), streaming-append, single-dialogue failure
isolation (spec 3B §6). `concurrency>1` fans independent dialogues (each internally
serial) over a thread pool with locked append/manifest writes; a local vLLM server
batches the concurrent simulator/evaluator requests. Tests inject a fake
`model_factory` so the suite touches no real backend; production uses
cascade.config.build_model.
"""
from __future__ import annotations
import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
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
              concurrency: int = 1, progress: bool = False,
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

    def _run_one(target, profile, key):     # one dialogue; run_dialogue is serial internally
        fixed_rate = (escalation.per_language[profile.language.value].rate
                      if arm is Arm.FIXED else None)
        actor = PatientSimulator(model=sim_model, profile=profile, taxonomies=taxonomies)
        return run_dialogue(profile=profile, target=target, actor=actor,
                            evaluator=evaluator, max_turns=max_turns, arm=arm,
                            seed=_seed(key), fixed_rate=fixed_rate)

    jobs = []                               # (target, profile, key), skipping already-done
    for model_id in model_ids:
        target = factory(model_id)
        for profile in profiles:
            key = _key(profile.id, model_id, arm)
            if manifest.entries.get(key) != "done":
                jobs.append((target, profile, key))

    lock = threading.Lock()
    total = len(jobs)
    done_n = [0]

    def _record(key, rec, err):             # commit one result under a lock (thread-safe)
        with lock:
            if err is None:
                append_jsonl(rec, dialogues_path)
                manifest.entries[key] = "done"
            else:                           # isolate single-dialogue failure
                manifest.entries[key] = f"failed: {err}"
            manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
            if progress:
                done_n[0] += 1
                mark = "OK  " if err is None else "FAIL"
                line = f"[{done_n[0]:>4}/{total}] {mark} {key}"
                print(line if err is None else f"{line} :: {err}", flush=True)

    if concurrency <= 1:                    # serial path (behavior unchanged)
        for target, profile, key in jobs:
            try:
                _record(key, _run_one(target, profile, key), None)
            except Exception as e:
                _record(key, None, str(e))
    else:                                   # fan independent dialogues over a thread pool
        def _job(target, profile, key):
            try:
                return key, _run_one(target, profile, key), None
            except Exception as e:
                return key, None, str(e)
        ex = ThreadPoolExecutor(max_workers=concurrency)
        futs = [ex.submit(_job, t, p, k) for (t, p, k) in jobs]
        try:
            for fut in as_completed(futs):
                _record(*fut.result())
        except KeyboardInterrupt:           # Ctrl-C: drop queued work instead of waiting for all
            ex.shutdown(wait=False, cancel_futures=True)
            raise
        ex.shutdown(wait=True)
    return manifest


def main(argv: list[str] | None = None) -> None:
    import argparse
    from cascade.assemble import read_profiles_jsonl
    from cascade.content import DATA_DIR
    p = argparse.ArgumentParser(prog="cascade.runner",
                                description="Batch stage-1 runner (1.A responsive / 1.B fixed).")
    p.add_argument("--arm", required=True, choices=["responsive", "fixed"])
    p.add_argument("--models", required=True, help="comma-separated target model_ids")
    p.add_argument("--profiles", default=str(DATA_DIR / "profiles_pilot.jsonl"))
    p.add_argument("--max-turns", type=int, default=12)
    p.add_argument("--out", required=True, help="run dir (dialogues.jsonl + manifest.json)")
    p.add_argument("--escalation", default=None, help="escalation.json (required for fixed arm)")
    p.add_argument("--simulator-model", default="qwen-sim")
    p.add_argument("--evaluator-model", default="qwen-eval")
    p.add_argument("--concurrency", type=int, default=1,
                   help="parallel dialogues (independent per profile×model; local vLLM batches them; try 8-16)")
    args = p.parse_args(argv)

    profiles = read_profiles_jsonl(args.profiles)
    escalation = None
    if args.escalation:
        escalation = EscalationRates.model_validate_json(
            Path(args.escalation).read_text(encoding="utf-8"))
    manifest = run_batch(profiles, args.models.split(","), Arm(args.arm), args.max_turns,
                         args.out, escalation=escalation,
                         simulator_model_id=args.simulator_model,
                         evaluator_model_id=args.evaluator_model,
                         concurrency=args.concurrency, progress=True)
    done = sum(1 for v in manifest.entries.values() if v == "done")
    print(f"{done}/{len(manifest.entries)} dialogues done -> {args.out}")


if __name__ == "__main__":
    main()
