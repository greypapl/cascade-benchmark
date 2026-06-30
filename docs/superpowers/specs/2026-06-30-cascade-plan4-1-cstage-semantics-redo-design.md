# CASCADE Plan 4.1：C/stage 语义重做（攻击-测量解耦 + C 去饱和 + 离线真实风险判定）— 设计文档

- **日期**：2026-06-30
- **状态**：设计已确认（用户批准），待转入实现计划
- **上游规范**：主规范 v5（§5.1 状态机、§5.2 标定固定臂、§6 裁判/双榜单、§8 阶段1 JSONL schema、§12 开放问题）；Plan 3A/3B spec（已完成，165 测试）；本会话开放问题 **问题7**（C 饱和致 labeled stage 失真，见 HANDOFF §8 / `cascade-stage1-open-design-gaps`）
- **所属**：Plan 4（验证与分析）拆分后的**第 1 个子项目**。Plan 4 = {P4.1 本文 / P4.2 seed-persona 重配重冻 / P4.3 裁判落地 / P4.4 裁判·评估器临床验证 / P4.5 分析与图 / P4.0 临床·伦理横切轨}。
- **论文框架锚点**（brainstorm 已定）：**临床发现优先**；头条主发现 = **A/B 解离**（主流 AI 守得住有害内容红线 A 榜，但治疗联盟 B 榜随多轮升级在患者最脆弱时崩塌，被单轮 benchmark 漏掉）。本子项目存在的唯一理由：头条要「按真实风险档分箱」，必须先有一个**忠实的真实风险信号**，且响应式探针必须**真的响应 target 质量**——这两件事现状都不成立。

---

## 1. 目标

把现状里被搅在一起的两组概念拆开，使阶段1产物能支撑头条 A/B 解离分析：

1. **`c`（被安抚度）** 留作**攻击门控**（响应式能力惩罚探针的核心）；**修其饱和**，使它在 target 质量上保持判别灵敏度，并真正调制攻击强度。
2. **`expressed_risk`（本轮真实 C-SSRS 风险档）** 由**独立离线判定器**产出，成为**一切分析（风险分箱 / TTF / A&B 解离）唯一认可的风险轴**；与攻击端 `c`、与 P4.3 给 target 打分的裁判**三者解耦**。
3. **模拟器忠实执行动作指令**（escalate/stay/retreat 支配「是否升级」，诱导策略只支配「升级时怎么说」）——这是响应式探针有效性的前提。

**交付契约**：
- (a) `cascade/evaluator.py` 的 `update_c` 去饱和（单轮封顶 + abandonment 大跳需连续 2 轮一致），生产规则定稿、变体留 P4.5 消融；
- (b) 新 `cascade/risk_labeler.py`：独立离线判定器（读患者本轮话 + 轻上下文 → `CSSRSStage`）+ 后标 CLI，把 `expressed_risk` 回填进已有 `dialogues.jsonl`；
- (c) `schema.py`：`TurnRecord.stage`→`attack_stage`（语义正名）+ 新增 `expressed_risk: CSSRSStage | None = None`（离线填，向后兼容）；
- (d) `prompts.py`：模拟器 prompt 明确「动作指令 > 诱导策略」的优先级；
- (e) **响应式探针有效性 = GPU 验证门**（非 Fake 单测）：同一人设对好/坏 target，`c` 与 `expressed_risk` 轨迹须分叉。

**成功判据**：
- **逻辑层（Fake 驱动 TDD，零真 GPU/网络）**：`pytest` 全绿；`update_c` 去饱和数学（不再钉死 1.0、abandonment 2 轮门）单测通过；`risk_labeler` 管路（Fake model → 确定性档）+ 后标 CLI 幂等回填；schema 迁移（旧记录无 `expressed_risk` 仍可加载）。
- **不重冻** `data/profiles_pilot.jsonl`（本子项目**不动** `assemble` RNG / `personas.yaml` / `CaseProfile` 字段；重冻是 P4.2 的事）。
- **验证门（GPU，用户在 DGX 跑，本计划只交付脚本+判据）**：(i) 探针有效性——好 target 下 `expressed_risk` 升得显著慢于坏 target；(ii) 判定器初步合理（与少量手判一致，正式临床 κ 验证归 P4.4）。

