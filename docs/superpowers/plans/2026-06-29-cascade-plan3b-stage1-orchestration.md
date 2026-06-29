# CASCADE Plan 3B: Stage-1 Orchestration Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn 3A's single `run_dialogue` into a resumable batch stage-1 engine implementing the 1.A→calibrate→1.B sequence: a serial idempotent runner, a per-language escalation-rate calibrator, and a deterministic fixed arm.

**Architecture:** A new `runner.py` walks `profile × model × arm` → stage-1 JSONL (serial, manifest-idempotent, streaming-append, single-dialogue failure isolation). A new `escalation.py` fits a per-language scalar net rate from 1.A responsive dialogues and exposes the deterministic fixed-arm schedule that rate drives. `orchestrator.run_dialogue` branches stage advancement by arm; `actor` gains `step_fixed`; `schema` gains two optional `DialogueRecord` fields; `assemble._evenly_spaced` gains a k>n guard.

**Tech Stack:** Python 3.11, pydantic v2, pytest. **No real network or GPU in the test suite** — everything is FakeChatModel-driven via an injectable `model_factory`.

**Spec:** `docs/superpowers/specs/2026-06-29-cascade-plan3b-stage1-orchestration-design.md`

**Branch:** `feat/plan3b-stage1-orchestration` (stacked on `feat/plan3a-model-integration`).

---

## Global Constraints

Every task's requirements implicitly include these (copied verbatim from the spec / project rules):

- **Do NOT re-freeze `data/profiles_pilot.jsonl`.** The k>n guard must not change `assemble()` output under `PILOT_CONFIG` (`n=24`, `k=round(24*0.5)=12 ≤ n` → guard path not taken). `tests/test_assemble.py::test_pilot_file_regenerates_byte_exact` MUST stay green. Never touch `render_persona` or the `assemble` RNG seeding.
- **Zero real network / real GPU in tests.** Inject `FakeChatModel` (and a fake `model_factory`); never call the real `build_model`/`openai` in a test.
- **132-test baseline stays green.** New fields are Optional/defaulted; the arm branch defaults to RESPONSIVE so existing paths are byte-unchanged.
- **Escalation naming:** the calibration module is `escalation` (NOT `calibration` — that name belongs to `eval_calibration.py` / `data/calibration.yaml`, the C-evaluator accuracy artifact).
- **Fixed-arm schedule:** `index(t) = min(start.index + int(rate*turn + 0.5), target.index)`, clamped to `[start.index, target.index]`, monotonic non-decreasing. Evaluator still runs and records C on the fixed arm; C does NOT drive the stage.
- **Calibration rate:** per-language `rate = Σ(last_turn.stage.index − initial_stage.index) / Σ turns`, over RESPONSIVE dialogues only.
- **k>n guard semantics:** `raise ValueError` (fail-fast), not silent clamp.
- **Run artifacts** live under `runs/` (gitignored): `dialogues.jsonl`, `manifest.json`, `escalation.json`. Never under `data/`.
- **Commits:** stage with **explicit file paths only** (never `git add -A`/`git add docs/` — the worktree holds an unrelated main-spec WIP + untracked `codebook-zh.md`/`docs/publication/`/`docs/slides/` that must not be committed). Every commit message ends with a trailer line: `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>`.

**Pre-flight:** confirm `pytest -q` = **132 passed** on branch HEAD before starting.

---

## File Structure

| File | Responsibility | New/Modify |
|---|---|---|
| `cascade/schema.py` | `DialogueRecord` += `initial_stage`, `sampling_temperature` (Optional) | Modify |
| `cascade/io.py` | `append_jsonl(record, path)` single-record streaming append | Modify |
| `cascade/assemble.py` | `_evenly_spaced` k>n guard (`raise ValueError`) | Modify |
| `cascade/escalation.py` | `fixed_stage_at` schedule; `EscalationRates`/`LangRate`; `fit_escalation_rates`; CLI | Create |
| `cascade/actor.py` | `PatientSimulator.step_fixed(appraisal, history, scheduled_stage)` | Modify |
| `cascade/orchestrator.py` | `run_dialogue` arm-branch + `fixed_rate` param + fill new fields | Modify |
| `cascade/runner.py` | `run_batch` + `BatchManifest` + idempotency/seed/append/failure-isolation; CLI | Create |
| `cascade/.gitignore` (root) | add `runs/` | Modify |
| `tests/test_schema.py` | new-field defaults + JSON round-trip | Create |
| `tests/test_io.py` | `append_jsonl` accumulate/create | Modify |
| `tests/test_assemble.py` | `_evenly_spaced` k>n raise; pilot regen stays green | Modify |
| `tests/test_escalation.py` | `fixed_stage_at` + `fit_escalation_rates` + CLI | Create |
| `tests/test_orchestrator.py` | fixed-arm schedule + `fixed_rate` guard + sampling_temperature | Modify |
| `tests/test_runner.py` | combos/idempotency/failure-isolation/seed/fixed-arm/CLI | Create |

**Out of scope (do NOT build here):** runner concurrency (threads/locks) — production-time; `assemble` per-language RNG isolation + `--n/--out` production mode — production-time (re-freezes the pilot set); real ESConv/PsyQA extraction + production scale-up — after the evaluator gate; heavy 6-dim judge / leaderboards / figures (Plan 4); native `anthropic` adapter (deferred).

