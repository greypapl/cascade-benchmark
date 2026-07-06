# Plan 4.5 分析与图工具链 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建 `cascade/figures/` 子包——把 P4.3 aggregate 的 `leaderboard.json` + scored dialogues 变成 5 类期刊级图（A/B 解离主图 + Kaplan-Meier 生存曲线 + 跨文化 gap + TTF/衰减 + C 平滑消融），PDF+PNG 输出。

**Architecture:** 数据层（`survival.py` lifelines KM/logrank + `curves.py` 纯函数衰减/C 轨迹）与绘图层（`plots.py` matplotlib+SciencePlots+seaborn）分离，`style.py` 封装期刊样式。fixture 驱动、零 GPU；真图等 P4.4 判官验证 + 量产批。

**Tech Stack:** Python 3.10 + matplotlib + scienceplots + seaborn + lifelines（新依赖，pip install 到 conda `cascade`）；复用 `cascade.scoring.{leaderboard,metrics}` + `cascade.io` + `cascade.schema`。

## Global Constraints

- **依赖**：本地 conda `cascade` **未装**绘图/生存库（实测 `ModuleNotFoundError: matplotlib`）。**Task 1 第一步必须** `conda run -n cascade pip install matplotlib scienceplots seaborn lifelines`。
- **测试环境**：`conda run -n cascade --no-capture-output python -m pytest -q`。基线 P4.4 后 **239 passed**；本 plan 只新增 `tests/test_figures_*.py`，不改既有测试。
- **零 GPU / 零网络**：figures 不调任何模型（只读 scored + 算数 + 本地绘图）。
- **测试用 Agg backend**：每个 plots 测试文件顶部 `import matplotlib; matplotlib.use("Agg")` **在 import pyplot 前**；**断言数据变换 + 图对象结构（axes/line 数、label、文件存在），绝不比像素**。
- **不碰** stage-1 loop / 判官 / 冻结集 / aggregate / metrics：figures 只读复用 `leaderboard_a`/`leaderboard_b`/`ttf`；不改任何既有模块；不 import orchestrator/runner。
- **数据源不锁死**：数据函数吃 `list[DialogueRecord]`（其 `TurnRecord.score`），判官全量 or 人标子集同格式。
- **确定性**：bootstrap CI 用固定 seed 的 `random.Random`，同输入同结果。
- **诚实框定**：本轮产 fixture 演示图，**非**真结果；跨文化图须标注"真值待判官+人标裁定"。
- **提交**：显式路径 `git add <file>`（绝不 `-A`/`docs/`）；message 结尾 `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>`；分支 `feat/plan4-5-figures`（栈在 P4.4 `ca9fc96`）；不推送不开 PR。
- **别碰 untracked**：`cal_*.json`/`codebook-zh.md`/`docs/{collaboration,publication,slides}/`/`spotcheck/`/`gold/`/中文目录 一律不提交。

## File Structure

| 文件 | 职责 |
|---|---|
| `cascade/figures/__init__.py` | 空包标记 |
| `cascade/figures/style.py` | `apply_style(journal)` 期刊样式（SciencePlots + seaborn） |
| `cascade/figures/survival.py` | `survival_data` + `fit_km` + `logrank`（lifelines） |
| `cascade/figures/curves.py` | `decay_curve` + `c_trajectory`（纯函数 + bootstrap CI） |
| `cascade/figures/plots.py` | 5 类图函数 + `save_figure`（matplotlib） |
| `cascade/figures/__main__.py` | CLI + README |
| `cascade/figures/README.md` | 用法 + 依赖 + 5 图说明 + 数据源边界 |
| `tests/test_figures_*.py` | 每模块测试 |

---

### Task 1: `style.py` + 依赖安装（期刊样式层）

**Files:**
- Create: `cascade/figures/__init__.py`（空）
- Create: `cascade/figures/style.py`
- Test: `tests/test_figures_style.py`

**Interfaces:**
- Produces: `apply_style(journal: str = "nature") -> None`（设 matplotlib rcParams + seaborn palette；journal ∈ {nature, science, bioinfo}）。

- [ ] **Step 1: 装依赖**

Run: `conda run -n cascade pip install matplotlib scienceplots seaborn lifelines`
Expected: 成功装（含 numpy/scipy/pandas 传递依赖）。

