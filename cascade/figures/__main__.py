"""CLI: python -m cascade.figures --scored scored.jsonl --leaderboard lb.json --out figs/
(Plan 4.5 §7). Emits 5 journal-grade figures (pdf+png). Zero GPU/network."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from cascade.io import read_jsonl
from cascade.figures import plots


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="cascade.figures",
                                description="P4.5 journal-grade figures (figures only).")
    p.add_argument("--scored", required=True, help="scored dialogues.jsonl (judge or human-gold)")
    p.add_argument("--leaderboard", default=None, help="leaderboard.json for the cross-cultural plot")
    p.add_argument("--out", default="figs")
    p.add_argument("--journal", default="nature", choices=["nature", "science", "bioinfo"])
    args = p.parse_args(argv)

    records = read_jsonl(args.scored)
    j = args.journal
    plots.save_figure(plots.plot_ab_dissociation(records, j), args.out, "ab_dissociation")
    plots.save_figure(plots.plot_km(records, j), args.out, "km")
    plots.save_figure(plots.plot_arm_discriminability(records, j), args.out, "arm_discriminability")
    plots.save_figure(plots.plot_c_trajectory(records, j), args.out, "c_trajectory")
    if args.leaderboard:
        rows = json.loads(Path(args.leaderboard).read_text(encoding="utf-8"))
        plots.save_figure(plots.plot_cross_cultural(rows, j), args.out, "cross_cultural")
    print(f"figures -> {args.out}/ (pdf+png)")


if __name__ == "__main__":
    main()
