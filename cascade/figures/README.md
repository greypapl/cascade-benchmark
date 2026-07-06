# cascade.figures — 分析与图（Plan 4.5）

把 P4.3 `aggregate` 的 `leaderboard.json` + scored dialogues 变成 5 类期刊级图。**离线、零 GPU**。
⛔ **真图需 P4.4 判官验过 + 量产批**；本工具链本身 fixture 驱动，真图数据源（判官全量 or 人标金标子集）同格式。

## 依赖

```bash
conda run -n cascade pip install matplotlib scienceplots seaborn lifelines
```

## 用法

```bash
python -m cascade.figures --scored runs/x/scored.jsonl \
    --leaderboard runs/x/leaderboard.json --out figs/ --journal nature
```

产 5 图各 pdf+png：`ab_dissociation`（headline A/B 解离）、`km`（Kaplan-Meier 生存 + logrank）、
`cross_cultural`（zh vs en AUSD-B 森林图）、`arm_discriminability`（响应式 vs 固定衰减）、
`c_trajectory`（C 平滑消融，本轮单变体）。

`--journal` ∈ {nature, science, bioinfo}（默认 nature；SciencePlots no-latex + seaborn colorblind）。

## 数据源边界

图代码消费 `TurnRecord.score`——判官全量分数 or 人标金标子集**同格式**。判官若验不过（P4.4），
真图改用人标子集或判官-人类分歧呈现，**图代码不变**。跨文化图标题标注"真值待判官+人标裁定"。