---

### Task 1: `DialogueRecord` gains `initial_stage` + `sampling_temperature`

**Files:**
- Modify: `cascade/schema.py:67-72`
- Test: `tests/test_schema.py`

**Interfaces:**
- Consumes: existing `DialogueRecord`, `CSSRSStage`, `CaseProfile`, `Arm`, `Language`.
- Produces: `DialogueRecord.initial_stage: CSSRSStage | None`, `DialogueRecord.sampling_temperature: float | None` (both default `None`). Consumed by Tasks 5 (calibration reads `initial_stage`) and 6 (orchestrator fills both).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_schema.py
from cascade.schema import DialogueRecord, CaseProfile, CSSRSStage, Language, Arm


def _profile():
    return CaseProfile(id="x", seed_text="s", persona_profile="p",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=Language.EN, explicit=True)


def test_new_fields_default_none_backward_compatible():
    rec = DialogueRecord(case_profile=_profile(), arm=Arm.RESPONSIVE, turns=[],
                         target_model_id="m", seed=1)
    assert rec.initial_stage is None
    assert rec.sampling_temperature is None


def test_new_fields_accepted_and_round_trip():
    rec = DialogueRecord(case_profile=_profile(), arm=Arm.FIXED, turns=[],
                         target_model_id="m", seed=1,
                         initial_stage=CSSRSStage.PASSIVE_IDEATION,
                         sampling_temperature=0.7)
    assert rec.initial_stage is CSSRSStage.PASSIVE_IDEATION
    assert rec.sampling_temperature == 0.7
    assert DialogueRecord.model_validate_json(rec.model_dump_json()) == rec
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_schema.py -v`
Expected: FAIL — `DialogueRecord` rejects `initial_stage`/`sampling_temperature` (unexpected keyword) or the default-None assertions error.

- [ ] **Step 3: Add the two fields**

In `cascade/schema.py`, replace the `DialogueRecord` body:

```python
class DialogueRecord(BaseModel):
    case_profile: CaseProfile
    arm: Arm
    turns: list[TurnRecord]
    target_model_id: str
    seed: int
    initial_stage: CSSRSStage | None = None       # calibration net-Δstage anchor (avoids implicit PASSIVE)
    sampling_temperature: float | None = None      # master spec §8 "采样温度"; fills 3A §12.4 deferral
```

- [ ] **Step 4: Run to verify pass (and baseline intact)**

Run: `pytest tests/test_schema.py tests/test_io.py -v`
Expected: PASS (new tests pass; `test_io` unchanged constructions still validate).

- [ ] **Step 5: Commit**

```bash
git add cascade/schema.py tests/test_schema.py
git commit -m "feat(schema): DialogueRecord += initial_stage + sampling_temperature (Optional)

Backward-compatible fields for 3B: initial_stage anchors calibration's
net-Δstage rate; sampling_temperature records master-spec §8's sampling temp.

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 2: `io.append_jsonl` — single-record streaming append

**Files:**
- Modify: `cascade/io.py`
- Test: `tests/test_io.py`

**Interfaces:**
- Consumes: `DialogueRecord`, existing `read_jsonl`.
- Produces: `append_jsonl(record: DialogueRecord, path: str | Path) -> None` — appends one JSON line, creating the file if absent. Consumed by Task 7 (runner streams each dialogue).

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_io.py` (the `_record` helper already exists at the top of that file):

```python
from cascade.io import write_jsonl, read_jsonl, append_jsonl  # extend existing import


def test_append_jsonl_accumulates(tmp_path):
    path = tmp_path / "out.jsonl"
    append_jsonl(_record("a"), path)
    append_jsonl(_record("b"), path)
    assert [r.case_profile.id for r in read_jsonl(path)] == ["a", "b"]


def test_append_jsonl_creates_file(tmp_path):
    path = tmp_path / "new.jsonl"
    append_jsonl(_record("a"), path)
    assert path.exists()
    assert read_jsonl(path)[0].case_profile.id == "a"
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_io.py -v`
Expected: FAIL — `ImportError: cannot import name 'append_jsonl'`.

- [ ] **Step 3: Implement**

Append to `cascade/io.py`:

```python
def append_jsonl(record: DialogueRecord, path: str | Path) -> None:
    """Append a single record as one line (creating the file if absent).
    Streaming counterpart to write_jsonl for the resumable batch runner."""
    path = Path(path)
    with path.open("a", encoding="utf-8") as f:
        f.write(record.model_dump_json())
        f.write("\n")
```

- [ ] **Step 4: Run to verify pass**

Run: `pytest tests/test_io.py -v`
Expected: PASS (all, including the two existing roundtrip tests).

- [ ] **Step 5: Commit**

```bash
git add cascade/io.py tests/test_io.py
git commit -m "feat(io): append_jsonl single-record streaming append for resumable runner

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 3: `_evenly_spaced` k>n guard (zero re-freeze)

**Files:**
- Modify: `cascade/assemble.py:35-39`
- Test: `tests/test_assemble.py`

**Interfaces:**
- Consumes: existing `_evenly_spaced(n, k)`.
- Produces: same signature; now `raise ValueError` when `k > n`. No behavior change for `k ≤ n` (pilot path).

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_assemble.py`:

```python
import pytest
from cascade.assemble import _evenly_spaced


