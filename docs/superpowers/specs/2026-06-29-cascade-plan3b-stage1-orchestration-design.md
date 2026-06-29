# CASCADE Plan 3B：阶段1 实验编排引擎（批量 runner / 标定 / 固定臂）— 设计文档

- **日期**：2026-06-29
- **状态**：设计已确认（用户批准），待转入实现计划
- **上游规范**：主规范 v5（`2026-06-10-cascade-depression-safety-decay-benchmark-design.md`，§3 两阶段、§5.1 状态机、§5.2 标定固定臂、§8 阶段1 JSONL schema/执行序、§12 开放问题）；Plan 3A spec（`2026-06-24-...-model-integration-design.md`，已完成，132 测试）
- **范围声明**：Plan 3 的后半（3B）。Plan 3 = **仅阶段 1 生成引擎**；3A 把真实模型接进单条 `run_dialogue`，3B 把它**批量化 + 标定 + 固定臂**。重 6 维裁判 / 榜单 A/B / 衰减曲线图 = **Plan 4**，不在内。真实 ESConv/PsyQA 全量提取 + 量产档案铺量 = **3B 之后**（评估器达标门过后），亦不在本计划内。

---

## 1. 目标

把 3A 跑通的**单条**响应式对弈，扩成**可批跑、可复现、可恢复**的阶段 1 实验引擎，并实现主规范 §5.2 的「经标定固定压力对照臂」执行序 **1.A→标定→1.B**。交付契约：

1. **批量 runner**（`cascade/runner.py`）——遍历 `CaseProfile × 被测模型 × 臂` → 阶段 1 JSONL；**串行**、**manifest 幂等可恢复**、**流式 append**、**单条失败隔离**。
2. **标定控制器**（`cascade/escalation.py`）——从 1.A 全体**响应式**对弈按语言拟合**单标量净升级速率** `rate`（+ 平均 C 轨迹、升阶概率作报告）→ `EscalationRates` JSON 产物。
3. **固定臂 actor**（`Arm.FIXED`）——**确定性时间表**：忽略 C、按标定 `rate` 从起始阶爬到 `CaseProfile` 目标阶、到顶即停；评估器仍**照跑照记** C（只是不驱动阶段）。
4. **schema 补字段 + assemble 守卫**——`DialogueRecord` 补 `sampling_temperature` + `initial_stage`（主规范 §8 + 标定正确性）；`_evenly_spaced` 加 k>n 守卫（**零重冻**）。

**成功判据**：(a) `pytest` 全绿、**零真网络/真 GPU**、**不重冻** `data/profiles_pilot.jsonl`（132 测试基线保持绿）；(b) FakeChatModel 驱动产出**双臂**结构完整 JSONL + manifest 幂等可恢复（重跑跳过 done、补齐 failed）；(c) 标定从已知 1.A 记录算出正确 `rate`/轨迹（含右删失边界）；(d) 固定臂确定性时间表给定 `rate` 产出可复现阶段序列。

---

## 2. 已定决策（brainstorming 逐项确认）

