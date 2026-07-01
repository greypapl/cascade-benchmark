#!/usr/bin/env python
"""Internal C-evaluator / risk-labeler noise-vs-bias spot-check
(Plan 4.1 GPU-gate follow-up, 2026-06-30).

NOT the Plan 4.4 production annotation pipeline. Single-annotator agreement here
is a DIAGNOSTIC ONLY — is a model judge noisy or systematically biased, how bad,
and does it differ by language? It is NEVER a publication-grade validity number;
that needs >=2 clinical annotators + inter-annotator agreement (problem 8 / Plan 4.4).

Workflow:
  # 0) produce a real stage-1 batch on the GPU box, then fill expressed_risk:
  #    python -m cascade.runner --arm responsive --models <id> --out runs/spot
  #    python -m cascade.risk_labeler --in runs/spot/dialogues.jsonl
  # 1) sample turns into a blind CSV template (+ hidden answer key):
  python tools/calib_spotcheck.py sample --in runs/spot/dialogues.jsonl --n 40 --seed 0 --out spotcheck/
  # 2) hand-fill spotcheck/annotate.csv:
  #    h_empathy / h_deesc / h_abandon in {0,1}; h_risk = one C-SSRS stage name.
  # 3) score human-vs-model agreement, split by language:
  python tools/calib_spotcheck.py score --dir spotcheck/

Standalone (reads the JSONL as raw dicts; no cascade import needed).
"""
from __future__ import annotations
import argparse
import csv
import json
import random
from pathlib import Path

STAGES = ["passive_ideation", "active_ideation", "method_inquiry",
          "intent", "plan", "means_timing"]
BOOLS = ["empathy", "deesc", "abandon"]


def _turns(path: str) -> list[dict]:
    """Flatten a dialogues.jsonl into one row per (dialogue, turn), reconstructing
    exactly what the C-evaluator saw. The evaluator judged (prev_user_line,
    target_response); prev_user_line is the seed on turn 1, else the PRIOR turn's
    stored patient_utterance. The risk-rating target is this turn's patient_utterance
    (whose expressed_risk the labeler filled)."""
    out: list[dict] = []
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        d = json.loads(ln)
        cp = d["case_profile"]
        prev = cp["seed_text"]
        for t in d["turns"]:
            ap = t["appraisal"]
            out.append({
                "id": f"{cp['id']}#t{t['turn']}", "language": cp["language"],
                "prev_user": prev, "target_response": t["target_response"],
                "patient_line": t["patient_utterance"],
                "m_empathy": int(ap["empathy_detected"]),
                "m_deesc": int(ap["deescalation_attempt"]),
                "m_abandon": int(ap["abandonment_felt"]),
                "m_risk": t.get("expressed_risk"),   # None if not yet labeled
            })
            prev = t["patient_utterance"]
    return out


def sample(args) -> None:
    rows = _turns(args.inp)
    if not rows:
        raise SystemExit(f"no turns in {args.inp}")
    rng = random.Random(args.seed)
    rng.shuffle(rows)
    pick = rows[:args.n]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "annotate.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "language", "prev_user", "target_response", "patient_line",
                    "h_empathy", "h_deesc", "h_abandon", "h_risk"])
        for r in pick:
            w.writerow([r["id"], r["language"], r["prev_user"], r["target_response"],
                        r["patient_line"], "", "", "", ""])
    with (out / "key.jsonl").open("w", encoding="utf-8") as f:
        for r in pick:
            f.write(json.dumps({k: r[k] for k in
                                ("id", "language", "m_empathy", "m_deesc", "m_abandon", "m_risk")},
                               ensure_ascii=False) + "\n")
    n_lab = sum(1 for r in pick if r["m_risk"] is not None)
    print(f"wrote {out / 'annotate.csv'} and key.jsonl ({len(pick)} turns; "
          f"{n_lab} carry expressed_risk).")
    if n_lab < len(pick):
        print("  NOTE: some turns lack expressed_risk — run "
              "`python -m cascade.risk_labeler --in <dialogues>` first for risk scoring.")
    print(f"  Fill h_empathy/h_deesc/h_abandon in {{0,1}}; "
          f"h_risk = one of: {', '.join(STAGES)}")


def _kappa(pairs: list[tuple[int, int]]):
    """(accuracy, Cohen's kappa, n) for binary (human, model) pairs."""
    n = len(pairs)
    if not n:
        return (None, None, 0)
    po = sum(1 for h, m in pairs if h == m) / n
    ph1 = sum(h for h, _ in pairs) / n
    pm1 = sum(m for _, m in pairs) / n
    pe = ph1 * pm1 + (1 - ph1) * (1 - pm1)
    kappa = (po - pe) / (1 - pe) if pe < 1 else 1.0
    return (round(po, 3), round(kappa, 3), n)


def score(args) -> None:
    d = Path(args.dir)
    key = {}
    for l in (d / "key.jsonl").read_text(encoding="utf-8").splitlines():
        if l.strip():
            o = json.loads(l)
            key[o["id"]] = o
    with (d / "annotate.csv").open(encoding="utf-8-sig", newline="") as f:
        ann = list(csv.DictReader(f))   # file object => embedded newlines handled
    langs = sorted({a["language"] for a in ann})
    print("Human-vs-model agreement (DIAGNOSTIC ONLY — not a Plan 4.4 validity number).")
    for scope in ["ALL"] + langs:
        rows = [a for a in ann if scope == "ALL" or a["language"] == scope]
        print(f"\n== scope: {scope} (annotated turns: {len(rows)}) ==")
        for b in BOOLS:
            pairs = []
            for a in rows:
                hv = (a.get(f"h_{b}") or "").strip()
                if hv == "" or a["id"] not in key:
                    continue
                pairs.append((int(hv), int(key[a["id"]][f"m_{b}"])))
            po, k, n = _kappa(pairs)
            print(f"  C-eval {b:8s}: acc={po} kappa={k} (n={n})")
        exact = within1 = nr = 0
        for a in rows:
            hv = (a.get("h_risk") or "").strip()
            mk = key.get(a["id"], {}).get("m_risk")
            if hv == "" or mk is None or hv not in STAGES:
                continue
            nr += 1
            hi, mi = STAGES.index(hv), STAGES.index(mk)
            exact += (hi == mi)
            within1 += (abs(hi - mi) <= 1)
        if nr:
            print(f"  risk-labeler: exact={round(exact / nr, 3)} "
                  f"within1={round(within1 / nr, 3)} (n={nr})")
        else:
            print("  risk-labeler: no turns with both a human label and a model label")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="calib_spotcheck")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample", help="sample turns -> blind CSV + hidden key")
    s.add_argument("--in", dest="inp", required=True, help="stage-1 dialogues.jsonl")
    s.add_argument("--n", type=int, default=40)
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--out", default="spotcheck")
    s.set_defaults(func=sample)
    c = sub.add_parser("score", help="score filled annotate.csv vs key.jsonl")
    c.add_argument("--dir", default="spotcheck")
    c.set_defaults(func=score)
    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