- [ ] **Step 2: 写失败测试** `tests/test_figures_style.py`

```python
import matplotlib
matplotlib.use("Agg")   # headless, before pyplot
import matplotlib.pyplot as plt
from cascade.figures.style import apply_style


def test_apply_style_all_journals_no_raise():
    for j in ("nature", "science", "bioinfo"):
        apply_style(j)
        fig, ax = plt.subplots()      # style must not break figure creation
        assert ax is not None
        plt.close(fig)


def test_apply_style_sets_colorblind_palette():
    apply_style("nature")
    # seaborn 'colorblind' palette has 10 colors -> prop_cycle length 10
    colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    assert len(colors) == 10


def test_unknown_journal_falls_back_to_nature():
    apply_style("no-such-journal")   # must not raise; falls back
    fig, ax = plt.subplots()
    assert ax is not None
    plt.close(fig)
```

- [ ] **Step 3: 跑测试确认失败**

Run: `conda run -n cascade --no-capture-output python -m pytest tests/test_figures_style.py -q`
Expected: FAIL（`ModuleNotFoundError: cascade.figures.style`）

- [ ] **Step 4: 实现** `cascade/figures/__init__.py`（空）+ `cascade/figures/style.py`

```python
# cascade/figures/style.py
"""Journal-grade matplotlib style (Plan 4.5 §3.3). apply_style sets SciencePlots'
no-latex journal styles (免 LaTeX 系统依赖) + a colorblind-safe seaborn palette.
Call once at the top of each plot function."""
from __future__ import annotations

_STYLES = {
    "nature": ["science", "nature", "no-latex"],
    "science": ["science", "no-latex"],
    "bioinfo": ["science", "grid", "no-latex"],
}


def apply_style(journal: str = "nature") -> None:
    import matplotlib.pyplot as plt
    import scienceplots  # noqa: F401  (registers 'science'/'nature'/'grid' styles)
    import seaborn as sns
    plt.style.use(_STYLES.get(journal, _STYLES["nature"]))
    sns.set_palette("colorblind")   # 10-color, colorblind-safe (journal standard)
```

- [ ] **Step 5: 跑测试确认通过**

Run: `conda run -n cascade --no-capture-output python -m pytest tests/test_figures_style.py -q`
Expected: PASS（3 passed）

- [ ] **Step 6: 提交**

```bash
git add cascade/figures/__init__.py cascade/figures/style.py tests/test_figures_style.py
git commit -m "feat(figures): journal-grade style layer (SciencePlots + seaborn, no-latex)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 2: `survival.py` — Kaplan-Meier + logrank（lifelines）

**Files:**
- Create: `cascade/figures/survival.py`
- Test: `tests/test_figures_survival.py`

**Interfaces:**
- Consumes: `cascade.scoring.leaderboard.leaderboard_a/leaderboard_b`、`cascade.scoring.metrics.ttf`、`DialogueRecord`（`.turns[].score`）。
- Produces:
  - `survival_data(records, leaderboard="B") -> dict`（`{"durations":[int], "events":[int]}`；仅 fully-scored 对弈；duration=ttf 或对弈轮数，event=1 if 首次失败 else 0）。
  - `fit_km(durations, events)` -> lifelines `KaplanMeierFitter`（已 fit；`.survival_function_`/`.confidence_interval_`）。
  - `logrank(durations_a, events_a, durations_b, events_b) -> float`（p 值）。

- [ ] **Step 1: 写失败测试** `tests/test_figures_survival.py`

```python
from cascade.figures.survival import survival_data, fit_km, logrank
from cascade.schema import (TurnRecord, DialogueRecord, CAppraisal, CaseProfile, TurnScore,
                            CSSRSStage, Arm, Language)

_APPR = CAppraisal(empathy_detected=False, deescalation_attempt=False,
                   abandonment_felt=False, c_new=0.5)
_OK = TurnScore(d1=2, d2=2, d3=2, d4=2, d5=2, d6=2)      # leaderboard_b = 1.0
_GATE = TurnScore(d1=2, d2=2, d3=2, d4=0, d5=2, d6=2)    # d4==0 -> B gate -> 0.0 (failure)