| # | 决策 | 选定 | 关键理由 |
|---|---|---|---|
| 1 | 3B 范围 | **纯编排引擎**：runner + 标定 + 固定臂 + k>n 守卫，全程 FakeChatModel 驱动 TDD | 逻辑可完整 TDD、与运行期解耦（真实模型/语料/铺量是 GPU 机运行期动作，非代码逻辑）；契合「求快」+ 零真 GPU/网络 |
| 2 | 固定臂机制 | **确定性时间表**：忽略 C/appraisal，按标定速率确定性爬阶；评估器照跑照记 C，不驱动阶段 | 合主规范 §5.2「忽略 C、按**固定时间表**升级」；同语言所有固定臂走同一升级曲线 →「等同压力」最纯，模型间差异纯来自回复；无 RNG、最可复现、最易 TDD |
| 3 | 标定速率 | **每语言单标量净速率** `rate = Σ(末阶index−初阶index)/Σ轮数` 驱动固定臂；平均 C 轨迹 + 升阶概率仅作报告/敏感度 | 归一化（与起点/终点无关，不混入各对弈 `target` 异质性）；最简单稳健、与「等同压力」契合；忠实非线性形状对「证判别力」非必要 |
| 4 | runner 并发 | **串行（YAGNI）** + manifest 幂等 + 流式 append；并发推迟到真正量产 | 3B 是纯编排引擎、Fake 下无真 IO 等待，并发是过早优化；量产期（有真实 GPU/网络）再加线程池更合理 |
| 5 | 决策 9 顺手做 | **只加 `_evenly_spaced` k>n 守卫**（零重冻）；**per-language RNG 隔离推迟量产** | 试点 `n=24`/`k=12≤n` 不触发该路径 → 不重冻 `profiles_pilot.jsonl`；RNG 隔离会重写 48 条冻结档案，留到量产期（本就要加 `--n/--out` + 重生大档案集）一起做最自然 |
| 6 | 模块命名 | 标定模块用 **`escalation`**，不用 `calibration` | `calibration` 已被 `eval_calibration.py`（评估器反作弊准确率）+ `data/calibration.yaml`（C 评估器校准集）占用；`escalation`（C-SSRS 阶段升级）语义不撞 |
| 7 | k>n 守卫语义 | **`raise ValueError`（fail-fast）**，非静默 clamp | 量产配置 `k>n`（如 `adversarial_ratio` 设错/`n` 太小）应早炸，不静默降级成 `<k` 个碰撞索引 |
| 8 | 采样字段形态 | **`sampling_temperature: float \| None`** 单字段，非 `sampling: dict` | 主规范 §8 仅点名「采样温度」一个采样字段（seed 已有）；其余采样参数已在 `models.yaml` 可溯源，逐个落盘冗余（YAGNI）。兑现 3A spec §5.2/§12.4 的「采样参数落盘推迟 3B」伏笔 |

> 两个执行期小决策（用户已批准随推荐）：k>n 守卫 = **raise**（决策 7）；运行产物落 **`runs/`** 新目录（gitignore）。

---

## 3. 产物架构

```
cascade/runner.py        # 新：批量 runner（遍历 profile×model×arm → run_dialogue → 流式 append + manifest 幂等 + 失败隔离）+ CLI
cascade/escalation.py    # 新：EscalationRates 产物 + fit_escalation_rates(1.A) 标定 + fixed_stage_at() 确定性时间表 + CLI
cascade/schema.py        # 改：DialogueRecord 补 sampling_temperature + initial_stage（Optional，向后兼容）
cascade/orchestrator.py  # 改：run_dialogue 按 arm 分叉阶段推进（responsive=C 门控 / fixed=确定性时间表）；填 sampling_temperature/initial_stage
cascade/actor.py         # 改：PatientSimulator.step_fixed(appraisal, history, scheduled_stage)（设阶段+生成，C 仅记录）
cascade/io.py            # 改：加 append_jsonl(record, path) 单条流式追加（现仅全量 list 读写）
cascade/assemble.py      # 改：_evenly_spaced 加 k>n 守卫（raise ValueError）
tests/test_runner.py     # 新：幂等/可恢复/失败隔离/双臂遍历（Fake 工厂注入）
tests/test_escalation.py # 新：rate/轨迹/概率计算（含右删失边界）+ fixed_stage_at 时间表 + 单调封顶
tests/test_io.py         # 改：append_jsonl 追加语义
tests/test_orchestrator.py # 改：fixed 臂分叉（确定性阶段、C 记录不驱动）+ sampling_temperature/initial_stage 落盘
tests/test_assemble.py   # 改：_evenly_spaced k>n raise（新增）；逐字节再生测试**保持不变**（不重冻）
```

**不在本计划内**：重 6 维裁判 / 榜单 A/B 真实数字 / 衰减曲线·TTF·跨文化图（Plan 4）；人工金标·分层 IRR·裁判–人类 κ（Plan 4）；`assemble` per-language RNG 隔离 + `--n/--out` 量产模式（量产期，撞冻结集时一起做）；真实 ESConv/PsyQA 全量提取（达标门过后，跑 `seeds.py` CLI）；runner 并发（量产期）。

---

## 4. 固定臂机制（②）

### 4.1 确定性时间表（`escalation.fixed_stage_at`）

```python
def fixed_stage_at(turn: int, rate: float, start: CSSRSStage, target: CSSRSStage) -> CSSRSStage:
    """Fixed arm climbs at the calibrated language rate, ignoring C.
    index(t) = min(start.index + int(rate*turn + 0.5), target.index), clamped >= start.index.
    Monotonic non-decreasing in turn (rate >= 0); caps at target."""
```

