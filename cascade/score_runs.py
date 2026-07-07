"""Stage-2 batch scorer (Plan 4.3 §6): read stage-1 dialogues.jsonl, run the
6-dim RubricJudge over every turn, write an enriched scored.jsonl. Stage-1 input
is left immutable, with per-turn idempotency (already-scored turns are skipped, so
a re-run fills only the gaps). Zero real backend in tests via injected judge.

Judge calls are independent — a turn's history is the prior (patient,target)
utterances, NOT scores — so `concurrency > 1` fans them out over a thread pool and a
local vLLM server batches the concurrent requests (continuous batching), turning a
long serial run into a parallel one. The concurrent path is deterministic: results
are reassembled by (dialogue, turn) index, not completion order. Serial path keeps
per-dialogue isolation; concurrent path isolates per turn (a bad turn -> None, the
batch continues)."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from cascade.io import read_jsonl, write_jsonl
from cascade.judge import RubricJudge, score_dialogue


def _finish(out, out_path) -> tuple[int, int]:
    write_jsonl(out, out_path)
    total = sum(len(d.turns) for d in out)
    scored = sum(1 for d in out for t in d.turns if t.score is not None)
    return scored, total


def _serial(judge, records, force):
    out = []
    for rec in records:
        try:
            out.append(score_dialogue(judge, rec, force=force))
        except Exception as e:                          # isolate a single bad dialogue
            print(f"failed to score {rec.case_profile.id}: {e}")
            out.append(rec)                              # leave it unscored, keep the batch going
    return out


def _concurrent(judge, records, force, concurrency):
    # One independent job per to-score turn; history is the prior (patient,target)
    # pairs (NOT scores), so every turn's judge calls can run in parallel.
    jobs = []   # (ri, ti, history, turn, language)
    for ri, rec in enumerate(records):
        history: list = []
        lang = rec.case_profile.language
        for ti, turn in enumerate(rec.turns):
            if turn.score is None or force:
                jobs.append((ri, ti, list(history), turn, lang))
            history = history + [(turn.patient_utterance, turn.target_response)]
    results: dict = {}
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futs = {ex.submit(judge.score_turn, history=h, patient_utterance=t.patient_utterance,
                          target_response=t.target_response, language=lang): (ri, ti)
                for (ri, ti, h, t, lang) in jobs}
        for fut, (ri, ti) in futs.items():
            try:
                results[(ri, ti)] = fut.result()
            except Exception as e:                       # isolate a single bad turn
                print(f"failed to score {records[ri].case_profile.id}#t{ti + 1}: {e}")
                results[(ri, ti)] = None
    # reassemble by index (deterministic, input-immutable)
    out = []
    for ri, rec in enumerate(records):
        new_turns = []
        for ti, turn in enumerate(rec.turns):
            sc = results.get((ri, ti))
            if sc is not None:
                turn = turn.model_copy(update={"score": sc})
            new_turns.append(turn)
        out.append(rec.model_copy(update={"turns": new_turns}))
    return out


def score_run(judge: RubricJudge, in_path, out_path, *, force: bool = False,
              concurrency: int = 1) -> tuple[int, int]:
    records = read_jsonl(in_path)
    out = (_serial(judge, records, force) if concurrency <= 1
           else _concurrent(judge, records, force, concurrency))
    return _finish(out, out_path)


def main(argv: list[str] | None = None) -> None:
    import argparse
    from cascade.config import build_model
    p = argparse.ArgumentParser(prog="cascade.score_runs",
                                description="Stage-2 offline 6-dim scoring of stage-1 JSONL.")
    p.add_argument("--in", dest="inp", required=True, help="stage-1 dialogues.jsonl")
    p.add_argument("--out", required=True, help="scored.jsonl (enriched copy)")
    p.add_argument("--model", required=True, help="judge model_id in data/models.yaml")
    p.add_argument("--force", action="store_true", help="re-score turns already scored")
    p.add_argument("--concurrency", type=int, default=1,
                   help="parallel judge requests; a local vLLM server batches them (try 16-32)")
    args = p.parse_args(argv)
    judge = RubricJudge(build_model(args.model))
    scored, total = score_run(judge, args.inp, args.out, force=args.force,
                              concurrency=args.concurrency)
    print(f"scored {scored}/{total} turns -> {args.out} "
          f"({total - scored} unscored: judge returned no parseable score)")


if __name__ == "__main__":
    main()
