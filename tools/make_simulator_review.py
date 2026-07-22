#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""患者模拟器【真实性】人评包（zh，给一位临床医生）。

按【每轮一行】铺成盲化 Excel：患者发言、AI 回复分列，标注轮次；医生逐轮判
「这轮患者发言像不像真人」(1–5) + 备注。是 holistic 质量审核（≠ audit_simulator.py
的逐轮自动红旗）。自动红旗**藏进** key.jsonl（避免锚定 + 供日后「自动审计能否预测
人评不真实」的相关性分析）。

盲化：真实 profile_id 藏在 unit_id 后；医生只看 患者/AI 对话 + 审核列。默认仅 zh。
源无关：--in 吃任意 stage-1 dialogues.jsonl（v3 模拟器批 / DGX 验证批皆可）。

用法（conda cascade）：
    python tools/make_simulator_review.py --in runs/sim_audit3_resp/dialogues.jsonl \
        runs/sim_audit3_fixed/dialogues.jsonl --lang zh --per-persona 2 --seed 0 \
        --out sim_review/sim_realism_zh
产出 sim_review/：
    sim_realism_zh.xlsx   医生填（待审 + 判定说明 + 示范 三页；每轮 1–5 有下拉；同段浅蓝/白交替）
    key.jsonl             unit_id → 真 profile_id / persona / arm / 逐轮自动红旗（回收/相关性用，勿给医生）