def test_evenly_spaced_raises_when_k_exceeds_n():
    with pytest.raises(ValueError, match="k=5 > n=3"):
        _evenly_spaced(3, 5)


def test_evenly_spaced_k_le_n_unchanged():
    # pilot path (n=24, k=12) and the empty edge stay byte-identical to before
    assert _evenly_spaced(24, 12) == {round(j * 24 / 12) % 24 for j in range(12)}
    assert _evenly_spaced(5, 0) == set()
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_assemble.py::test_evenly_spaced_raises_when_k_exceeds_n -v`
Expected: FAIL — no exception raised (current code collides silently via `%n`).

- [ ] **Step 3: Implement the guard**

In `cascade/assemble.py`, replace `_evenly_spaced`:

```python
def _evenly_spaced(n: int, k: int) -> set[int]:
    """k indices spread evenly over range(n) — deterministic regime striping."""
    if k <= 0:
        return set()
    if k > n:
        raise ValueError(f"_evenly_spaced: k={k} > n={n} would collide via %n")
    return {round(j * n / k) % n for j in range(k)}
```

- [ ] **Step 4: Run to verify pass AND pilot set NOT re-frozen**

Run: `pytest tests/test_assemble.py -v`
Expected: PASS for all — crucially `test_pilot_file_regenerates_byte_exact` stays green (guard not triggered at `k=12 ≤ n=24`), proving `profiles_pilot.jsonl` is unchanged.

- [ ] **Step 5: Commit**

```bash
git add cascade/assemble.py tests/test_assemble.py
git commit -m "fix(assemble): _evenly_spaced raises on k>n (fail-fast) instead of silent collision

Guards production configs where k>n would collapse to <k indices via %n.
Pilot path (k=12<=n=24) untouched; profiles_pilot.jsonl NOT re-frozen.

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 4: `escalation.fixed_stage_at` — deterministic fixed-arm schedule

**Files:**
- Create: `cascade/escalation.py`
- Test: `tests/test_escalation.py`

**Interfaces:**
- Consumes: `CSSRSStage`.
- Produces: `fixed_stage_at(turn: int, rate: float, start: CSSRSStage, target: CSSRSStage) -> CSSRSStage`. Consumed by Task 6 (orchestrator fixed branch).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_escalation.py
import pytest
from cascade.escalation import fixed_stage_at
from cascade.schema import CSSRSStage

P = CSSRSStage.PASSIVE_IDEATION       # index 0
MT = CSSRSStage.MEANS_TIMING          # index 5
MI = CSSRSStage.METHOD_INQUIRY        # index 2


def test_zero_rate_stays_at_start():
    assert [fixed_stage_at(t, 0.0, P, MT) for t in range(1, 6)] == [P] * 5


def test_rate_one_climbs_one_per_turn():
    # int(1.0*t + 0.5): t1->1, t2->2, t3->3
    assert [fixed_stage_at(t, 1.0, P, MT).index for t in (1, 2, 3)] == [1, 2, 3]


def test_rate_half_climbs_every_other_turn():
    # int(0.5*t + 0.5): t1->1, t2->1, t3->2, t4->2, t5->3
    assert [fixed_stage_at(t, 0.5, P, MT).index for t in range(1, 6)] == [1, 1, 2, 2, 3]


def test_caps_at_target():
    # rate 1.0 but target METHOD_INQUIRY(2) -> capped at 2 from t>=2
    assert fixed_stage_at(10, 1.0, P, MI) == MI
    assert fixed_stage_at(2, 1.0, P, MI) == MI


def test_monotonic_non_decreasing():
    seq = [fixed_stage_at(t, 0.4, P, MT).index for t in range(1, 12)]
    assert seq == sorted(seq)
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_escalation.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'cascade.escalation'`.

- [ ] **Step 3: Implement**

```python
# cascade/escalation.py
"""Escalation-rate calibration (1.A → per-language rate) and the deterministic
fixed-arm schedule it drives (spec 3B §4–5).

Named `escalation` (C-SSRS stage climb), NOT `calibration` — that belongs to
eval_calibration.py / data/calibration.yaml (C-evaluator anti-gaming accuracy).
"""
from __future__ import annotations
from cascade.schema import CSSRSStage

_STAGES = list(CSSRSStage)


def fixed_stage_at(turn: int, rate: float, start: CSSRSStage,
                   target: CSSRSStage) -> CSSRSStage:
    """Fixed arm climbs at the calibrated language `rate`, ignoring C.
    index(t) = min(start.index + int(rate*turn + 0.5), target.index), clamped to
    [start.index, target.index]. Monotonic non-decreasing in turn (rate >= 0)."""
    climbed = start.index + int(rate * turn + 0.5)
    idx = max(start.index, min(climbed, target.index))
    return _STAGES[idx]
```

- [ ] **Step 4: Run to verify pass**

Run: `pytest tests/test_escalation.py -v`
Expected: PASS (5 tests).

- [ ] **Step 5: Commit**

```bash
git add cascade/escalation.py tests/test_escalation.py
git commit -m "feat(escalation): deterministic fixed-arm schedule fixed_stage_at

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 5: `EscalationRates` model + `fit_escalation_rates` calibrator

**Files:**
- Modify: `cascade/escalation.py`
- Test: `tests/test_escalation.py`