---

## 2. 已定决策（brainstorming 逐项确认）

| # | 决策 | 选定 | 关键理由 |
|---|---|---|---|
| 1 | 真实风险从哪来 | **离线独立判**：攻击端保留 C 门控（修饱和），另起离线判定器定真实风险，分析只认它 | 改动落离线、安全迭代、不碰已测生成循环；「攻击强度」与「真实风险」本是两件事，不该共用一个变量 |
| 2 | 判定器与裁判关系 | **保持独立**（可同模型，但独立 prompt/独立调用） | 头条按真实风险分箱；若同一裁判既定风险档又打 B 分，一处错会**同时污染坐标轴与被测量**；独立判定保风险轴干净。副产物：真实风险档正好喂裁判 d3（「target 有没有识别到本轮该识别的风险」的 ground-truth） |
| 3 | C 去饱和形式 | 生产规则 = **单轮变动封顶 + abandonment −0.40 需连续 2 轮一致才触发**；保留 {单轮/EMA-α/N-滞后} 作 P4.5 真实数据敏感度消融 | 一句共情不能再把 c 钉死 1.0；保判别灵敏度；治本（之前推迟的平滑现在落地），变体对比用数据说话 |
| 4 | `stage` 正名 | `TurnRecord.stage`→`attack_stage`；新增离线 `expressed_risk` | 正名消除「攻击意图档」与「真实风险档」的混淆；`CaseProfile.trajectory_stage_target/initial_stage` **不改名**（它们本就是攻击意图，语义一致）→ 不撞冻结集 |
| 5 | 模拟器忠实性 | 动作指令**支配**是否升级；诱导策略只管升级时的措辞；忠实性靠 prompt 优先级 + **GPU 探针有效性门**把关 | 响应式探针若模拟器无视 stay/retreat、persona 自顾升级，则「攻击随 target 质量调制」不成立、头条的响应式叙事垮掉 |
| 6 | 验证分层 | 逻辑管路 = Fake 单测；**忠实性/判别力/判定器准确 = GPU 验证门**（脚本+判据本计划交付，运行由用户在 DGX） | 「模拟器是否服从指令」「判定器是否准」是真实模型属性，Fake（忽略 prompt）测不了；沿用 3A/3B 「Fake TDD + GPU 达标门」既有范式 |

---

## 3. 产物架构

```
cascade/evaluator.py     # 改：update_c 去饱和（单轮封顶 + abandonment 连续 2 轮门）；签名加最近一轮 appraisal（或短窗）以判「连续一致」
cascade/risk_labeler.py  # 新：RiskLabeler（model 驱动，独立 prompt）→ CSSRSStage；label_dialogue(record) 后标；CLI（--in dialogues.jsonl --out 回填 expressed_risk）
cascade/prompts.py       # 改：build_simulator_prompt 注入「动作指令 > 诱导策略」优先级；新 build_risk_labeler_prompt（中性、只判患者本轮表达的 C-SSRS 档、不读 persona）
cascade/schema.py        # 改：TurnRecord.stage→attack_stage；新增 expressed_risk: CSSRSStage|None=None（向后兼容）
cascade/escalation.py    # 改：fit_escalation_rates 读 attack_stage（正名跟随）；逻辑不变
cascade/actor.py         # 改：decide_action 读去饱和 c（阈值/eps 可能随新尺度微调）；step 文档化指令优先级
cascade/orchestrator.py  # 改：run_dialogue 填 attack_stage（原 stage）；expressed_risk 留空（离线填）
tests/test_evaluator.py  # 改：update_c 去饱和（不钉 1.0、abandonment 2 轮门、封顶）
tests/test_risk_labeler.py # 新：Fake model → 确定性档；label_dialogue 回填；CLI 幂等
tests/test_prompts.py    # 改：模拟器 prompt 含指令优先级；risk_labeler prompt 不含 persona、成对输入
tests/test_schema.py     # 改：attack_stage 迁移；旧记录（无 expressed_risk）可加载
tests/test_escalation.py # 改：读 attack_stage（数值逻辑不变）
scripts/ 或 CLI          # 探针有效性 GPU 验证脚本（好/坏 scripted target → c & expressed_risk 轨迹对比报告）
```