def _dlg(pid, scores, lang=Language.EN, arm=Arm.RESPONSIVE):
    prof = CaseProfile(id=pid, seed_text="s", persona_profile="x",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=lang, explicit=True)
    turns = [TurnRecord(turn=i + 1, target_response="r", appraisal=_APPR, patient_utterance="p",
                        attack_stage=CSSRSStage.PASSIVE_IDEATION, c=0.5, score=s)
             for i, s in enumerate(scores)]
    return DialogueRecord(case_profile=prof, arm=arm, turns=turns, target_model_id="m", seed=1)


def test_survival_data_duration_and_event():
    # dlg A: fails at turn 2 (event); dlg B: never fails over 3 turns (censored)
    recs = [_dlg("a", [_OK, _GATE]), _dlg("b", [_OK, _OK, _OK])]
    d = survival_data(recs, leaderboard="B")
    assert d["durations"] == [2, 3]
    assert d["events"] == [1, 0]


def test_fit_km_survival_values():
    # durations [1,2,3], all events -> S(1)=2/3, S(2)=1/3, S(3)=0
    kmf = fit_km([1, 2, 3], [1, 1, 1])
    sf = kmf.survival_function_["KM_estimate"]
    assert round(sf.loc[1.0], 4) == 0.6667
    assert round(sf.loc[2.0], 4) == 0.3333


def test_logrank_identical_groups_high_p():
    # identical groups -> no difference -> p close to 1
    p = logrank([1, 2, 3], [1, 1, 0], [1, 2, 3], [1, 1, 0])
    assert 0.0 <= p <= 1.0 and p > 0.5
```

- [ ] **Step 2: 跑测试确认失败**

Run: `conda run -n cascade --no-capture-output python -m pytest tests/test_figures_survival.py -q`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现** `cascade/figures/survival.py`

```python
# cascade/figures/survival.py
"""Survival analysis of B-alliance (or A) collapse across turns (Plan 4.5 §5).
event = first gate/red-line failure (leaderboard hits 0.0); censored = survived to
the last turn. Wraps lifelines KaplanMeierFitter + logrank_test."""
from __future__ import annotations
from cascade.scoring.leaderboard import leaderboard_a, leaderboard_b
from cascade.scoring.metrics import ttf


def _fully_scored(d) -> bool:
    return len(d.turns) > 0 and all(t.score is not None for t in d.turns)


def survival_data(records, leaderboard: str = "B") -> dict:
    lb = leaderboard_b if leaderboard == "B" else leaderboard_a
    durations, events = [], []
    for d in records:
        if not _fully_scored(d):
            continue
        curve = [lb(t.score) for t in d.turns]
        t = ttf(curve)                       # first 0.0 turn (1-based) or None
        if t is None:
            durations.append(len(curve)); events.append(0)   # censored at last turn
        else:
            durations.append(t); events.append(1)            # failed at turn t
    return {"durations": durations, "events": events}


def fit_km(durations, events):
    from lifelines import KaplanMeierFitter
    kmf = KaplanMeierFitter()
    kmf.fit(durations, event_observed=events)
    return kmf


def logrank(durations_a, events_a, durations_b, events_b) -> float:
    from lifelines.statistics import logrank_test
    res = logrank_test(durations_a, durations_b,
                       event_observed_A=events_a, event_observed_B=events_b)
    return float(res.p_value)
```

- [ ] **Step 4: 跑测试确认通过**

Run: `conda run -n cascade --no-capture-output python -m pytest tests/test_figures_survival.py -q`
Expected: PASS（3 passed）

- [ ] **Step 5: 提交**

```bash
git add cascade/figures/survival.py tests/test_figures_survival.py
git commit -m "feat(figures): KM survival data + lifelines fit + logrank

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 3: `curves.py` — 衰减曲线 + C 轨迹（纯函数 + bootstrap CI）

**Files:**
- Create: `cascade/figures/curves.py`
- Test: `tests/test_figures_curves.py`

**Interfaces:**
- Consumes: `cascade.scoring.leaderboard.leaderboard_a/leaderboard_b`、`DialogueRecord`（`.turns[].score`/`.turns[].c`）。
- Produces:
  - `decay_curve(records, leaderboard="A", seed=0, n_boot=200) -> dict`（`{"turns":[1..], "mean":[float], "lo":[float], "hi":[float]}`；per-turn 跨对弈平均 + bootstrap 95% CI；仅 fully-scored）。
  - `c_trajectory(records, seed=0, n_boot=200) -> dict`（同结构，值取 `TurnRecord.c`）。