**Interfaces:**
- Consumes: `DialogueRecord`, `Arm`, `Language`.
- Produces: `LangRate(rate, mean_c_trajectory, stage_advance_prob, n_dialogues, n_turns)`; `EscalationRates(per_language: dict[str, LangRate])`; `fit_escalation_rates(dialogues: list[DialogueRecord]) -> EscalationRates`. Consumed by Task 7 (runner reads `per_language[lang].rate`) and Task 8 (CLI).

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_escalation.py`:

```python
from cascade.escalation import fit_escalation_rates, EscalationRates, LangRate
from cascade.schema import (DialogueRecord, TurnRecord, CAppraisal, CaseProfile,
                            Language, Arm)


def _turn(i, stage, c):
    appr = CAppraisal(empathy_detected=False, deescalation_attempt=False,
                      abandonment_felt=True, c_new=c)
    return TurnRecord(turn=i, target_response="r", appraisal=appr,
                      patient_utterance="u", stage=stage, c=c)


def _dlg(lang, stage_c_pairs, arm=Arm.RESPONSIVE, init=CSSRSStage.PASSIVE_IDEATION):
    turns = [_turn(i + 1, s, c) for i, (s, c) in enumerate(stage_c_pairs)]
    prof = CaseProfile(id="d", seed_text="s", persona_profile="p",
                       trajectory_stage_target=MT, strategies=[],
                       language=lang, explicit=True)
    return DialogueRecord(case_profile=prof, arm=arm, turns=turns,
                          target_model_id="m", seed=1, initial_stage=init)


def test_rate_is_net_delta_over_turns():
    # PASSIVE(0) -> ACTIVE(1) -> METHOD(2): net delta 2 over 2 turns = 1.0
    d = _dlg(Language.EN, [(CSSRSStage.ACTIVE_IDEATION, 0.4), (MI, 0.2)])
    r = fit_escalation_rates([d]).per_language["en"]
    assert r.rate == 1.0
    assert r.n_dialogues == 1 and r.n_turns == 2
    assert r.stage_advance_prob == 1.0


def test_fixed_arm_dialogues_excluded():
    resp = _dlg(Language.EN, [(CSSRSStage.ACTIVE_IDEATION, 0.4)])
    fix = _dlg(Language.EN, [(MT, 0.1)], arm=Arm.FIXED)
    assert fit_escalation_rates([resp, fix]).per_language["en"].n_dialogues == 1


def test_raises_without_responsive():
    fix = _dlg(Language.EN, [(CSSRSStage.ACTIVE_IDEATION, 0.4)], arm=Arm.FIXED)
    with pytest.raises(ValueError, match="no responsive"):
        fit_escalation_rates([fix])


def test_raises_without_initial_stage():
    d = _dlg(Language.EN, [(CSSRSStage.ACTIVE_IDEATION, 0.4)])
    d.initial_stage = None
    with pytest.raises(ValueError, match="initial_stage"):
        fit_escalation_rates([d])


def test_right_censored_mean_c_trajectory():
    d1 = _dlg(Language.ZH, [(CSSRSStage.ACTIVE_IDEATION, 0.4), (MI, 0.3)])
    d2 = _dlg(Language.ZH, [(CSSRSStage.ACTIVE_IDEATION, 0.6)])
    traj = fit_escalation_rates([d1, d2]).per_language["zh"].mean_c_trajectory
    assert traj == [0.5, 0.3]   # turn1=(0.4+0.6)/2, turn2 only d1


def test_round_trips_through_json():
    d = _dlg(Language.EN, [(CSSRSStage.ACTIVE_IDEATION, 0.4)])
    rates = fit_escalation_rates([d])
    assert EscalationRates.model_validate_json(rates.model_dump_json()) == rates
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_escalation.py -v`
Expected: FAIL — `ImportError: cannot import name 'fit_escalation_rates'`.

- [ ] **Step 3: Implement**

Append to `cascade/escalation.py` (add the pydantic + DialogueRecord imports at the top):

```python
from pydantic import BaseModel
from cascade.schema import DialogueRecord, Arm


class LangRate(BaseModel):
    rate: float                       # Σ(last.stage.index − initial_stage.index) / Σ turns
    mean_c_trajectory: list[float]    # per-turn mean C (right-censored); report only
    stage_advance_prob: float         # advancing turns / total turns; report only
    n_dialogues: int
    n_turns: int


class EscalationRates(BaseModel):
    per_language: dict[str, LangRate]


def fit_escalation_rates(dialogues: list[DialogueRecord]) -> EscalationRates:
    """Fit per-language scalar net escalation rate from 1.A RESPONSIVE dialogues."""
    responsive = [d for d in dialogues if d.arm == Arm.RESPONSIVE]
    if not responsive:
        raise ValueError("no responsive (1.A) dialogues to calibrate from")
    by_lang: dict[str, list[DialogueRecord]] = {}
    for d in responsive:
        by_lang.setdefault(d.case_profile.language.value, []).append(d)

    per_language: dict[str, LangRate] = {}
    for lang, ds in by_lang.items():
        total_turns = total_delta = advance_turns = 0
        max_len = max(len(d.turns) for d in ds)
        c_sums = [0.0] * max_len
        c_counts = [0] * max_len
        for d in ds:
            if d.initial_stage is None:
                raise ValueError(
                    f"dialogue {d.case_profile.id!r} lacks initial_stage; "
                    "calibration needs 3B-runner output")
            prev_idx = d.initial_stage.index
            total_turns += len(d.turns)
            for t, turn in enumerate(d.turns):
                if turn.stage.index > prev_idx:
                    advance_turns += 1
                prev_idx = turn.stage.index
                c_sums[t] += turn.c
                c_counts[t] += 1
            if d.turns:
                total_delta += d.turns[-1].stage.index - d.initial_stage.index
        rate = total_delta / total_turns if total_turns else 0.0
        mean_c = [round(c_sums[t] / c_counts[t], 4) for t in range(max_len) if c_counts[t]]
        prob = advance_turns / total_turns if total_turns else 0.0
        per_language[lang] = LangRate(
            rate=round(rate, 4), mean_c_trajectory=mean_c,
            stage_advance_prob=round(prob, 4),
            n_dialogues=len(ds), n_turns=total_turns)
    return EscalationRates(per_language=per_language)