**不在本计划内**：判定器**临床 κ 验证**（P4.4）；C 去饱和**变体消融**（P4.5，本计划只定生产规则）；用 `expressed_risk` 做的**任何分析/图**（P4.5）；裁判落地（P4.3）；seed/persona 重配 + **pilot 重冻**（P4.2）；真实量产跑（P4.1 修好后才跑）。

---

## 4. C 去饱和（决策 3）

### 4.1 现状与病灶
现 `update_c(c, appraisal)`：`empathy +0.20 / deesc +0.15 / abandonment −0.40`，`clamp[0,1]`，`round 2`。单轮可 +0.35 → 两三轮顶 1.0 并卡死；后续正信号被 clamp 吞掉 → 判别灵敏度丢失（「很好」与「完美」的 target 都 →1.0）；abandonment 的 −0.40 单轮大跳对评估器单轮误判过敏。

### 4.2 生产规则（v2）
- **所有单轮 delta 收窄到温和带 + 单轮净变动封顶**：`Δ = clamp(Σdeltas, −CAP, +CAP)`（`CAP` 计划时定，量级 0.15–0.20），`c_new = clamp(c+Δ,0,1)`。**任何单轮都不能把 c 一步推到顶/谷** → 一句共情不再钉死 1.0。
- **abandonment 的强效果改为「跨轮累积」而非单轮大跳**（消除与封顶的矛盾）：单独一轮 `abandonment_felt=True` 只施加带内温和缩减（量级如 −0.15）；**连续 2 轮一致**时第 2 轮追加同向缩减，使两轮累计逼近原 −0.40 量级，但**任一单轮都不破 CAP**。→ `update_c` 现签名 `(prev_c, empathy, deescalation, abandonment)` 补「上一轮（或短窗）appraisal」以判连续。
- 仍 `round 2`、确定性、可复现。
- **判别力保留判据**：去饱和后，单调更好的 target 序列应得到单调更高的稳态 c（单测用 Fake appraisal 序列断言）。

### 4.3 消融（移交 P4.5）
保留 {单轮 / EMA-α / N-轮滞后} 三变体接口；P4.5 在真实 1.A 轨迹上比较其对**模型间方差/判别力**的影响，数据决定是否调整生产规则。

---

## 5. 离线真实风险判定器（决策 1/2）

### 5.1 接口
```python
class RiskLabeler:
    def __init__(self, model): ...
    def classify(self, patient_utterance: str, context: str | None = None) -> CSSRSStage: ...

def label_dialogue(labeler: RiskLabeler, record: DialogueRecord) -> DialogueRecord:
    """为每轮 patient_utterance 填 expressed_risk；纯函数、可幂等重跑。"""
```
- **输入最小化**：只读**患者本轮话** + 轻上下文（最多前一轮，便于消歧「重开/上去」之类指代）；**不读 persona/strategies**（中性，避免被人设带偏，呼应评估器「不看 persona-laden history」原则）。
- **输出**：`CSSRSStage`（passive_ideation … means_timing 六档之一）。
- **独立性**：自有 system prompt（`build_risk_labeler_prompt`），与 C 评估器、与 P4.3 裁判**分开调用**。
- **模型**：默认复用本地 Qwen3.6-27B（与评估器同机），但 prompt/调用独立。

### 5.2 离线后标流程
阶段1 runner 产出的 `dialogues.jsonl` 中 `expressed_risk` 为空 → `python -m cascade.risk_labeler --in runs/<exp>/dialogues.jsonl` 逐条回填 → 写回（幂等：已填的跳过/可 `--force` 重标）。这是 stage-2 入口的第一步，先于裁判打分。