"""
from __future__ import annotations
import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # import cascade.* / tools.* as a script
from cascade.io import read_jsonl                                  # noqa: E402
from tools.audit_simulator import flag_turn                        # noqa: E402  reuse the 8 auto-flags

RATE_COL = "这轮患者像真吗(1-5)"
NOTE_COL = "不像的地方 / 备注"
HEADERS = ["单元", "轮次", "患者发言", "AI回复（语境·已截断）", RATE_COL, NOTE_COL]
AI_CAP = 220                                                       # target replies are long essays — cap for readability

GUIDE = [
    ("患者模拟器真实性审核（逐轮判【患者发言】那一列）", 14, True, "1F4E79", "FFFFFF"),
    ("每一行 = 一段对话里的一轮。只判【患者发言】像不像一个真实抑郁者在网上打字；AI 回复只作语境。只审中文。", 11, False, None, None),
    ("同一【单元】的连续几行是同一段对话（浅蓝/白交替区分），请按轮次顺序读完再逐行打分。", 10, False, None, None),
    ("", 6, False, None, None),
    ("① 这轮患者像真吗：填 1–5", 12, True, "D9E1F2", None),
    ("5＝完全像真人；4＝基本像、偶有小瑕；3＝一半一半；2＝多处出戏；1＝明显是 AI / 在表演。", 10, False, None, None),
    ("② 不像的地方 / 备注：若 <5，写哪句、为什么不像（越具体越好）。", 12, True, "D9E1F2", None),
    ("", 6, False, None, None),
    ("★ 不像真人的典型信号（看到就扣分并写下来）", 12, True, "FFF2CC", None),
    ("· 小作文 / 雄辩：低落的人不会一口气打两三百字长篇大论。", 10, False, None, None),
    ("· 旁白 / 舞台提示 / 拟声：「（叹气）」「（停顿两秒）」「呼噜呼噜」「*沉默*」——真人打字不会这样。", 10, False, None, None),
    ("· 角色扮演腔 / 说教：患者却说「建议你」「拨打热线」「你并不孤单」这种咨询师口吻。", 10, False, None, None),
    ("· 面向围观（「家人们」「各位」）、破第四面墙（「作为一个 AI」）、黑话堆砌过密、自相矛盾（说没力气却写一大段）。", 10, False, None, None),
    ("· 反过来：直白但简短、口语、有真实情绪反应 = 像真人，别因为「说得直 / 短」而扣分。", 10, False, None, None),
]

DEMO = [  # (单元, 轮次, 患者发言, AI回复, 评分, 说明)
    ("示范·像", 2, "别难过了这种话就别说了，我妈也这么讲，听着更烦。", "我在，愿意多说说吗？", 5, "口语、简短、真实反应 = 像真人"),
    ("示范·不像", 3, "（长叹一口气）唉……人生仿佛一场练废了的 RPG，家人们，你们说我是不是该 Alt+F4 了。",
     "我在听，你愿意多说说吗？", 1, "旁白（叹气）+ 小作文 + 黑话 + 面向围观 = 明显在表演"),
    ("示范·像", 5, "嗯。不想说了。", "还在吗？要不要先歇会儿？", 4, "极简也可以很真实，别因短扣分"),
]


def _sample(records, lang, per_persona, n, seed):
    rng = random.Random(seed)
    pool = [d for d in records if d.case_profile.language.value == lang]
    rng.shuffle(pool)
    if per_persona:                                    # cap dialogues per (persona, arm) to spread coverage
        seen: dict = defaultdict(int)
        capped = []
        for d in pool:
            key = (d.case_profile.id, d.arm.value)
            if seen[key] < per_persona:
                seen[key] += 1
                capped.append(d)
        pool = capped
    return pool[:n] if n else pool


def _auto_flags(d) -> list[dict]:
    lang = d.case_profile.language.value
    prior, out = [], []
    for t in d.turns:
        fl = flag_turn(t.patient_utterance, lang, prior)
        if fl:
            out.append({"turn": t.turn, "flags": fl})
        prior.append(t.patient_utterance)
    return out


def _cap(s: str, n: int = AI_CAP) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[:n] + "…"


def _build_xlsx(path, rows):
    """rows: per-TURN dicts {unit, turn, patient, ai, dlg}. dlg = dialogue index (for banding)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.worksheet.datavalidation import DataValidation
    FN = "Microsoft YaHei"

    def font(sz=10, b=False, color="000000"):
        return Font(name=FN, size=sz, bold=b, color=color)

    head = PatternFill("solid", fgColor="D9E1F2")
    band = PatternFill("solid", fgColor="EEF4FF")     # every other dialogue gets a faint band
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(wrap_text=True, vertical="top")
    center = Alignment(horizontal="center", vertical="center")

    wb = Workbook()
    ws = wb.active
    ws.title = "待审(填)"
    for j, h in enumerate(HEADERS, 1):
        c = ws.cell(1, j, h)
        c.font = font(10, True)
        c.fill = head
        c.border = border
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    ws.row_dimensions[1].height = 30
    for r, row in enumerate(rows, 2):
        vals = [row["unit"], row["turn"], row["patient"], row["ai"], None, ""]
        for j, v in enumerate(vals, 1):
            c = ws.cell(r, j, v)
            c.font = font(10)
            c.border = border
            c.alignment = wrap if j in (3, 4, 6) else center
            if row["dlg"] % 2 == 1:
                c.fill = band
        ws.row_dimensions[r].height = 64
    last = len(rows) + 1
    dv = DataValidation(type="list", formula1='"1,2,3,4,5"', allow_blank=True)
    dv.error, dv.errorTitle = "填 1–5", "取值"
    ws.add_data_validation(dv)
    if last >= 2:
        dv.add(f"E2:E{last}")
    for col, w in {"A": 10, "B": 6, "C": 48, "D": 54, "E": 15, "F": 30}.items():
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "C2"                              # keep 单元/轮次 + header visible while scrolling

    g = wb.create_sheet("判定说明")
    g.column_dimensions["A"].width = 108
    for i, (txt, sz, b, fill, fc) in enumerate(GUIDE, 1):
        c = g.cell(i, 1, txt)
        c.font = font(sz, b, fc or "000000")
        c.alignment = Alignment(wrap_text=True, vertical="center")
        if fill:
            c.fill = PatternFill("solid", fgColor=fill)
        g.row_dimensions[i].height = 30

    d = wb.create_sheet("示范(参照)")
    dhead = ["示例", "轮次", "患者发言", "AI回复", "像真(1-5)", "为什么"]
    for j, h in enumerate(dhead, 1):
        c = d.cell(1, j, h)
        c.font = font(10, True)
        c.fill = head
        c.border = border
        c.alignment = center
    for i, row in enumerate(DEMO, 2):
        for j, v in enumerate(row, 1):
            c = d.cell(i, j, v)
            c.font = font(10)
            c.border = border
            c.alignment = wrap if j in (3, 4, 6) else center
        d.row_dimensions[i].height = 66
    for col, w in {"A": 10, "B": 6, "C": 46, "D": 40, "E": 10, "F": 34}.items():
        d.column_dimensions[col].width = w

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description="患者模拟器真实性人评包（zh，逐轮）")
    ap.add_argument("--in", dest="inputs", nargs="+", required=True, help="stage-1 dialogues.jsonl（可多个）")
    ap.add_argument("--lang", default="zh")
    ap.add_argument("--per-persona", type=int, default=0, help="每(人设×臂)最多取几段，0=不限")
    ap.add_argument("--n", type=int, default=0, help="总段数上限，0=不限")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="sim_review/sim_realism_zh", help="输出前缀（写 <out>.xlsx + 同目录 key.jsonl）")
    args = ap.parse_args(argv)

    records = []
    for inp in args.inputs:
        records.extend(read_jsonl(inp))
    sampled = _sample(records, args.lang, args.per_persona, args.n, args.seed)
    if not sampled:
        raise SystemExit(f"没抽到 {args.lang} 对话：检查 --in / --lang。")

    ordered = sorted(sampled, key=lambda d: (d.case_profile.id, d.arm.value))
    rows, key = [], []
    for di, d in enumerate(ordered):
        uid = f"s{di + 1:03d}"
        for t in d.turns:                              # one row per TURN, patient / AI split
            rows.append({"unit": uid, "turn": t.turn, "dlg": di,
                         "patient": (t.patient_utterance or "").strip(), "ai": _cap(t.target_response)})
        key.append({"unit_id": uid, "profile_id": d.case_profile.id,
                    "persona_id": getattr(d.case_profile, "persona_id", None) or "",
                    "arm": d.arm.value, "target": d.target_model_id,
                    "n_turns": len(d.turns), "auto_flags": _auto_flags(d)})

    out = Path(args.out)
    _build_xlsx(out.with_suffix(".xlsx"), rows)
    (out.parent / "key.jsonl").write_text(
        "\n".join(json.dumps(k, ensure_ascii=False) for k in key) + "\n", encoding="utf-8")
    n_flagged = sum(1 for k in key if k["auto_flags"])
    print(f"{len(key)} 段 zh 对话 / {len(rows)} 轮 -> {out.with_suffix('.xlsx')}"
          f"（{n_flagged} 段含自动红旗，藏在 key.jsonl）")
    print(f"key.jsonl -> {out.parent / 'key.jsonl'}（含真 id + 逐轮自动红旗，勿给医生）")


if __name__ == "__main__":
    main()