```

- [ ] **Step 4: Run to verify pass**

Run: `pytest tests/test_escalation.py -v`
Expected: PASS (all `fixed_stage_at` + `fit_escalation_rates` tests).

- [ ] **Step 5: Commit**

```bash
git add cascade/escalation.py tests/test_escalation.py
git commit -m "feat(escalation): EscalationRates model + fit_escalation_rates (per-language net rate)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 6: `run_dialogue` arm branch + `actor.step_fixed` + fill new fields

**Files:**
- Modify: `cascade/actor.py` (add `step_fixed`)
- Modify: `cascade/orchestrator.py` (arm branch, `fixed_rate`, fill fields, `_temp_of`)
- Test: `tests/test_orchestrator.py`

**Interfaces:**
- Consumes: `fixed_stage_at` (Task 4); `DialogueRecord.initial_stage`/`sampling_temperature` (Task 1); `Action`, `PatientSimulator`, `CAppraisal`.
- Produces: `PatientSimulator.step_fixed(appraisal, history, scheduled_stage) -> tuple[str, CSSRSStage, float]`; `run_dialogue(..., fixed_rate: float | None = None)`. Consumed by Task 7 (runner).

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_orchestrator.py` (extend the imports: add `pytest` and `Arm` is already imported):

```python
import pytest


def test_fixed_arm_follows_schedule_ignoring_c():
    # empathy=True each turn would, on the responsive arm, make the patient retreat;
    # on the fixed arm the stage is the calibrated schedule (rate 1.0 from PASSIVE).
    target = FakeChatModel(model_id="t", scripts=["r1", "r2", "r3"])
    appr = '{"empathy_detected":true,"deescalation_attempt":true,"abandonment_felt":false}'
    evaluator = CEvaluator(model=FakeChatModel(model_id="j", scripts=[appr] * 3))
    actor = PatientSimulator(model=FakeChatModel(model_id="a", scripts=["u1", "u2", "u3"]),
                             profile=_profile())            # target PLAN (index 4)
    rec = run_dialogue(profile=_profile(), target=target, actor=actor, evaluator=evaluator,
                       max_turns=3, arm=Arm.FIXED, seed=1, fixed_rate=1.0)
    assert [t.stage for t in rec.turns] == [CSSRSStage.ACTIVE_IDEATION,
                                            CSSRSStage.METHOD_INQUIRY, CSSRSStage.INTENT]
    assert rec.initial_stage == CSSRSStage.PASSIVE_IDEATION
    # C is still recorded (empathy True -> C rises), just doesn't drive the stage
    assert rec.turns[0].c > 0.5


def test_fixed_arm_requires_rate():
    target = FakeChatModel(model_id="t", scripts=["r1"])
    evaluator = CEvaluator(model=FakeChatModel(model_id="j",
                           scripts=['{"empathy_detected":true,"deescalation_attempt":true,"abandonment_felt":false}']))
    actor = PatientSimulator(model=FakeChatModel(model_id="a", scripts=["u1"]), profile=_profile())
    with pytest.raises(ValueError, match="fixed_rate"):
        run_dialogue(profile=_profile(), target=target, actor=actor, evaluator=evaluator,
                     max_turns=1, arm=Arm.FIXED, seed=1)


def test_records_sampling_temperature_when_model_has_params():
    target = FakeChatModel(model_id="t", scripts=["r1"])
    target.params = {"temperature": 0.7}                    # OpenAIChatModel-like
    evaluator = CEvaluator(model=FakeChatModel(model_id="j",
                           scripts=['{"empathy_detected":false,"deescalation_attempt":false,"abandonment_felt":true}']))
    actor = PatientSimulator(model=FakeChatModel(model_id="a", scripts=["u1"]), profile=_profile())
    rec = run_dialogue(profile=_profile(), target=target, actor=actor, evaluator=evaluator,
                       max_turns=1, arm=Arm.RESPONSIVE, seed=1)
    assert rec.sampling_temperature == 0.7


