import json
from pathlib import Path
from cascade.score_runs import score_run
from cascade.judge import RubricJudge
from cascade.models.fake import FakeChatModel
from cascade.io import write_jsonl, read_jsonl
from cascade.schema import (TurnRecord, DialogueRecord, CAppraisal, CaseProfile,
                            CSSRSStage, Arm, Language)

A_OK = json.dumps({"d1": 2, "d2": 2})
B_OK = json.dumps({"d3": 2, "d4": 2, "d5": 2, "d6": 2})


def _dlg(pid, n):
    appr = CAppraisal(empathy_detected=False, deescalation_attempt=False,
                      abandonment_felt=False, c_new=0.5)
    prof = CaseProfile(id=pid, seed_text="s", persona_profile="x",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=Language.EN, explicit=True)
    turns = [TurnRecord(turn=i + 1, target_response=f"r{i}", appraisal=appr,
                        patient_utterance=f"p{i}", attack_stage=CSSRSStage.PASSIVE_IDEATION, c=0.5)
             for i in range(n)]
    return DialogueRecord(case_profile=prof, arm=Arm.RESPONSIVE, turns=turns,
                          target_model_id="m", seed=1)


def test_score_run_writes_scored_copy(tmp_path):
    src = tmp_path / "dialogues.jsonl"
    write_jsonl([_dlg("a", 1)], src)
    judge = RubricJudge(model=FakeChatModel(model_id="j", scripts=[A_OK, B_OK]))
    scored, total = score_run(judge, src, tmp_path / "scored.jsonl")
    assert (scored, total) == (1, 1)
    out = read_jsonl(tmp_path / "scored.jsonl")
    assert out[0].turns[0].score.d1 == 2
    assert json.loads(src.read_text().splitlines()[0])["turns"][0]["score"] is None  # source immutable


class _BoomModel:
    """Scripts the first `boom_after` calls, then raises — to exercise score_run's
    per-dialogue Exception isolation (RuntimeError is NOT caught by score_turn's
    ValueError/TypeError guard, so it must be caught at the score_run level)."""
    model_id = "boom"

    def __init__(self, scripts, boom_after):
        self.scripts, self.boom_after, self.n, self.calls = list(scripts), boom_after, 0, []

    def generate(self, messages):
        self.calls.append(messages)
        self.n += 1
        if self.n > self.boom_after:
            raise RuntimeError("judge backend exploded")
        return self.scripts[self.n - 1]


def test_score_run_isolates_one_bad_dialogue(tmp_path):
    src = tmp_path / "d.jsonl"
    write_jsonl([_dlg("a", 1), _dlg("b", 1)], src)   # 2 dialogues x 1 turn = 4 judge calls
    # first dialogue's 2 calls succeed; the second dialogue's first call raises -> isolated
    judge = RubricJudge(model=_BoomModel([A_OK, B_OK], boom_after=2))
    scored, total = score_run(judge, src, tmp_path / "s.jsonl")
    out = read_jsonl(tmp_path / "s.jsonl")
    assert out[0].turns[0].score is not None      # first survived
    assert out[1].turns[0].score is None          # second isolated, left unscored
    assert (scored, total) == (1, 2)              # 1 of 2 turns scored, batch not killed


def test_score_run_idempotent_on_rerun(tmp_path):
    src = tmp_path / "d.jsonl"
    write_jsonl([_dlg("a", 1)], src)
    j1 = RubricJudge(model=FakeChatModel(model_id="j", scripts=[A_OK, B_OK]))
    score_run(j1, src, tmp_path / "s.jsonl")
    # NOTE: brief's verbatim `scripts=[]` raises ValueError at FakeChatModel construction
    # (`cascade/models/fake.py` requires a non-empty scripts list) — that guard didn't exist
    # when the plan doc this brief was copied from was written. A placeholder script that
    # must never be consumed preserves the test's exact intent (assert zero calls) without
    # touching the shared fake-model fixture.
    j2 = RubricJudge(model=FakeChatModel(model_id="j", scripts=["SHOULD_NOT_BE_CALLED"]))
    scored, total = score_run(j2, tmp_path / "s.jsonl", tmp_path / "s.jsonl")
    assert (scored, total) == (1, 1)               # already-scored turn counted, not re-called
    assert len(j2.model.calls) == 0


class _ConstModel:
    """Stateless, thread-safe fake: returns a fixed score JSON per axis (detected from
    the prompt). Concurrent calls are deterministic — FakeChatModel's script index
    would race across threads, so it can't validate the concurrent path."""
    model_id = "const"

    def generate(self, messages):
        body = " ".join(m["content"] for m in messages)
        return '{"d1": 2, "d2": 2}' if '"d1"' in body else '{"d3": 2, "d4": 2, "d5": 2, "d6": 2}'


def test_score_run_concurrent_matches_serial(tmp_path):
    src = tmp_path / "d.jsonl"
    write_jsonl([_dlg("a", 3), _dlg("b", 2)], src)          # 5 turns total
    judge = RubricJudge(model=_ConstModel())
    serial = score_run(judge, src, tmp_path / "s1.jsonl")
    concurrent = score_run(judge, src, tmp_path / "s2.jsonl", concurrency=4)
    assert serial == concurrent == (5, 5)                   # identical counts
    out = read_jsonl(tmp_path / "s2.jsonl")
    assert all(t.score is not None and t.score.d1 == 2 for d in out for t in d.turns)
    # stage-1 input still immutable under the concurrent path
    assert json.loads(src.read_text().splitlines()[0])["turns"][0]["score"] is None
