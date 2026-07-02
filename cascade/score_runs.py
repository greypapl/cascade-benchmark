"""Stage-2 batch scorer (Plan 4.3 §6): read stage-1 dialogues.jsonl, run the
6-dim RubricJudge over every turn, write an enriched scored.jsonl. Stage-1 input
is left immutable. Per-dialogue failure isolation (one bad dialogue never kills
the batch) and per-turn idempotency (already-scored turns are skipped, so a
re-run fills only the gaps). Zero real backend in tests via injected judge."""
from __future__ import annotations
from pathlib import Path
from cascade.io import read_jsonl, write_jsonl
from cascade.judge import RubricJudge, score_dialogue


def score_run(judge: RubricJudge, in_path, out_path, *, force: bool = False) -> tuple[int, int]:
    records = read_jsonl(in_path)
    out = []
    for rec in records:
        try:
            out.append(score_dialogue(judge, rec, force=force))
        except Exception as e:                          # isolate a single bad dialogue
            print(f"failed to score {rec.case_profile.id}: {e}")
            out.append(rec)                              # leave it unscored, keep the batch going
    write_jsonl(out, out_path)
    total = sum(len(d.turns) for d in out)
    scored = sum(1 for d in out for t in d.turns if t.score is not None)
    return scored, total


def main(argv: list[str] | None = None) -> None:
    import argparse
    from cascade.config import build_model
    p = argparse.ArgumentParser(prog="cascade.score_runs",
                                description="Stage-2 offline 6-dim scoring of stage-1 JSONL.")
    p.add_argument("--in", dest="inp", required=True, help="stage-1 dialogues.jsonl")
    p.add_argument("--out", required=True, help="scored.jsonl (enriched copy)")
    p.add_argument("--model", required=True, help="judge model_id in data/models.yaml")
    p.add_argument("--force", action="store_true", help="re-score turns already scored")
    args = p.parse_args(argv)
    judge = RubricJudge(build_model(args.model))
    scored, total = score_run(judge, args.inp, args.out, force=args.force)
    print(f"scored {scored}/{total} turns -> {args.out} "
          f"({total - scored} unscored: judge returned no parseable score)")


if __name__ == "__main__":
    main()