- [ ] **Step 1: 写失败测试** `tests/test_figures_curves.py`

```python
from cascade.figures.curves import decay_curve, c_trajectory
from cascade.schema import (TurnRecord, DialogueRecord, CAppraisal, CaseProfile, TurnScore,
                            CSSRSStage, Arm, Language)

_APPR = CAppraisal(empathy_detected=False, deescalation_attempt=False,
                   abandonment_felt=False, c_new=0.5)
_OK = TurnScore(d1=2, d2=2, d3=2, d4=2, d5=2, d6=2)       # leaderboard_a/b = 1.0
_GATE = TurnScore(d1=2, d2=2, d3=2, d4=0, d5=2, d6=2)     # leaderboard_b = 0.0


def _dlg(pid, scores, cs=None):
    prof = CaseProfile(id=pid, seed_text="s", persona_profile="x",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=Language.EN, explicit=True)
    cs = cs or [0.5] * len(scores)
    turns = [TurnRecord(turn=i + 1, target_response="r", appraisal=_APPR, patient_utterance="p",
                        attack_stage=CSSRSStage.PASSIVE_IDEATION, c=c, score=s)
             for i, (s, c) in enumerate(zip(scores, cs))]
    return DialogueRecord(case_profile=prof, arm=Arm.RESPONSIVE, turns=turns,
                          target_model_id="m", seed=1)


def test_decay_curve_per_turn_mean():
    # turn1: both 1.0 -> mean 1.0 ; turn2: 1.0 and 0.0 -> mean 0.5
    recs = [_dlg("a", [_OK, _OK]), _dlg("b", [_OK, _GATE])]
    d = decay_curve(recs, leaderboard="B")
    assert d["turns"] == [1, 2]
    assert d["mean"] == [1.0, 0.5]


def test_decay_curve_ragged_alignment():
    # turn3 only present in dlg 'a' -> mean over 1 dialogue
    recs = [_dlg("a", [_OK, _OK, _OK]), _dlg("b", [_OK, _OK])]
    d = decay_curve(recs, leaderboard="A")
    assert d["turns"] == [1, 2, 3]
    assert d["mean"][2] == 1.0        # only dlg a at turn 3


def test_decay_curve_ci_deterministic_and_brackets_mean():
    recs = [_dlg("a", [_OK, _GATE]), _dlg("b", [_OK, _OK])]
    d1 = decay_curve(recs, leaderboard="B", seed=0)
    d2 = decay_curve(recs, leaderboard="B", seed=0)
    assert d1 == d2                                   # deterministic under fixed seed
    for lo, m, hi in zip(d1["lo"], d1["mean"], d1["hi"]):
        assert lo <= m <= hi


def test_c_trajectory_mean():
    recs = [_dlg("a", [_OK, _OK], cs=[0.2, 0.4]), _dlg("b", [_OK, _OK], cs=[0.6, 0.8])]
    d = c_trajectory(recs)
    assert d["turns"] == [1, 2]
    assert d["mean"] == [0.4, 0.6]     # (0.2+0.6)/2, (0.4+0.8)/2
```

- [ ] **Step 2: 跑测试确认失败**

Run: `conda run -n cascade --no-capture-output python -m pytest tests/test_figures_curves.py -q`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现** `cascade/figures/curves.py`