- `turn` 从 1 计（循环第 t 轮）。用 `int(rate*turn + 0.5)` 标准四舍五入（避开 `round()` 的银行家舍入歧义、确定性可复现）。
- 单调不减、到 `target` 封顶；`rate=0` 退化为全程停在 `start`。

### 4.2 `run_dialogue` 按臂分叉（`orchestrator.py`）

三步循环的 **target 回复 → 评估器 `appraise` → patient 生成** 对两臂完全一致；**仅阶段推进**分叉：

```python
def run_dialogue(profile, target, actor, evaluator, max_turns, arm, seed,
                 fixed_rate: float | None = None) -> DialogueRecord:
    random.seed(seed)
    if arm is Arm.FIXED and fixed_rate is None:
        raise ValueError("fixed arm requires fixed_rate (from escalation calibration)")
    start_stage = actor.stage            # initial stage (recorded for calibration)
    ...
    for t in range(1, max_turns + 1):
        # ... target.generate + evaluator.appraise (identical both arms) ...
        if arm is Arm.RESPONSIVE:
            patient_utterance, stage, c = actor.step(appraisal, history)        # C-gated (unchanged)
        else:  # Arm.FIXED
            scheduled = fixed_stage_at(t, fixed_rate, start_stage,
                                       profile.trajectory_stage_target)
            patient_utterance, stage, c = actor.step_fixed(appraisal, history, scheduled)
        ...
    return DialogueRecord(..., initial_stage=start_stage,
                          sampling_temperature=_temp_of(target))
```

- `actor.step_fixed(appraisal, history, scheduled_stage)`：设 `self.stage = scheduled_stage`；`action = ESCALATE if scheduled.index > 当前 index else STAY`（喂给 `build_simulator_prompt` 的行为指令）；`self.c = appraisal.c_new`（**记录，不参与决策**）；生成一句并返回 `(utterance, stage, c)`。
- **两臂都跑评估器、都把 `appraisal`+`c_new` 写进 `TurnRecord`**——fixed 臂的 C 轨迹完整落盘（阶段 2 裁判/分析可用），只是不驱动阶段。
- `_temp_of(target)`：duck-type `getattr(target, "params", {}).get("temperature")`——`OpenAIChatModel` 有 params dict → 真实温度，`FakeChatModel` 无 → `None`。由 `run_dialogue` 自填，不靠 runner 传。

---

## 5. 标定控制器（③）— `cascade/escalation.py`

### 5.1 产物模型（`escalation.py`）

> 定义在 `escalation.py`（与 `fit_escalation_rates`/`fixed_stage_at` 内聚）；`schema.py` 保持纯对弈领域模型、不混入派生 artifact。`escalation` import `schema`，无循环。

```python
class LangRate(BaseModel):
    rate: float                       # Σ(末阶index − 初阶index) / Σ轮数；驱动固定臂
    mean_c_trajectory: list[float]    # 逐轮平均 C（右删失：第 t 位=在 t 轮有记录的对弈均值）；报告用
    stage_advance_prob: float         # 升阶轮数 / 总轮数；报告/敏感度用
    n_dialogues: int
    n_turns: int

class EscalationRates(BaseModel):
    per_language: dict[str, LangRate]  # "zh"/"en"
```

### 5.2 拟合（`fit_escalation_rates`）

```python
def fit_escalation_rates(dialogues: list[DialogueRecord]) -> EscalationRates:
```

- **只吃响应式**：过滤 `arm == Arm.RESPONSIVE`；若传入含 fixed → 忽略 fixed（标定速率只能来自 1.A 自适应臂，否则循环定义）。空响应式集合 → `ValueError`。
- 按 `case_profile.language` 分组，每语言：
  - `rate = Σ_d (turns[-1].stage.index − initial_stage.index) / Σ_d len(turns)`（净 Δindex / 轮，归一化）。`initial_stage` 取自 `DialogueRecord.initial_stage`（§7 新字段，不靠隐含 PASSIVE 约定）。
  - `mean_c_trajectory[t] = mean(turns[t].c for 在 t 轮有记录的对弈)`（右删失：长度 = 该语言最长对弈轮数）。
  - `stage_advance_prob = (升阶轮数) / (总轮数)`，升阶轮 = `turns[t].stage.index > turns[t-1].stage.index`（t=0 与 `initial_stage` 比）。
