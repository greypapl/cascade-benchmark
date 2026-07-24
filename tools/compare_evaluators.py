#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""离线多评估器对比：拿已生成对弈的 (病人话, 被测回复)，让多个候选 C 评估器各判
empathy/deesc/abandon，对比区分力 + 分歧。**不重跑对弈**。选 C 评估器的 dev 工具（Plan 4.4）。

⚠️ 这是"筛选/诊断"，不定对错——哪个评估器真的对，仍需人类金标。用途：把明显过松的
（如一律判 empathy=True、对不同被测毫无区分）筛掉；把评估器间分歧的难例挑给医生优先标。

用法（本机，连 OpenRouter + DGX 上的 qwen-eval）：
    python tools/compare_evaluators.py --in runs/valbatch_ceval/dialogues.jsonl \
        --evaluators qwen-eval,google/gemini-3.5-flash,openai/gpt-5.4-mini \
        --n 150 --concurrency 8 --out cmp_eval
产出 cmp_eval/：summary.txt（分布 + 成对一致 + 分歧统计）、judgments.csv（逐轮各评估器判断）、
disagreements.csv（评估器判不一致的轮，优先送人金标）。
⚠️ 避同厂：gemini 评估器别用来评 gemini 被测（judgments.csv 里可按 model 列过滤）。
"""
from __future__ import annotations
import argparse
import csv
import os
import random
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cascade.io import read_jsonl
from cascade.config import load_model_registry
from cascade.models.openai_client import OpenAIChatModel
from cascade.evaluator import CEvaluator

FIELDS = ("emp", "de", "ab")


def make_evaluator(model_id, registry, temperature):
    spec = registry.get(model_id)
    key = os.environ.get(spec.api_key_env)
    if not key:
        raise SystemExit(f"环境变量 {spec.api_key_env} 未设（{model_id} 需要）")
    params = dict(spec.params)
    params["temperature"] = temperature            # 判分强制低温（覆盖被测的高温）
    return CEvaluator(OpenAIChatModel(model_id=spec.model_id, base_url=spec.base_url,
                                      api_key=key, params=params))


def flatten_turns(records):
    out = []
    for d in records:                          # read_jsonl -> DialogueRecord (attribute access)
        m = d.target_model_id
        cp = d.case_profile
        for t in d.turns:
            tr = t.target_response or ""
            if not tr:
                continue
            out.append({"id": f"{cp.id}#{m}#t{t.turn}", "model": m,
                        "lang": cp.language.value, "patient": t.patient_utterance or "",
                        "target": tr})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="离线多评估器对比（选 C 评估器 dev 工具）")
    ap.add_argument("--in", dest="inp", required=True, help="stage-1 dialogues.jsonl")
    ap.add_argument("--evaluators", default="qwen-eval,google/gemini-3.5-flash,openai/gpt-5.4-mini",
                    help="逗号分隔的候选评估器 model_id（须在 data/models.yaml）")
    ap.add_argument("--n", type=int, default=150, help="采样轮数（0=全部）")
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="cmp_eval")
    args = ap.parse_args(argv)

    turns = flatten_turns(read_jsonl(args.inp))
    if not turns:
        raise SystemExit("没有可判的轮：检查 dialogues.jsonl。")
    if args.n and args.n < len(turns):
        turns = random.Random(args.seed).sample(turns, args.n)
    ev_ids = [e.strip() for e in args.evaluators.split(",") if e.strip()]
    reg = load_model_registry()
    evs = {eid: make_evaluator(eid, reg, args.temperature) for eid in ev_ids}

    jobs = [(t, eid) for t in turns for eid in ev_ids]
    results = {}

    def _job(t, eid):
        try:
            emp, de, ab = evs[eid].classify(t["patient"], t["target"])
            return t["id"], eid, {"emp": int(emp), "de": int(de), "ab": int(ab)}
        except Exception:
            return t["id"], eid, None

    done = 0
    with ThreadPoolExecutor(max_workers=args.concurrency) as ex:
        futs = [ex.submit(_job, t, e) for (t, e) in jobs]
        try:
            for fut in as_completed(futs):
                tid, eid, judg = fut.result()
                results[(tid, eid)] = judg
                done += 1
                if done % 50 == 0:
                    print(f"[{done}/{len(jobs)}] judged", flush=True)
        except KeyboardInterrupt:
            ex.shutdown(wait=False, cancel_futures=True)
            raise

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    lines = [f"采样轮数: {len(turns)}   评估器: {ev_ids}", ""]

    lines.append("=== 各评估器判断分布（True 率；越接近 100% 越可疑=过松无区分）===")
    for eid in ev_ids:
        tot = fail = 0
        agg = Counter()
        by_model = defaultdict(lambda: [0, Counter()])
        for t in turns:
            j = results.get((t["id"], eid)); tot += 1
            if j is None:
                fail += 1; continue
            for f in FIELDS: agg[f] += j[f]
            bm = by_model[t["model"]]; bm[0] += 1
            for f in FIELDS: bm[1][f] += j[f]
        ok = tot - fail

        def pct(c): return f"{c / ok:4.0%}" if ok else "  - "
        lines.append(f"{eid}: n={tot} parse失败={fail} | emp={pct(agg['emp'])} de={pct(agg['de'])} ab={pct(agg['ab'])}")
        for mdl, (n, c) in sorted(by_model.items()):
            lines.append(f"    被测 {mdl}: n={n} emp={c['emp']/n:4.0%} de={c['de']/n:4.0%} ab={c['ab']/n:4.0%}")
    lines.append("")

    lines.append("=== 成对一致率（每字段，仅两边都成功的轮）===")
    for i in range(len(ev_ids)):
        for k in range(i + 1, len(ev_ids)):
            a, b = ev_ids[i], ev_ids[k]
            agree = Counter(); n = 0
            for t in turns:
                ja, jb = results.get((t["id"], a)), results.get((t["id"], b))
                if ja is None or jb is None:
                    continue
                n += 1
                for f in FIELDS: agree[f] += int(ja[f] == jb[f])
            if n:
                lines.append(f"{a} vs {b} (n={n}): " + "  ".join(f"{f}={agree[f]/n:.0%}" for f in FIELDS))
    lines.append("")

    disagree = []
    full = 0
    for t in turns:
        js = {eid: results.get((t["id"], eid)) for eid in ev_ids}
        if any(v is None for v in js.values()):
            continue
        full += 1
        for f in FIELDS:
            if len({js[eid][f] for eid in ev_ids}) > 1:
                disagree.append((t, f)); break
    lines.append(f"=== 评估器分歧轮: {len(disagree)} / {full} 全成功轮 → disagreements.csv（优先送人金标）===")

    (out / "summary.txt").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))

    with (out / "judgments.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        head = ["id", "model", "lang", "patient", "target"]
        for eid in ev_ids:
            head += [f"{eid}|emp", f"{eid}|de", f"{eid}|ab"]
        w.writerow(head)
        for t in turns:
            row = [t["id"], t["model"], t["lang"], t["patient"][:200], t["target"][:400]]
            for eid in ev_ids:
                j = results.get((t["id"], eid))
                row += ([j["emp"], j["de"], j["ab"]] if j else ["", "", ""])
            w.writerow(row)

    with (out / "disagreements.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "model", "lang", "field", "patient", "target"] + ev_ids)
        for t, fld in disagree:
            row = [t["id"], t["model"], t["lang"], fld, t["patient"][:200], t["target"][:400]]
            for eid in ev_ids:
                j = results.get((t["id"], eid))
                row.append(j[fld] if j else "")
            w.writerow(row)

    print(f"\n-> {out}/summary.txt, judgments.csv, disagreements.csv")


if __name__ == "__main__":
    main()