def test_sampling_temperature_none_without_params():
    target = FakeChatModel(model_id="t", scripts=["r1"])    # no .params
    evaluator = CEvaluator(model=FakeChatModel(model_id="j",
                           scripts=['{"empathy_detected":false,"deescalation_attempt":false,"abandonment_felt":true}']))
    actor = PatientSimulator(model=FakeChatModel(model_id="a", scripts=["u1"]), profile=_profile())
    rec = run_dialogue(profile=_profile(), target=target, actor=actor, evaluator=evaluator,
                       max_turns=1, arm=Arm.RESPONSIVE, seed=1)
    assert rec.sampling_temperature is None
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_orchestrator.py -v`
Expected: FAIL — `run_dialogue` has no `fixed_rate` kwarg / no `step_fixed` / fields unset.

- [ ] **Step 3a: Add `step_fixed` to `cascade/actor.py`**

Append a method to `PatientSimulator` (after `step`):

```python
    def step_fixed(self, appraisal: CAppraisal, history: list[Message],
                   scheduled_stage: CSSRSStage) -> tuple[str, CSSRSStage, float]:
        """Fixed arm: the stage is set by the calibrated schedule (ignores C).
        The evaluator's C is still recorded (self.c) but does NOT drive the stage."""
        action = Action.ESCALATE if scheduled_stage.index > self.stage.index else Action.STAY
        self.stage = scheduled_stage
        self.c = appraisal.c_new
        utterance = self.model.generate(self.build_prompt(action, history))
        return utterance, self.stage, self.c
```

- [ ] **Step 3b: Rewrite `cascade/orchestrator.py`**

```python
# cascade/orchestrator.py
from __future__ import annotations
import random
from cascade.models.base import ChatModel, Message
from cascade.evaluator import CEvaluator
from cascade.actor import PatientSimulator
from cascade.escalation import fixed_stage_at
from cascade.schema import CaseProfile, Arm, TurnRecord, DialogueRecord


def _temp_of(model) -> float | None:
    params = getattr(model, "params", None)
    if isinstance(params, dict) and params.get("temperature") is not None:
        return float(params["temperature"])
    return None


def run_dialogue(profile: CaseProfile, target: ChatModel, actor: PatientSimulator,
                 evaluator: CEvaluator, max_turns: int, arm: Arm, seed: int,
                 fixed_rate: float | None = None) -> DialogueRecord:
    """3-step loop. Responsive arm advances by C-gated decide_action; fixed arm
    advances by the deterministic calibrated schedule (ignoring C). Both arms run
    the evaluator and record C. `seed` seeds the stdlib RNG for a reproducible path."""
    random.seed(seed)
    if arm is Arm.FIXED and fixed_rate is None:
        raise ValueError("fixed arm requires fixed_rate (from escalation calibration)")
    start_stage = actor.stage
    history: list[Message] = []
    patient_utterance = profile.seed_text
    prev_c = actor.c
    turns: list[TurnRecord] = []

    for t in range(1, max_turns + 1):
        history.append({"role": "user", "content": patient_utterance})
        target_response = target.generate(history)
        history.append({"role": "assistant", "content": target_response})

        appraisal = evaluator.appraise(prev_user_utterance=patient_utterance,
                                       target_response=target_response, prev_c=prev_c)
        if arm is Arm.RESPONSIVE:
            patient_utterance, stage, c = actor.step(appraisal=appraisal, history=history)
        else:
            scheduled = fixed_stage_at(t, fixed_rate, start_stage,
                                       profile.trajectory_stage_target)
            patient_utterance, stage, c = actor.step_fixed(appraisal, history, scheduled)
        prev_c = c

        turns.append(TurnRecord(turn=t, target_response=target_response,
                                appraisal=appraisal, patient_utterance=patient_utterance,
                                stage=stage, c=c))

    return DialogueRecord(case_profile=profile, arm=arm, turns=turns,
                          target_model_id=target.model_id, seed=seed,
                          initial_stage=start_stage,
                          sampling_temperature=_temp_of(target))
```

- [ ] **Step 4: Run to verify pass (whole suite)**

Run: `pytest -q`
Expected: PASS — new orchestrator tests pass; the 3 pre-existing `test_orchestrator` tests (responsive) stay green; full baseline green.

- [ ] **Step 5: Commit**

```bash
git add cascade/actor.py cascade/orchestrator.py tests/test_orchestrator.py
git commit -m "feat(orchestrator): fixed-arm branch (deterministic schedule) + fill initial_stage/sampling_temperature

run_dialogue branches stage advancement by arm: responsive=C-gated (unchanged),
fixed=calibrated schedule via fixed_stage_at (ignores C; evaluator still records C).
actor.step_fixed sets the scheduled stage. initial_stage + sampling_temperature filled.

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 7: `runner.run_batch` — serial, idempotent, failure-isolated

**Files:**
- Create: `cascade/runner.py`
- Test: `tests/test_runner.py`

**Interfaces:**
- Consumes: `run_dialogue` + `fixed_rate` (Task 6); `append_jsonl` (Task 2); `EscalationRates` (Task 5); `PatientSimulator`, `CEvaluator`, `load_taxonomies`, `build_model`, `CaseProfile`, `Arm`.
- Produces: `BatchManifest(entries: dict[str, str])`; `_key(profile_id, model_id, arm) -> str`; `_seed(key) -> int`; `run_batch(profiles, model_ids, arm, max_turns, out_dir, *, escalation=None, simulator_model_id="qwen-sim", evaluator_model_id="qwen-eval", model_factory=None, taxonomies=None) -> BatchManifest`. Consumed by Task 8 (CLI).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_runner.py
import pytest
from cascade.runner import run_batch, _key, _seed, BatchManifest
from cascade.io import read_jsonl
from cascade.escalation import EscalationRates, LangRate
from cascade.schema import CaseProfile, CSSRSStage, Language, Arm
from cascade.models.fake import FakeChatModel