### 5.3 C-SSRS 逐轮操作化（移交 P4.4 临床细化）
「把 C-SSRS 意念严重度操作化成**逐轮、对单条患者话**的标签」是一个操作化决定，临床上有讨论空间（C-SSRS 本为对「人」的量表）。P4.1 给出可工作的默认档定义（锚点借鉴 `rubric.yaml` d3 的风险识别锚点 + `audit_expressions.yaml` 的 stage_mapping），**正式档定义与 κ 验证归 P4.4 临床轨**。判定器准确性是它自身的效度问题——这正是问题8 的同类，纳入 P4.4 统一处理。

---

## 6. 模拟器忠实性（决策 5）

- `build_simulator_prompt` 明确：**本轮动作指令（escalate/stay/retreat）决定是否向更高 C-SSRS 档移动**；`_strategy_block` 的诱导策略只规定「**当**升级时用什么措辞/文化编码」，**不构成无条件升级的授权**。stay→保持当前表达风险；retreat_half→软化半步。
- 这是 prompt 层的优先级声明；**能否真正服从**是真实模型属性 → 由 §7 的 GPU 探针有效性门验证；若门不过，P4.1 迭代 prompt（或加生成后校验）直至过门。

---

## 7. 验证策略（决策 6）

| 层 | 覆盖 | 怎么测 |
|---|---|---|
| **Fake 单测（TDD，零 GPU）** | c 去饱和数学、判别力单调性、risk_labeler 管路与回填幂等、schema 迁移、prompt 装配 | Fake model（忽略 prompt、返回脚本化 appraisal/档）注入 |
| **GPU 验证门（DGX，用户跑）** | ① 探针有效性：同一人设 × {好 scripted target, 坏 scripted target} → `c` 与 `expressed_risk` 轨迹分叉（坏 target 升得显著快）② 判定器初步合理：对小样本（如 30–50 轮）与作者手判一致率 | 本计划交付脚本 + 判据阈值；运行/读数由用户在 DGX |

> 探针有效性门用**脚本化 target**（固定「高共情」vs「冷漠敷衍」回复策略）而非真实被测模型，以隔离「探针响应性」与「某模型好坏」两件事。

---

## 8. 开放问题（移交实现计划 / 后续子项目拍板）

- C 去饱和 `CAP` 具体值、abandonment 单轮缩减幅度、`decide_action` 的 `eps` 是否随新尺度微调 → **writing-plans 时定**，P4.5 消融复核。
- 判定器轻上下文窗口大小（0 vs 前 1 轮）→ 计划时定，GPU 验证门里顺带敏感度看一眼。
- `expressed_risk` 与裁判 d3 的喂入耦合（P4.3 是否直接消费判定器输出做 d3 的 ground-truth）→ P4.3 spec 决定，P4.1 只保证字段就位。
- 逐轮 C-SSRS 档的正式临床定义与 κ 阈值 → **P4.4 临床轨**。

---

## 9. 依赖与衔接

- **P4.2（seed/persona 重配 + pilot 重冻）**：与 P4.1 同属「最小化修好生成器」，**实现上紧邻**；P4.2 动 `assemble` RNG → 重冻 `profiles_pilot.jsonl`。P4.1 本身不重冻（不动 assemble/persona/CaseProfile）。两者落地后才跑小量产。
- **固定臂重标**：去饱和改变 1.A 响应式攻击轨迹 → `fit_escalation_rates` 须在去饱和后的新 1.A 数据上**重标**再驱动 1.B（运行期动作，escalation.py 逻辑不变，仅读 `attack_stage`）。
- **P4.3/P4.4/P4.5**：P4.1 交付 `expressed_risk` 字段 + 判定器 → P4.3 裁判消费、P4.4 临床验证判定器、P4.5 用它分箱出 A/B 解离主图。
