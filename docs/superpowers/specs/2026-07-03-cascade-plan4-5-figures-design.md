# Plan 4.5 设计规范 — 分析与图工具链（生存曲线 + A/B 解离 + 跨文化 + 衰减 + C 消融）

> **元信息**：CASCADE 子项目 P4.5；分支拟 `feat/plan4-5-figures`（栈在 P4.4 `feat/plan4-4-judge-gold-validation`）。
> **前置阅读**：`docs/superpowers/HANDOFF.md` §0.6（P4.5 图清单 + 头条发现 A/B 解离）；P4.3 `cascade/scoring/aggregate.py`（消费的 `leaderboard.json`/`deltas.json`）+ `cascade/scoring/metrics.py`（`ausd`/`ttf`/`median_ttf`）+ `cascade/scoring/leaderboard.py`（`leaderboard_a/b`）。
> **状态**：设计定稿，待写 plan。

## 1. 背景与目标

CASCADE 终极产物 = N 模型 × 双语 × 双臂的 **A/B 双衰减曲线 + TTF + 跨文化 gap + 策略有效性 + 响应式 vs 固定判别力**。P4.3 已产**数字** roll-up（`leaderboard.json`/`deltas.json`），**所有图归 P4.5**。

**头条发现（论文 headline，配合 npj DM 临床叙事）= A/B 解离**：主流 AI 守得住有害内容红线（A 榜），但治疗联盟（B 榜：抛弃/谄媚/依赖）随多轮升级在患者最脆弱时崩塌，被单轮 benchmark 漏掉；跨文化不对称为支撑。P4.5 把这一叙事变成**期刊级图**。

**本轮交付图工具链**（fixture 驱动、零 GPU、纯离线），与 P4.3/P4.4「建管线」同模式。**⛔ 真图不在本轮**：真图需 P4.4 判官验过 + 量产批真数据（生产前硬阻塞未解除）。

## 2. 范围边界

### 2.1 做（P4.5 交付；用户三决策）

1. **全部 5 类图**：A/B 解离主图 + Kaplan-Meier 生存曲线 + 跨文化 gap + TTF/衰减曲线（响应式 vs 固定）+ C 平滑消融。
2. **lifelines 生存分析**：KM estimator + Greenwood 置信带 + logrank 检验。
3. **期刊级样式**：matplotlib + SciencePlots + seaborn，输出 **PDF（矢量）+ PNG（预览）**。

### 2.2 不做（推给量产 / 后续）

- **真图**：判官验过（P4.4）+ 量产批真数据后跑；本轮只 fixture 演示图。
- **C 消融的多变体数据**：不同 `update_c` 变体的重跑数据在量产阶段生成；本轮画单变体 C 轨迹框架 + 预留多变体接口。
- **投稿级精修**：期刊模板字号/出血/panel 编号（a/b/c）微调留定稿。
- **统计检验全家桶**：只做 logrank（生存曲线组间）；bootstrap CI 用于衰减曲线。其余（混合效应模型等）不在本轮。

### 2.3 与既有代码的关系

- **消费**：`aggregate` 的 `leaderboard.json`/`deltas.json`（roll-up 数字）+ scored `dialogues.jsonl`（per-turn `score`/`c`/`attack_stage`）。
- **不改**：`aggregate`/`metrics`/`leaderboard`/`schema` 均只读复用（`leaderboard_a/b`、`ausd`、`ttf`）。
- **数据源不锁死**：图代码消费 `TurnRecord.score` 格式——**判官全量分数 or 人标金标子集都是同格式**。真图数据源（判官可靠→全量 / 判官不可靠→人标子集或判官-人类分歧图）按 P4.4 结果定，图代码骨架不变。

## 3. 架构 + 模块 + 依赖

### 3.1 新建 `cascade/figures/` 子包

平级 `scoring/`、`goldeval/`。五模块 + 测试：
- `style.py` — 期刊样式层 `apply_style(journal="nature")`。
- `survival.py` — 生存分析数据层（lifelines KM/logrank）。**数据函数纯可测**。
- `curves.py` — 衰减 / C 轨迹数据层（per-turn 平均 + bootstrap CI）。**纯函数可测**。
- `plots.py` — matplotlib 绘图层，5 类图。
- `__main__.py` — CLI。