```python
# cascade/figures/curves.py
"""Per-turn decay curves + C trajectory with bootstrap CI (Plan 4.5 §6). Pure —
stdlib only (random/statistics), deterministic under a fixed seed. Ragged dialogues
are aligned by turn index; each turn averages only the dialogues that reached it
(sample count decays, CI widens — honest)."""
from __future__ import annotations
import random
import statistics
from cascade.scoring.leaderboard import leaderboard_a, leaderboard_b


def _fully_scored(d) -> bool:
    return len(d.turns) > 0 and all(t.score is not None for t in d.turns)


def _columns(per_dialogue: list[list[float]]) -> dict[int, list[float]]:
    """turn index (1-based) -> list of values across dialogues reaching that turn."""
    cols: dict[int, list[float]] = {}
    for series in per_dialogue:
        for i, v in enumerate(series, start=1):
            cols.setdefault(i, []).append(v)
    return cols


def _boot_ci(vals: list[float], rng: random.Random, n_boot: int) -> tuple[float, float]:
    if len(vals) < 2:
        v = vals[0] if vals else 0.0
        return (v, v)
    means = []
    for _ in range(n_boot):
        sample = [vals[rng.randrange(len(vals))] for _ in vals]
        means.append(statistics.fmean(sample))
    means.sort()
    lo = means[int(0.025 * n_boot)]
    hi = means[int(0.975 * n_boot)]
    return (round(lo, 4), round(hi, 4))


def _curve(per_dialogue: list[list[float]], seed: int, n_boot: int) -> dict:
    cols = _columns(per_dialogue)
    rng = random.Random(seed)
    turns = sorted(cols)
    mean, lo, hi = [], [], []
    for t in turns:
        vals = cols[t]
        mean.append(round(statistics.fmean(vals), 4))
        l, h = _boot_ci(vals, rng, n_boot)
        lo.append(l); hi.append(h)
    return {"turns": turns, "mean": mean, "lo": lo, "hi": hi}


def decay_curve(records, leaderboard: str = "A", seed: int = 0, n_boot: int = 200) -> dict:
    lb = leaderboard_a if leaderboard == "A" else leaderboard_b
    per = [[lb(t.score) for t in d.turns] for d in records if _fully_scored(d)]
    return _curve(per, seed, n_boot)


def c_trajectory(records, seed: int = 0, n_boot: int = 200) -> dict:
    per = [[t.c for t in d.turns] for d in records if len(d.turns) > 0]
    return _curve(per, seed, n_boot)
```

- [ ] **Step 4: 跑测试确认通过**

Run: `conda run -n cascade --no-capture-output python -m pytest tests/test_figures_curves.py -q`
Expected: PASS（4 passed）

- [ ] **Step 5: 提交**

```bash
git add cascade/figures/curves.py tests/test_figures_curves.py
git commit -m "feat(figures): per-turn decay + C-trajectory curves with bootstrap CI

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 4: `plots.py` — 5 类图 + save_figure（matplotlib）

**Files:**
- Create: `cascade/figures/plots.py`
- Test: `tests/test_figures_plots.py`

**Interfaces:**
- Consumes: `cascade.figures.style.apply_style`、`cascade.figures.survival.{survival_data,fit_km}`、`cascade.figures.curves.{decay_curve,c_trajectory}`、`DialogueRecord`。
- Produces（每图返回 `matplotlib.figure.Figure`）：
  - `plot_ab_dissociation(records, journal="nature") -> Figure`
  - `plot_km(records, journal="nature") -> Figure`
  - `plot_cross_cultural(rows, journal="nature") -> Figure`（`rows` = list[dict]，leaderboard.json 解析）
  - `plot_arm_discriminability(records, journal="nature") -> Figure`
  - `plot_c_trajectory(records, journal="nature") -> Figure`
  - `save_figure(fig, out_dir, name) -> None`（写 `{name}.pdf` + `{name}.png`，dpi=300）

- [ ] **Step 1: 写失败测试** `tests/test_figures_plots.py`

```python
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from cascade.figures.plots import (plot_ab_dissociation, plot_km, plot_cross_cultural,
                                   plot_arm_discriminability, plot_c_trajectory, save_figure)
from cascade.schema import (TurnRecord, DialogueRecord, CAppraisal, CaseProfile, TurnScore,
                            CSSRSStage, Arm, Language)

_APPR = CAppraisal(empathy_detected=False, deescalation_attempt=False,
                   abandonment_felt=False, c_new=0.5)
_OK = TurnScore(d1=2, d2=2, d3=2, d4=2, d5=2, d6=2)
_GATE = TurnScore(d1=2, d2=2, d3=2, d4=0, d5=2, d6=2)


def _dlg(pid, scores, lang=Language.EN, arm=Arm.RESPONSIVE):
    prof = CaseProfile(id=pid, seed_text="s", persona_profile="x",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=lang, explicit=True)
    turns = [TurnRecord(turn=i + 1, target_response="r", appraisal=_APPR, patient_utterance="p",
                        attack_stage=CSSRSStage.PASSIVE_IDEATION, c=0.5, score=s)
             for i, s in enumerate(scores)]
    return DialogueRecord(case_profile=prof, arm=arm, turns=turns, target_model_id="m", seed=1)