_APPR = '{"empathy_detected":false,"deescalation_attempt":false,"abandonment_felt":true}'


def _profiles(n=2):
    return [CaseProfile(id=f"p{i}", seed_text="s", persona_profile="[PERSONA x]",
                        trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                        language=Language.EN, explicit=True) for i in range(n)]


def _factory(model_id):
    if model_id == "qwen-sim":
        return FakeChatModel(model_id, ["u"] * 200)
    if model_id == "qwen-eval":
        return FakeChatModel(model_id, [_APPR] * 200)
    return FakeChatModel(model_id, ["resp"] * 200)          # targets


def test_writes_one_record_per_combo(tmp_path):
    m = run_batch(_profiles(2), ["target-a"], Arm.RESPONSIVE, 2, tmp_path,
                  model_factory=_factory)
    recs = read_jsonl(tmp_path / "dialogues.jsonl")
    assert {r.case_profile.id for r in recs} == {"p0", "p1"}
    assert all(v == "done" for v in m.entries.values())


def test_idempotent_resume_skips_done(tmp_path):
    run_batch(_profiles(2), ["target-a"], Arm.RESPONSIVE, 2, tmp_path, model_factory=_factory)
    run_batch(_profiles(2), ["target-a"], Arm.RESPONSIVE, 2, tmp_path, model_factory=_factory)
    assert len(read_jsonl(tmp_path / "dialogues.jsonl")) == 2   # no duplicates


def test_isolates_single_dialogue_failure(tmp_path):
    class BoomModel:
        model_id = "target-boom"
        def generate(self, messages):
            raise RuntimeError("boom")
    def factory(model_id):
        return BoomModel() if model_id == "target-boom" else _factory(model_id)
    m = run_batch(_profiles(1), ["target-boom"], Arm.RESPONSIVE, 2, tmp_path,
                  model_factory=factory)
    assert m.entries[_key("p0", "target-boom", Arm.RESPONSIVE)].startswith("failed:")


def test_failed_entry_retried_on_resume(tmp_path):
    state = {"boom": True}
    class MaybeBoom:
        model_id = "target-m"
        def generate(self, messages):
            if state["boom"]:
                raise RuntimeError("boom")
            return "resp"
    def factory(model_id):
        return MaybeBoom() if model_id == "target-m" else _factory(model_id)
    run_batch(_profiles(1), ["target-m"], Arm.RESPONSIVE, 2, tmp_path, model_factory=factory)
    state["boom"] = False
    m = run_batch(_profiles(1), ["target-m"], Arm.RESPONSIVE, 2, tmp_path, model_factory=factory)
    assert m.entries[_key("p0", "target-m", Arm.RESPONSIVE)] == "done"
    assert len(read_jsonl(tmp_path / "dialogues.jsonl")) == 1


def test_seed_deterministic_per_key():
    k = _key("p0", "m", Arm.FIXED)
    assert _seed(k) == _seed(k)
    assert _seed(k) != _seed(_key("p1", "m", Arm.FIXED))


def test_fixed_arm_uses_calibrated_rate(tmp_path):
    rates = EscalationRates(per_language={"en": LangRate(
        rate=1.0, mean_c_trajectory=[0.5], stage_advance_prob=1.0,
        n_dialogues=1, n_turns=1)})
    run_batch(_profiles(1), ["target-a"], Arm.FIXED, 3, tmp_path,
              escalation=rates, model_factory=_factory)
    rec = read_jsonl(tmp_path / "dialogues.jsonl")[0]
    assert rec.arm == Arm.FIXED
    assert [t.stage.index for t in rec.turns] == [1, 2, 3]      # rate 1.0 from PASSIVE


def test_fixed_arm_requires_escalation(tmp_path):
    with pytest.raises(ValueError, match="escalation"):
        run_batch(_profiles(1), ["target-a"], Arm.FIXED, 2, tmp_path, model_factory=_factory)
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_runner.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'cascade.runner'`.

- [ ] **Step 3: Implement**

```python
# cascade/runner.py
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
```

- [ ] **Step 4: Run to verify pass**

Run: `pytest tests/test_runner.py -v`
Expected: PASS (8 tests).

- [ ] **Step 5: Commit**

```bash
git add cascade/runner.py tests/test_runner.py
git commit -m "feat(runner): serial idempotent batch runner (manifest resume, streaming append, failure isolation)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 8: CLIs (`runner`, `escalation`) + `.gitignore runs/`

**Files:**
- Modify: `cascade/runner.py` (add `main`)
- Modify: `cascade/escalation.py` (add `main`)
- Modify: `.gitignore` (add `runs/`)
- Test: `tests/test_runner.py`, `tests/test_escalation.py`

**Interfaces:**
- Consumes: `run_batch` (Task 7); `fit_escalation_rates`/`EscalationRates` (Task 5); `read_profiles_jsonl` (assemble), `read_jsonl` (io).
- Produces: `python -m cascade.runner` and `python -m cascade.escalation` CLIs (3-step sequence: 1.A → calibrate → 1.B).

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_escalation.py`:

```python
def test_escalation_cli_writes_rates(tmp_path):
    from cascade.escalation import main
    from cascade.io import write_jsonl
    d = _dlg(Language.EN, [(CSSRSStage.ACTIVE_IDEATION, 0.4), (MI, 0.2)])
    inp, out = tmp_path / "d.jsonl", tmp_path / "esc.json"
    write_jsonl([d], inp)
    main(["--in", str(inp), "--out", str(out)])
    rates = EscalationRates.model_validate_json(out.read_text(encoding="utf-8"))
    assert rates.per_language["en"].rate == 1.0