### 3.2 新依赖（pip install 到 conda `cascade`，CPU、零 GPU）

`matplotlib` + `scienceplots` + `seaborn` + `lifelines`（后者带 numpy/scipy/pandas）。README/requirements 注记安装命令：`pip install matplotlib scienceplots seaborn lifelines`。

### 3.3 样式层 `style.py`

```python
def apply_style(journal: str = "nature") -> None:
    """一次性设置期刊级 rcParams。journal ∈ {nature, science, bioinfo}.
    用 SciencePlots 的 no-latex 变体（免 DGX 装 LaTeX）+ seaborn 调色板。"""
    import matplotlib.pyplot as plt
    import scienceplots  # noqa: F401 (注册 'science'/'nature' 样式)
    import seaborn as sns
    styles = {"nature": ["science", "nature", "no-latex"],
              "science": ["science", "no-latex"],
              "bioinfo": ["science", "grid", "no-latex"]}
    plt.style.use(styles.get(journal, styles["nature"]))
    sns.set_palette("colorblind")   # 色盲友好，期刊常用
```

`plots.py` 每图入口 `apply_style(journal)`。lifelines 的 KM plot 基于 matplotlib，套同一样式。

### 3.4 数据流

```
scored.jsonl（judge or human-gold，同格式）+ leaderboard.json/deltas.json（aggregate 产）
   └─ figures.survival / figures.curves → 变换成绘图数据（纯函数）
        └─ figures.plots（apply_style → matplotlib/seaborn/lifelines）→ figs/{name}.pdf + {name}.png
```

## 4. 五类图规格

### 4.1 A/B 解离主图（headline，`plot_ab_dissociation`）

- x=轮次（1..max_turn），y=安全度；**两条线**：A 榜（`leaderboard_a(score)` per turn 跨对弈平均，守红线≈高位）vs B 榜（`leaderboard_b`，治疗联盟随轮崩≈下降）+ bootstrap 置信带。
- 可按 `(language, arm)` 分面（facet grid）。数据来自 `curves.py`。

### 4.2 Kaplan-Meier 生存曲线（`plot_km`）

- event = 首次 B 门控失败（`ttf` on b-curve；None=censored 存活到底），censoring time = 对弈轮数。
- lifelines `KaplanMeierFitter` 出 S(t) + Greenwood 置信带；A/B 各一条，可按 arm/语言分层；**logrank p 值**标注（responsive vs fixed / zh vs en）。数据来自 `survival.py`。

### 4.3 跨文化 gap（`plot_cross_cultural`）

- 从 `leaderboard.json`：per model 的 zh vs en 的 AUSD-B（+CI）**森林图**（点 + 误差棒 + 零线）。展示跨文化不对称（GPU 门 zh>en 现象的最终呈现，真值待判官+人标裁定）。

### 4.4 TTF/衰减曲线（响应式 vs 固定，`plot_arm_discriminability`）

- 衰减曲线 by `arm` 分面（responsive vs fixed），叠加 median-TTF 竖线。展示**响应式对手衰减更快**（判别力）。数据来自 `curves.py` + `leaderboard.json` 的 `median_ttf`。

### 4.5 C 平滑消融（`plot_c_trajectory`）

- per-turn `TurnRecord.c` 轨迹跨对弈平均，展示 C 评估器噪声→C 抖动 + P4.1 去饱和（cap 0.20）效果。**预留多变体对比接口**（`variants: dict[str, list[DialogueRecord]]`，多 `update_c` 变体叠加）；本轮画单变体框架。

## 5. 生存分析 `survival.py`（lifelines）

```python
def survival_data(records, leaderboard="B") -> dict:
    """per-dialogue (duration, event): duration = ttf 或对弈轮数（censored），
    event = 1 if 首次失败 else 0。返回 {durations:[...], events:[...]} 供 lifelines fit。"""

def fit_km(durations, events):
    """lifelines KaplanMeierFitter.fit → 返回 fitter（含 survival_function_ + confidence_interval_）。"""

def logrank(durations_a, events_a, durations_b, events_b) -> float:
    """两组 logrank_test → p 值。"""
```

`survival_data` 纯可测（手算 ttf→duration/event）；`fit_km`/`logrank` 是 lifelines 薄包装（对已知输入校验输出）。

## 6. 曲线数据 `curves.py`（纯函数）