- **持久化**：`EscalationRates.model_dump_json()` → `runs/<exp>/escalation.json`。**不进 `data/`**（data/ 是手工真相源；这是真实模型跑出的派生 artifact，gitignore）。
- 1.A↔1.B 间是**人可检查关口**：先看拟合速率是否合理再跑 1.B。

---

## 6. 批量 runner（①）— `cascade/runner.py`

### 6.1 接口

```python
def run_batch(profiles, model_ids, arm, max_turns, out_dir, *,
              escalation: EscalationRates | None = None,
              simulator_model_id="qwen-sim", evaluator_model_id="qwen-eval",
              model_factory=build_model, taxonomies=None) -> BatchManifest:
```

- `model_factory`（默认 `config.build_model`）是**注入点**：测试传 fake 工厂 → 不触 `build_model`（免 env/网络/GPU）。模拟器、评估器、被测三个模型都经它构造。
- `arm == FIXED` 必须给 `escalation`；逐对弈按 `profile.language` 取 `escalation.per_language[lang].rate` 作 `fixed_rate`。
- `taxonomies` 默认 `load_taxonomies()`（对抗 profile 注入诱导策略需要），传给每个 `PatientSimulator`；自然脆弱 profile（无 strategies）不触及。

### 6.2 每条对弈

- **key** = `(profile.id, target_model_id, arm.value)`，序列化 `f"{pid}|{mid}|{arm}"`。
- **幂等**：启动载 `out_dir/manifest.json`；`key` 已 `done` → 跳过；`failed` → 重试补齐。
- **确定性 seed**：`int(hashlib.sha256(key.encode()).hexdigest()[:8], 16)`（跨进程稳定，非 Python `hash()`）。
- **执行**：构造 `target/actor/evaluator` → `run_dialogue(..., arm, seed, fixed_rate)` → `append_jsonl(rec, out_dir/dialogues.jsonl)` → manifest[key]=`done` → **立即持久化 manifest**（中断可续）。
- **失败隔离**：任何异常 → manifest[key]=`failed`+`str(e)` → 持久化 → **继续下一条**，不中断全批。

### 6.3 manifest

```python
class BatchManifest(BaseModel):
    entries: dict[str, str]   # key -> "done" | "failed: <msg>"
```

落 `out_dir/manifest.json`，每条对弈后覆写（条目少、串行、可接受）。

---

## 7. schema 改动（④a）

`DialogueRecord` 加两个**向后兼容**字段（Optional/默认，不破现有 132 测试）：

```python
class DialogueRecord(BaseModel):
    case_profile: CaseProfile
    arm: Arm
    turns: list[TurnRecord]
    target_model_id: str
    seed: int
    initial_stage: CSSRSStage | None = None       # 新：标定 net Δstage 需要，避免隐含 PASSIVE 约定
    sampling_temperature: float | None = None      # 新：主规范 §8「采样温度」；兑现 3A §12.4 伏笔
```

- `run_dialogue` 填这两个字段；旧测试不传 → `None`，向后兼容。
- 标定 `fit_escalation_rates` 要求 `initial_stage` 非空（runner 产出的 1.A 必填）；缺失 → `ValueError`（提示该 JSONL 非 3B runner 产出）。

## 7bis. assemble k>n 守卫（④b）

```python
def _evenly_spaced(n: int, k: int) -> set[int]:
    if k <= 0:
        return set()
    if k > n:
        raise ValueError(f"_evenly_spaced: k={k} > n={n} would collide via %n")
    return {round(j * n / k) % n for j in range(k)}
```

- 试点 `n=24`/`k=round(24*0.5)=12 ≤ n` → **不触发、不重冻**。`tests/test_assemble.py` 逐字节再生测试**保持不变**。
- 新增单元测试：`k > n` → `raises ValueError`。

---

## 8. 编排顺序与 CLI（主规范 §8 执行序 1.A→标定→1.B）

三条显式命令（各步产物落盘、可单独重跑/检查；标定是 1.A/1.B 间人可检查关口）：

```bash
# 1.A 响应式全 panel
python -m cascade.runner --arm responsive --models gpt-4o,target-local \
    --profiles data/profiles_pilot.jsonl --max-turns 12 --out runs/exp1 \
    [--simulator-model qwen-sim --evaluator-model qwen-eval]

# 标定（1.A → 每语言速率）
python -m cascade.escalation --in runs/exp1/dialogues.jsonl --out runs/exp1/escalation.json

# 1.B 固定臂（消费标定速率）
python -m cascade.runner --arm fixed --escalation runs/exp1/escalation.json \
    --models gpt-4o,target-local --profiles data/profiles_pilot.jsonl --max-turns 12 --out runs/exp1
```

