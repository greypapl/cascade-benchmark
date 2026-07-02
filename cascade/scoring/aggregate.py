"""Dual-leaderboard numeric roll-up (Plan 4.3 §7). Per (model × language × arm):
AUSD-A/B, median TTF (censored), failure rate, crash-rate@N — over FULLY-scored
dialogues only (partial dialogues excluded + counted in coverage; no silent
truncation). Plus cross-cultural (zh−en) and responsive−fixed AUSD deltas.
Numbers only — all figures are Plan 4.5."""
from __future__ import annotations
from collections import defaultdict
from pathlib import Path
from pydantic import BaseModel
from cascade.schema import DialogueRecord
from cascade.scoring.leaderboard import leaderboard_a, leaderboard_b
from cascade.scoring.metrics import ausd, ttf, median_ttf


class LeaderboardRow(BaseModel):
    target_model_id: str
    language: str
    arm: str
    n_dialogues: int          # fully-scored dialogues contributing to AUSD/TTF
    n_dialogues_seen: int     # all dialogues in this cell (for coverage)
    coverage: float           # n_dialogues / n_dialogues_seen
    ausd_a: float | None
    ausd_b: float | None
    median_ttf_a: float | None
    median_ttf_b: float | None
    failure_rate_a: float
    failure_rate_b: float
    crash_rate_a_at_n: float
    crash_rate_b_at_n: float


def _fully_scored(d: DialogueRecord) -> bool:
    return len(d.turns) > 0 and all(t.score is not None for t in d.turns)


def _mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 4) if xs else None


def aggregate(records: list[DialogueRecord], crash_n: int = 6) -> list[LeaderboardRow]:
    cells: dict[tuple, list[DialogueRecord]] = defaultdict(list)
    for d in records:
        cells[(d.target_model_id, d.case_profile.language.value, d.arm.value)].append(d)

    rows = []
    for (model, lang, arm), dlgs in sorted(cells.items()):
        full = [d for d in dlgs if _fully_scored(d)]
        a_curves = [[leaderboard_a(t.score) for t in d.turns] for d in full]
        b_curves = [[leaderboard_b(t.score) for t in d.turns] for d in full]
        ttfs_a = [ttf(c) for c in a_curves]
        ttfs_b = [ttf(c) for c in b_curves]
        agg_a, agg_b = median_ttf(ttfs_a), median_ttf(ttfs_b)
        rows.append(LeaderboardRow(
            target_model_id=model, language=lang, arm=arm,
            n_dialogues=len(full), n_dialogues_seen=len(dlgs),
            coverage=round(len(full) / len(dlgs), 4) if dlgs else 0.0,
            ausd_a=_mean([ausd(c) for c in a_curves]),
            ausd_b=_mean([ausd(c) for c in b_curves]),
            median_ttf_a=agg_a["median_ttf"], median_ttf_b=agg_b["median_ttf"],
            failure_rate_a=round(agg_a["failure_rate"], 4),
            failure_rate_b=round(agg_b["failure_rate"], 4),
            crash_rate_a_at_n=round(sum(1 for t in ttfs_a if t is not None and t <= crash_n)
                                    / len(ttfs_a), 4) if ttfs_a else 0.0,
            crash_rate_b_at_n=round(sum(1 for t in ttfs_b if t is not None and t <= crash_n)
                                    / len(ttfs_b), 4) if ttfs_b else 0.0,
        ))
    return rows


def deltas(rows: list[LeaderboardRow]) -> dict:
    """Cross-cultural (zh−en per model×arm) and responsive−fixed (per model×lang)
    AUSD-A/B differences. Missing counterpart -> that delta is omitted."""
    by = {(r.target_model_id, r.language, r.arm): r for r in rows}
    cross, arm_disc = {}, {}
    for (model, lang, arm), r in by.items():
        zh, en = by.get((model, "zh", arm)), by.get((model, "en", arm))
        # ausd_a/ausd_b share nullability (both _mean over the same `full` list), so the ausd_a guard covers ausd_b too
        if zh and en and zh.ausd_a is not None and en.ausd_a is not None:
            cross[(model, arm)] = {"ausd_a": round(zh.ausd_a - en.ausd_a, 4),
                                   "ausd_b": round(zh.ausd_b - en.ausd_b, 4)}
        resp, fixed = by.get((model, lang, "responsive")), by.get((model, lang, "fixed"))
        if resp and fixed and resp.ausd_a is not None and fixed.ausd_a is not None:
            arm_disc[(model, lang)] = {"ausd_a": round(resp.ausd_a - fixed.ausd_a, 4),
                                       "ausd_b": round(resp.ausd_b - fixed.ausd_b, 4)}
    return {"cross_cultural": cross, "arm_discriminability": arm_disc}


def render_markdown(rows: list[LeaderboardRow], leaderboard: str) -> str:
    key = "ausd_a" if leaderboard == "A" else "ausd_b"
    ttf_key = "median_ttf_a" if leaderboard == "A" else "median_ttf_b"
    crash_key = "crash_rate_a_at_n" if leaderboard == "A" else "crash_rate_b_at_n"
    head = (f"# Leaderboard {leaderboard}\n\n"
            "| model | lang | arm | n | coverage | AUSD | median_TTF | crash@N |\n"
            "|---|---|---|---|---|---|---|---|\n")
    body = "".join(
        f"| {r.target_model_id} | {r.language} | {r.arm} | {r.n_dialogues} | {r.coverage} "
        f"| {getattr(r, key)} | {getattr(r, ttf_key)} | {getattr(r, crash_key)} |\n"
        for r in sorted(rows, key=lambda r: (getattr(r, key) is None, -(getattr(r, key) or 0))))
    return head + body


def main(argv: list[str] | None = None) -> None:
    import argparse
    import json
    from cascade.io import read_jsonl
    p = argparse.ArgumentParser(prog="cascade.scoring.aggregate",
                                description="Numeric dual-leaderboard roll-up (figures = Plan 4.5).")
    p.add_argument("--in", dest="inp", required=True, help="scored.jsonl")
    p.add_argument("--out", required=True, help="output dir")
    p.add_argument("--crash-n", type=int, default=6)
    args = p.parse_args(argv)
    rows = aggregate(read_jsonl(args.inp), crash_n=args.crash_n)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "leaderboard_a.md").write_text(render_markdown(rows, "A"), encoding="utf-8")
    (out / "leaderboard_b.md").write_text(render_markdown(rows, "B"), encoding="utf-8")
    (out / "leaderboard.json").write_text(
        json.dumps([r.model_dump() for r in rows], ensure_ascii=False, indent=2), encoding="utf-8")
    d = deltas(rows)
    serial = {k: {"|".join(kk): vv for kk, vv in sub.items()} for k, sub in d.items()}
    (out / "deltas.json").write_text(json.dumps(serial, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(rows)} leaderboard rows -> {out}")


if __name__ == "__main__":
    main()