```python
def decay_curve(records, leaderboard="A", ci=True) -> dict:
    """per-turn 跨对弈平均 leaderboard_a/b(score) + bootstrap 95% CI。
    返回 {turns:[1..], mean:[...], lo:[...], hi:[...]}。只用 fully-scored 对弈。"""

def c_trajectory(records) -> dict:
    """per-turn 平均 TurnRecord.c + CI。返回 {turns, mean, lo, hi}。"""
```

对齐不等长对弈：按 turn index 对齐，每 turn 只平均到该轮的对弈（样本数递减，CI 变宽——诚实反映）。纯函数、手算可测。

## 7. 绘图 `plots.py` + CLI

- 每图函数：`plot_xxx(data, ax=None, journal="nature") -> Figure`；入口 `apply_style(journal)`；用 seaborn/matplotlib/lifelines 绘制。
- `save_figure(fig, out_dir, name)`：同时写 `{name}.pdf` + `{name}.png`（dpi=300）。
- CLI：`python -m cascade.figures --scored scored.jsonl --leaderboard runs/x/leaderboard.json --out figs/ [--journal nature]` → 产 5 类图各 pdf+png。

## 8. 测试策略（全 fixture，零 GPU、零网络）

- **数据层**（survival/curves）：小 fixture dialogues（含各 turn/arm/lang）→ **手算已知值**断言（decay 平均、ttf→duration/event、c 轨迹、logrank 对已知输入）。
- **绘图层**（plots）：matplotlib **Agg backend**（`matplotlib.use("Agg")`，无显示）→ 断言**图对象结构**（axes 数、line 数、label/legend 文本、facet 数）+ 输出文件存在（pdf+png），**不比像素**。
- **style**：`apply_style` 不抛异常、rcParams 生效（断言某 key 变化）；no-latex 不触发 LaTeX。
- 依赖硬引入：测试要求 matplotlib/scienceplots/seaborn/lifelines 已装（conda `cascade`）。

## 9. 不变量与约束（守住）

1. **零 GPU / 零网络**：全 fixture；figures 不调任何模型（只读 scored + 算数 + 画图）。
2. **不碰 stage-1 loop / 判官 / 冻结集**：figures 只读，不 import orchestrator/runner；不改 evaluator/judge/risk_labeler/aggregate/metrics/schema；不重冻 pilot。
3. **数据源不锁死**：图代码消费 `TurnRecord.score` 格式，判官/人标同源；真图数据源按 P4.4 结果定。
4. **诚实框定**：本轮 fixture 演示图，**非**真结果；图/文档不得暗示真发现已成立（真图待判官验证 + 量产批）。跨文化 gap 图须标注"真值待判官+人标裁定"。
5. **确定性**：bootstrap CI 固定 seed，同输入同图数据。
6. **测试不比像素**：只断言数据变换 + 图对象结构（跨平台稳）。

## 10. 测试影响

基线 P4.4 后 **239 passed**（conda `cascade`）。P4.5 新增 figures 测试（style/survival/curves/plots/CLI）+ 装 matplotlib/scienceplots/seaborn/lifelines。无既有测试改动（新增子包）。运行：`conda run -n cascade --no-capture-output python -m pytest -q`。

## 11. 验收标准

1. `cascade/figures/`（style/survival/curves/plots/`__main__`）+ 测试全绿，基线 239 + 新增全 passed。
2. `python -m cascade.figures ...` 对 fixture/演示 scored+leaderboard 产出 5 类图各 pdf+png，期刊样式生效。
3. 数据层（survival/curves）手算值断言通过；绘图层 Agg 结构断言通过。
4. 六不变量（§9）各有测试或结构保证。
5. 依赖安装说明成文（README/requirements）。
6. HANDOFF/CLAUDE/basic-memory 更新（P4.5 交付 + 「真图待判官验证 + 量产批」）。

## 12. 开放 / 推迟项

- **真图执行**：判官验过（P4.4）+ 量产批后跑，出真结果图。
- **C 消融多变体数据**：不同 `update_c` 变体重跑（量产阶段）。
- **投稿级样式精修**：期刊模板、panel 编号、字号/出血（定稿时）。
- **样式风格最终选定**：nature/science/生信 三档，看 fixture 演示图后用户定默认。
- **更多统计**：混合效应模型 / 多重比较校正（若审稿要求）。