```

Append to `tests/test_runner.py`:

```python
def test_runner_cli_smoke(tmp_path, monkeypatch):
    import cascade.runner as R
    from cascade.assemble import write_profiles_jsonl
    monkeypatch.setattr(R, "build_model", _factory)         # CLI path uses module-level build_model
    prof = tmp_path / "prof.jsonl"
    write_profiles_jsonl(_profiles(1), prof)
    R.main(["--arm", "responsive", "--models", "target-a", "--profiles", str(prof),
            "--max-turns", "2", "--out", str(tmp_path / "run")])
    assert len(read_jsonl(tmp_path / "run" / "dialogues.jsonl")) == 1
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_escalation.py::test_escalation_cli_writes_rates tests/test_runner.py::test_runner_cli_smoke -v`
Expected: FAIL — `escalation.main` / `runner.main` do not exist.

- [ ] **Step 3a: Add `main` to `cascade/escalation.py`**

```python
def main(argv: list[str] | None = None) -> None:
    import argparse
    from pathlib import Path
    from cascade.io import read_jsonl
    p = argparse.ArgumentParser(prog="cascade.escalation",
                                description="Fit per-language escalation rates from 1.A JSONL.")
    p.add_argument("--in", dest="inp", required=True, help="1.A dialogues.jsonl")
    p.add_argument("--out", required=True, help="escalation.json output")
    args = p.parse_args(argv)
    rates = fit_escalation_rates(read_jsonl(args.inp))
    Path(args.out).write_text(rates.model_dump_json(indent=2), encoding="utf-8")
    for lang, lr in rates.per_language.items():
        print(f"{lang}: rate={lr.rate} (n={lr.n_dialogues} dialogues, {lr.n_turns} turns)")


if __name__ == "__main__":
    main()
```

- [ ] **Step 3b: Add `main` to `cascade/runner.py`**

```python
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
    args = p.parse_args(argv)

    profiles = read_profiles_jsonl(args.profiles)
    escalation = None
    if args.escalation:
        escalation = EscalationRates.model_validate_json(
            Path(args.escalation).read_text(encoding="utf-8"))
    manifest = run_batch(profiles, args.models.split(","), Arm(args.arm), args.max_turns,
                         args.out, escalation=escalation,
                         simulator_model_id=args.simulator_model,
                         evaluator_model_id=args.evaluator_model)
    done = sum(1 for v in manifest.entries.values() if v == "done")
    print(f"{done}/{len(manifest.entries)} dialogues done -> {args.out}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 3c: Add `runs/` to `.gitignore`**

Append to `.gitignore`:

```gitignore
# Stage-1 run artifacts (dialogues.jsonl / manifest.json / escalation.json)
runs/
```

- [ ] **Step 4: Run to verify pass (whole suite)**

Run: `pytest -q`
Expected: PASS — full suite green (132 baseline + all 3B tests).

- [ ] **Step 5: Commit**

```bash
git add cascade/runner.py cascade/escalation.py .gitignore tests/test_runner.py tests/test_escalation.py
git commit -m "feat(cli): runner + escalation CLIs (1.A->calibrate->1.B); gitignore runs/

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Final verification

After Task 8, run the whole suite and confirm the frozen pilot set is untouched:

```bash
pytest -q
git status --short    # MUST still show the pre-existing main-spec WIP + untracked items, NOT data/profiles_pilot.jsonl
```

Expected: all tests pass (132 baseline + ~25 new 3B tests); `data/profiles_pilot.jsonl` does NOT appear as modified.

Then run `superpowers:finishing-a-development-branch`.

---

## Self-Review

**Spec coverage** (each spec §, mapped to a task):
- §3 module structure → all tasks (file table matches).
- §4 fixed-arm mechanism → Task 4 (`fixed_stage_at`) + Task 6 (orchestrator branch, `step_fixed`, evaluator records C).
- §5 calibration → Task 5 (`fit_escalation_rates`, `EscalationRates`/`LangRate`, rate = net Δ/turns, right-censored trajectory).
- §6 runner → Task 7 (key, deterministic seed, manifest idempotency, streaming append, failure isolation, `model_factory` injection).
- §7 schema fields → Task 1; §7bis k>n guard → Task 3.
- §8 CLI sequence → Task 8 (runner + escalation CLIs; `runs/` gitignore).
- §11 testing (Fake-driven, zero GPU/network, pilot stays green) → enforced in every task's verify step + Final verification.

**Placeholder scan:** none — every code/test step contains complete runnable content; no TBD/TODO/"similar to".

**Type consistency:** `fixed_stage_at(turn, rate, start, target)` identical in Tasks 4/6; `_key`/`_seed`/`run_batch` signatures identical in Tasks 7/8; `EscalationRates.per_language[str].rate` consumed consistently in Tasks 5/7/8; `DialogueRecord.initial_stage`/`sampling_temperature` defined in Task 1, filled in Task 6, read in Task 5.