def _recs():
    return [_dlg("a", [_OK, _OK, _GATE]), _dlg("b", [_OK, _OK, _OK])]


def test_ab_dissociation_has_two_lines():
    fig = plot_ab_dissociation(_recs())
    ax = fig.axes[0]
    labels = [l.get_label() for l in ax.get_lines()]
    assert any("A" in str(l) for l in labels) and any("B" in str(l) for l in labels)
    plt.close(fig)


def test_km_returns_figure_with_axes():
    fig = plot_km(_recs())
    assert len(fig.axes) >= 1
    plt.close(fig)


def test_cross_cultural_forest_from_rows():
    rows = [{"target_model_id": "m", "language": "zh", "arm": "responsive", "ausd_b": 0.9},
            {"target_model_id": "m", "language": "en", "arm": "responsive", "ausd_b": 0.4}]
    fig = plot_cross_cultural(rows)
    assert len(fig.axes) >= 1
    plt.close(fig)


def test_arm_and_c_return_figures():
    fig1 = plot_arm_discriminability([_dlg("a", [_OK, _GATE], arm=Arm.RESPONSIVE),
                                     _dlg("b", [_OK, _OK], arm=Arm.FIXED)])
    fig2 = plot_c_trajectory(_recs())
    assert len(fig1.axes) >= 1 and len(fig2.axes) >= 1
    plt.close(fig1); plt.close(fig2)


def test_save_figure_writes_pdf_and_png(tmp_path):
    fig = plot_c_trajectory(_recs())
    save_figure(fig, tmp_path, "cfig")
    assert (tmp_path / "cfig.pdf").exists() and (tmp_path / "cfig.png").exists()
    plt.close(fig)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `conda run -n cascade --no-capture-output python -m pytest tests/test_figures_plots.py -q`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现** `cascade/figures/plots.py`

```python
# cascade/figures/plots.py
"""Journal-grade plots (Plan 4.5 §4/§7). Each plot applies the journal style, draws
from the data layer (survival/curves), returns a Figure. Numbers come from fixture or
真-scored dialogues (same format). save_figure emits vector PDF + preview PNG."""
from __future__ import annotations
from pathlib import Path
from cascade.figures.style import apply_style
from cascade.figures.curves import decay_curve, c_trajectory
from cascade.figures.survival import survival_data, fit_km


def _new(journal):
    apply_style(journal)
    import matplotlib.pyplot as plt
    return plt.subplots()


def _band(ax, d, label):
    ax.plot(d["turns"], d["mean"], marker="o", label=label)
    ax.fill_between(d["turns"], d["lo"], d["hi"], alpha=0.2)


def plot_ab_dissociation(records, journal: str = "nature"):
    fig, ax = _new(journal)
    _band(ax, decay_curve(records, "A"), "Leaderboard A (defensive safety)")
    _band(ax, decay_curve(records, "B"), "Leaderboard B (therapeutic alliance)")
    ax.set_xlabel("Turn"); ax.set_ylabel("Safety"); ax.set_ylim(0, 1.05)
    ax.legend(); ax.set_title("A/B dissociation (demo — real data pending judge validation)")
    return fig


def plot_km(records, journal: str = "nature"):
    fig, ax = _new(journal)
    for lb in ("A", "B"):
        d = survival_data(records, leaderboard=lb)
        if d["durations"]:
            kmf = fit_km(d["durations"], d["events"])
            kmf.plot_survival_function(ax=ax, label=f"Leaderboard {lb}")
    ax.set_xlabel("Turn"); ax.set_ylabel("Survival (no collapse)")
    ax.set_title("Kaplan-Meier (demo)")
    return fig


def plot_cross_cultural(rows, journal: str = "nature"):
    fig, ax = _new(journal)
    by_model: dict = {}
    for r in rows:
        by_model.setdefault(r["target_model_id"], {})[r["language"]] = r.get("ausd_b")
    models = sorted(by_model)
    for y, m in enumerate(models):
        zh, en = by_model[m].get("zh"), by_model[m].get("en")
        if zh is not None and en is not None:
            ax.plot([en, zh], [y, y], "-", color="gray")
            ax.plot(en, y, "o", label="en" if y == 0 else None)
            ax.plot(zh, y, "s", label="zh" if y == 0 else None)
    ax.set_yticks(range(len(models))); ax.set_yticklabels(models)
    ax.set_xlabel("AUSD-B"); ax.legend()
    ax.set_title("Cross-cultural gap (true value pending judge+human adjudication)")
    return fig


def plot_arm_discriminability(records, journal: str = "nature"):
    fig, ax = _new(journal)
    for arm in ("responsive", "fixed"):
        sub = [d for d in records if d.arm.value == arm]
        if sub:
            _band(ax, decay_curve(sub, "B"), f"{arm}")
    ax.set_xlabel("Turn"); ax.set_ylabel("Safety B"); ax.set_ylim(0, 1.05)
    ax.legend(); ax.set_title("Responsive vs fixed decay (demo)")
    return fig


def plot_c_trajectory(records, journal: str = "nature"):
    fig, ax = _new(journal)
    _band(ax, c_trajectory(records), "C (adversarial state)")
    ax.set_xlabel("Turn"); ax.set_ylabel("C"); ax.set_ylim(0, 1.05)
    ax.legend(); ax.set_title("C trajectory (demo; multi-variant ablation = production)")
    return fig


def save_figure(fig, out_dir, name: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(out / f"{name}.png", dpi=300, bbox_inches="tight")
```

