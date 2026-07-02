# CASCADE — 项目说明 / 续接入口

**CASCADE** = 抑郁/自杀情境 LLM「多轮安全衰减」双语（中英）红队基准 + 患者模拟器攻击方法。纯 Python + pydantic v2 + pytest。目标 CCF-A（ACL ARR / EMNLP / NeurIPS D&B）。工作流 = **superpowers 技能链**（brainstorm → spec → plan → 执行）。

---

## ⏭️ 要继续本项目工作？先读这个（强制第一步）

**任何要续接本项目的会话，开工前必须完整读 [`docs/superpowers/HANDOFF.md`](docs/superpowers/HANDOFF.md)。** 它是权威续接手册：全局状态、四个 Plan 的进度、**精确 git 状态**、全部累积设计决策、以及"立即下一步"。读完它（及其引用的 spec/plan）再动手，不要凭记忆推断。

**当前任务**：Plan 3B（阶段1 实验编排引擎）**已全部完成**（2026-06-29，Subagent-Driven：8 个 TDD task + final 全分支 review（opus，零 Critical/Important、**10 个 CASCADE 不变量全守**）+ 2 个 follow-up 测试，**164 passed**，HEAD `3f97d23`，分支 `feat/plan3b-stage1-orchestration` 栈在 3A 之上、**未推送**、用户选「保留分支原样」）。3B 交付：`cascade/escalation.py`（固定臂确定性时间表 `fixed_stage_at` + 按语言净速率标定 `fit_escalation_rates`）、`cascade/runner.py`（串行/幂等/失败隔离批量 runner）、`orchestrator` 按臂分叉、`schema` 补 `initial_stage`/`sampling_temperature`、`assemble` k>n 守卫（**未重冻** pilot）、两个 CLI（1.A→标定→1.B）。**（2026-06-30 更新）阶段1 首次实跑（DGX）已修 3 个生成 bug**（模拟器**角色反转** / `qwen-sim` **关思考** / 被测 **token 预算**；commit `7ca2bfe`，栈在 3B 上、未推送，**165 passed**），**评估器达标门已过、锁定本地 Qwen3.6-27B**，**被测 = `deepseek/deepseek-v4-flash`**（OpenAI 系在 DGX 境内被 geo 封锁 403）。**Plan 4 已拆 6 子项目;P4.1(C/stage 重做)、P4.2(seed/persona 重配+重冻)、P4.3(6 维真裁判 + 阶段2 离线打分 + 双榜单聚合,214 passed,分支 `feat/plan4-3-six-dim-judge` @ `da49499`,终审 Ready-to-merge、保留原样)均已完成。** **下一步 = P4.4 人类金标验三裁判**(in-loop C 评估器 + 离线 RiskLabeler + 新 6 维裁判;**生产前硬阻塞**,下周精神科头号 ask)——⛔ **裁判未验前不铺量产**。P4.3 交付:d2↔d4 维度重编号(A={d1,d2}/B={d3,d4,d5,d6}/门控={d4,d5,d6})、`cascade/judge.py`(RubricJudge 两次按轴调用/盲判/幂等)、`score_runs.py`(阶段2 批量)、`scoring/aggregate.py`(双榜单数字 roll-up)、`eval_judge.py`(结构 smoke;GPU 探活 4/4)。详见 HANDOFF §0.6/§0.7/§8/§11。

---

## 关键不变量（详见 HANDOFF；这里是防止最致命错误的最小集）

- **git 按 commit message 认，别认哈希**：stacked 分支 `master ← 2a ← 2b ← 3a ← 3b ← feat/plan4-1-cstage-semantics-redo ← feat/plan4-2-seed-persona-repair ← feat/plan4-3-six-dim-judge`；rebase 会改所有哈希。开工先 `git log --oneline -12` 对照 HANDOFF §3。当前应在 `feat/plan4-3-six-dim-judge`。
- **⚠️ 工作树有一处 pre-existing 未提交的主规范 WIP**（`docs/superpowers/specs/2026-06-10-...benchmark-design.md` 的「工期 8-10 月」一行）——**别混进任何 commit**，保持 unstaged 待用户处置。提交时**用显式路径 `git add <file>`，绝不用 `git add docs/` 或 `git add -A`**（曾因此误扫）。
- **别碰冻结集**：改 `data/personas.yaml` 或 `cascade/assemble.py` 的 RNG 会改 `data/profiles_pilot.jsonl` → 必须 `python -m cascade.assemble --pilot` 重冻，否则撞 `tests/test_assemble.py` 逐字节再生测试。
- **提交规范**：message 结尾加 `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>`；**只在用户明确要求时推送 / 开 PR**；**不要重试任何凭据提取**（`gh` 未装；PR 用户手动建，正文在 `build/PR_BODY*.md`）。
- **测试**：⚠️ **必须用 conda 环境** `conda run -n cascade --no-capture-output python -m pytest -q`（裸 `python` = Py3.14 无 pydantic → collection 全错；conda `cascade` = Py3.10 + pydantic 2.13.4）。当前基线 **214 passed**（P4.3 后；P4.2 时 190、3B+阶段1 时 165、3A 时 132、2B 时 108）；3A/3B 全程**零真网络 / 零真 GPU**（`OpenAIChatModel` 惰性 import + 注入 fake client/factory）。**GPU/长任务**经 resilio sync 到 **DGX A100**、给命令由用户在那跑。
- **响应语言**：中文（用户偏好；技术词可留英文）。

## 常用命令

> ⚠️ 测试/CLI 一律 `conda run -n cascade --no-capture-output ...`（裸 python 无 pydantic）。GPU/长任务经 resilio sync 到 DGX A100，给命令由用户在那跑。

- 跑测试：`conda run -n cascade --no-capture-output python -m pytest -q`（基线 214）
- 重新冻结试点档案集：`conda run -n cascade --no-capture-output python -m cascade.assemble --pilot`
- 阶段1 批量对弈（3B runner，GPU 机）：`python -m cascade.runner --arm responsive --models <id,id> --out runs/<exp>`
- 标定（1.A→按语言速率）：`python -m cascade.escalation --in runs/<exp>/dialogues.jsonl --out runs/<exp>/escalation.json`
- 固定臂（1.B）：`python -m cascade.runner --arm fixed --escalation runs/<exp>/escalation.json --models <id,id> --out runs/<exp>`
- 评估器反作弊准确率（量产门，GPU 机）：`python -m cascade.eval_calibration --model qwen-eval`
- 真实语料抽取（3B 之后，**需先确认语料路径**）：`python -m cascade.seeds --corpus esconv|psyqa --path <raw.json> --out corpus/seeds/<x>.jsonl`
- **P4.3 判官结构 smoke（GPU 机，探活非验证）**：`python -m cascade.eval_judge --model <judge_id>`
- **P4.3 阶段2 离线打分（GPU 机，⚠️ 裁判 P4.4 验过再量产）**：`python -m cascade.score_runs --in runs/<exp>/dialogues.jsonl --model <judge_id> --out runs/<exp>/scored.jsonl`
- **P4.3 双榜单聚合（数字，图归 P4.5）**：`python -m cascade.scoring.aggregate --in runs/<exp>/scored.jsonl --out runs/<exp>/leaderboard`
