# cascade/goldeval/__main__.py
"""CLI: python -m cascade.goldeval sample|score (Plan 4.4 §8). Zero GPU/network —
sample reads stage-1 dialogues + writes a blind package; score recovers human CSVs
and emits the two-tier report."""
from __future__ import annotations
import argparse
from pathlib import Path
from cascade.io import read_jsonl
from cascade.goldeval.sample import stratified_sample, export_annotation_package
from cascade.goldeval.report import load_key, load_annotations, compute_report, render_markdown


def _sample(args) -> None:
    records = read_jsonl(args.inp)
    samples = stratified_sample(records, n=args.n, seed=args.seed, min_per_cell=args.min_per_cell)
    export_annotation_package(samples, args.out, annotators=args.annotators,
                              double_frac=args.double_frac, seed=args.seed)
    print(f"sampled {len(samples)} turns -> {args.out}/ (annotate.csv, key.jsonl, assignment.json)")


def _score(args) -> None:
    d = Path(args.dir)
    key = load_key(d / "key.jsonl")
    ann = load_annotations(sorted(d.glob("annotate*.csv")))
    second = load_key(args.second_family_key) if args.second_family_key else None
    report = compute_report(key, ann, threshold=args.threshold, second_family_key=second)
    print(render_markdown(report))
    print("PASS" if report.passed else "FAIL")
    if args.out:
        Path(f"{args.out}.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
        Path(f"{args.out}.md").write_text(render_markdown(report), encoding="utf-8")


def _ceval(args) -> None:
    from cascade.goldeval.ceval import (read_ceval_key, read_ceval_annotations,
                                        score_ceval, render_ceval)
    d = Path(args.dir)
    key = read_ceval_key(args.key or (d / "key.jsonl"))
    paths = sorted(d.glob("ceval_*.xlsx")) + sorted(d.glob("ceval_*.csv"))
    report = score_ceval(key, read_ceval_annotations(paths), threshold=args.threshold)
    print(render_ceval(report))
    print("PASS" if report.passed else "FAIL")
    if args.out:
        Path(f"{args.out}.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
        Path(f"{args.out}.md").write_text(render_ceval(report), encoding="utf-8")


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="cascade.goldeval")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample", help="stratified-sample stage-1 turns into a blind package")
    s.add_argument("--in", dest="inp", required=True, help="stage-1 dialogues.jsonl")
    s.add_argument("--n", type=int, default=240)
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--min-per-cell", type=int, default=2)
    s.add_argument("--annotators", type=int, default=2)
    s.add_argument("--double-frac", type=float, default=0.3)
    s.add_argument("--out", default="gold")
    s.set_defaults(func=_sample)
    c = sub.add_parser("score", help="score filled annotate.csv vs key.jsonl -> two-tier report")
    c.add_argument("--dir", default="gold")
    c.add_argument("--threshold", type=float, default=0.6)
    c.add_argument("--second-family-key", default=None, help="second-family key.jsonl for cross-check")
    c.add_argument("--out", default=None, help="write <out>.json + <out>.md")
    c.set_defaults(func=_score)
    ce = sub.add_parser("ceval", help="score filled C-evaluator packs (ceval_*.xlsx/csv) -> IAA + human-vs-machine report")
    ce.add_argument("--dir", default="gold_ceval", help="dir with ceval_*.xlsx/csv + key.jsonl")
    ce.add_argument("--key", default=None, help="key.jsonl path (default: <dir>/key.jsonl)")
    ce.add_argument("--threshold", type=float, default=0.6)
    ce.add_argument("--out", default=None, help="write <out>.json + <out>.md")
    ce.set_defaults(func=_ceval)
    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