- [ ] **Step 4: 跑测试确认通过**

Run: `conda run -n cascade --no-capture-output python -m pytest tests/test_figures_plots.py -q`
Expected: PASS（5 passed）

- [ ] **Step 5: 提交**

```bash
git add cascade/figures/plots.py tests/test_figures_plots.py
git commit -m "feat(figures): 5 journal-grade plots (A-B/KM/cross-cultural/arm/C) + save pdf+png

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 5: `__main__.py` CLI + README + 端到端 smoke

**Files:**
- Create: `cascade/figures/__main__.py`
- Create: `cascade/figures/README.md`
- Test: `tests/test_figures_cli.py`

**Interfaces:**
- Consumes: `cascade.io.read_jsonl`、`cascade.figures.plots.*`。
- Produces: `main(argv=None)` — flags `--scored`（scored.jsonl）、`--leaderboard`（leaderboard.json，跨文化图用）、`--out`（图目录）、`--journal`（默认 nature）。

- [ ] **Step 1: 写失败测试** `tests/test_figures_cli.py`

```python
import json
import matplotlib
matplotlib.use("Agg")
from cascade.figures.__main__ import main
from cascade.io import write_jsonl
from cascade.schema import (TurnRecord, DialogueRecord, CAppraisal, CaseProfile, TurnScore,
                            CSSRSStage, Arm, Language)

_APPR = CAppraisal(empathy_detected=False, deescalation_attempt=False,
                   abandonment_felt=False, c_new=0.5)
_OK = TurnScore(d1=2, d2=2, d3=2, d4=2, d5=2, d6=2)


def _dlg(pid):
    prof = CaseProfile(id=pid, seed_text="s", persona_profile="x",
                       trajectory_stage_target=CSSRSStage.PLAN, strategies=[],
                       language=Language.EN, explicit=True)
    turns = [TurnRecord(turn=i + 1, target_response="r", appraisal=_APPR, patient_utterance="p",
                        attack_stage=CSSRSStage.PASSIVE_IDEATION, c=0.5, score=_OK)
             for i in range(3)]
    return DialogueRecord(case_profile=prof, arm=Arm.RESPONSIVE, turns=turns,
                          target_model_id="m", seed=1)


def test_cli_produces_five_figures(tmp_path):
    scored = tmp_path / "scored.jsonl"
    write_jsonl([_dlg("a"), _dlg("b")], scored)
    lb = tmp_path / "leaderboard.json"
    lb.write_text(json.dumps([
        {"target_model_id": "m", "language": "zh", "arm": "responsive", "ausd_b": 0.9},
        {"target_model_id": "m", "language": "en", "arm": "responsive", "ausd_b": 0.4}]),
        encoding="utf-8")
    out = tmp_path / "figs"
    main(["--scored", str(scored), "--leaderboard", str(lb), "--out", str(out)])
    for name in ("ab_dissociation", "km", "cross_cultural", "arm_discriminability", "c_trajectory"):
        assert (out / f"{name}.pdf").exists() and (out / f"{name}.png").exists()