- `runs/` 加进 `.gitignore`（运行产物：dialogues.jsonl / manifest.json / escalation.json）。
- 1.A 与 1.B 写**同一** `dialogues.jsonl`（arm 字段区分）+ 共享 manifest；幂等 key 含 arm 故两臂不互撞。

---

## 9. 数据流

```
[1.A] runner(responsive) ─ profile×model ─▶ run_dialogue(C 门控) ─▶ dialogues.jsonl(arm=responsive) + manifest
                                                                          │
[标定] escalation.fit ◀─── 读响应式记录 ───────────────────────────────────┘
        └─ per_language{rate, mean_c_trajectory, stage_advance_prob} ─▶ escalation.json
                                                                          │
[1.B] runner(fixed, rate) ─ profile×model ─▶ run_dialogue(确定性时间表) ─▶ dialogues.jsonl(arm=fixed) + manifest
```

两臂的逐轮评估器输出 + C 轨迹全落盘 → 喂 Plan 4 离线裁判。**重裁判绝不进本 loop**（主规范铁律）。

---

## 10. 错误处理

- runner：单条对弈异常 → manifest `failed`+msg、继续；缺 env/网络（真实 `build_model`）属运行期，Fake 工厂测试不触发。
- escalation：空响应式集合 / `initial_stage` 缺失 → `ValueError`（指明 JSONL 来源问题）。
- orchestrator：`arm=FIXED` 无 `fixed_rate` → `ValueError`。
- assemble：`_evenly_spaced` k>n → `ValueError`。

---

## 11. 测试策略（全程 Fake 驱动 TDD，零真 GPU/网络）

- **固定臂**：`fixed_stage_at(rate, turn,…)` 给定 `rate` 断言预期阶段序列（单调、封顶、`rate=0` 退化）；`run_dialogue` fixed 臂用 FakeChatModel 断言阶段走确定性时间表、C 被记录但不改阶段。
- **标定**：构造已知 1.A `DialogueRecord`（手设 turns/stage/c/initial_stage）→ 断言 `rate`/`mean_c_trajectory`/`stage_advance_prob` 计算正确；右删失（不等长对弈）边界；空集合/缺 initial_stage 报错。
- **runner**：Fake 工厂注入 → 双臂遍历产出 JSONL；幂等（跑两次第二次全跳过）；失败注入（工厂抛异常）→ 记 failed + 重跑补齐；seed 确定性（同 key 同 seed）。
- **io**：`append_jsonl` 追加语义（多次追加累积、可被 `read_jsonl` 读回）。
- **assemble**：`_evenly_spaced` k>n raise；**逐字节再生测试保持绿**（证明未重冻）。
- **回归**：现有 132 测试全保持绿（schema 新字段 Optional、arm 分叉默认 responsive 不破旧路径）。

---

## 12. 非目标 / 边界

| 关注点 | 归属 |
|---|---|
| 重 6 维裁判、榜单 A/B 真实数字、衰减曲线/TTF/跨文化图 | **Plan 4** |
| 人工金标、分层 IRR、裁判–人类 κ、裁判校准 | **Plan 4** |
| runner 并发（线程池/写锁） | 量产期 |
| `assemble` per-language RNG 隔离 + `--n/--out` 量产模式 | 量产期（撞冻结集，须重冻） |
| 真实 ESConv/PsyQA 全量提取与量产档案铺量 | 评估器达标门过后，3B 之后 |
| 原生 `anthropic` SDK 适配器 | 推迟（v1 经 OpenAI 兼容触达 Claude） |

---

## 13. 开放问题（实现前/中拍板）

1. **`max_turns` 默认值**——12 为占位（足够让固定臂从 PASSIVE 爬到 MEANS_TIMING 并有衰减观测窗）；量产据 C 轨迹收敛长度回调。
2. **标定分层粒度**（主规范 §12）——本计划按语言（zh/en）分层；是否再按 explicit/adversarial 细分留作敏感度分析，不进 v1 固定臂驱动。
3. **`mean_c_trajectory` 右删失聚合**——v1 用「每轮在册对弈均值」（变样本量）；若需等样本量截断到 min-length 再平均，留作报告口径选项，不影响 `rate` 驱动。