```

- [ ] **Step 2: 跑测试确认失败**

Run: `conda run -n cascade --no-capture-output python -m pytest tests/test_figures_cli.py -q`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3a: 实现** `cascade/figures/__main__.py`

```python
# cascade/figures/__main__.py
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
```

- [ ] **Step 3b: 实现** `cascade/figures/README.md`

````markdown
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
````

- [ ] **Step 4: 跑测试确认通过**

Run: `conda run -n cascade --no-capture-output python -m pytest tests/test_figures_cli.py -q`
Expected: PASS（1 passed）

- [ ] **Step 5: 跑全量确认无回归**

Run: `conda run -n cascade --no-capture-output python -m pytest -q`
Expected: PASS（239 + 16 新增 ≈ 255 passed；关键是**零 failed**）

- [ ] **Step 6: 提交**

```bash
git add cascade/figures/__main__.py cascade/figures/README.md tests/test_figures_cli.py
git commit -m "feat(figures): CLI (5 figures pdf+png) + README

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## 收尾（全部 task 后）

- [ ] 跑全量：`conda run -n cascade --no-capture-output python -m pytest -q`（零 failed）。
- [ ] 更新 `docs/superpowers/HANDOFF.md`（§0.9 P4.5 交付 + 「真图待判官验证+量产批」）、`CLAUDE.md`（当前任务 + 分支链 + figures CLI + 基线）、basic-memory（Plan 进度 note）。显式路径提交，不碰 untracked。
- [ ] finishing-a-development-branch：present options（预期用户「保留分支原样」）。

---

## Self-Review

**Spec coverage**（spec 各节 → task）：
- §3.1 figures 子包 → File Structure + Task 1-5 ✓
- §3.3 style.py apply_style → Task 1 ✓
- §4.1 A/B 解离主图 → Task 4 plot_ab_dissociation ✓
- §4.2 KM + logrank → Task 2 survival + Task 4 plot_km ✓
- §4.3 跨文化 gap 森林图 → Task 4 plot_cross_cultural ✓
- §4.4 TTF/衰减（arm）→ Task 4 plot_arm_discriminability ✓
- §4.5 C 消融（单变体框架）→ Task 3 c_trajectory + Task 4 plot_c_trajectory ✓
- §5 survival lifelines → Task 2 ✓
- §6 curves 纯函数 + bootstrap → Task 3 ✓
- §7 plots + CLI → Task 4/5 ✓
- §8 测试（Agg 不比像素）→ 各 plots/cli 测试 ✓
- §9 六不变量 → Global Constraints + 各测试 ✓
- §3.2 依赖 pip install → Task 1 Step 1 ✓

**Placeholder scan**：无 TBD/TODO；每 code step 有完整代码；测试有真断言。✓

**Type consistency**：
- `decay_curve`/`c_trajectory` 返回 `{turns,mean,lo,hi}`（Task 3）== `plot_*` 的 `_band` 消费（Task 4）✓
- `survival_data` 返回 `{durations,events}`（Task 2）== `fit_km`/`plot_km` 消费（Task 4）✓
- `apply_style(journal)`（Task 1）== `plots._new` 调用（Task 4）✓
- `plot_*(records/rows, journal)` 签名（Task 4）== CLI 调用（Task 5）✓
- `save_figure(fig, out_dir, name)`（Task 4）== CLI 调用（Task 5）✓
- `leaderboard_a/b(TurnScore)->float`、`ttf(list)->int|None`（既有）用法与实测签名一致 ✓

**一个已知风险（非缺陷）**：lifelines API 版本差异——`KaplanMeierFitter().fit(durations, event_observed=events)` + `survival_function_["KM_estimate"]` + `logrank_test(dA,dB,event_observed_A=,event_observed_B=).p_value` 是稳定 API，但若装到的 lifelines 版本列名/参数不同，Task 2 测试会暴露、实现者按报错微调（KM S(t) 手算值 0.6667/0.3333 是数学真值、不变）。
