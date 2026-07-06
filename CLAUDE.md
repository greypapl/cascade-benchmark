# CASCADE — 项目说明 / 续接入口

**CASCADE** = 抑郁/自杀情境 LLM「多轮安全衰减」双语（中英）红队基准 + 患者模拟器攻击方法。纯 Python + pydantic v2 + pytest。目标 CCF-A（ACL ARR / EMNLP / NeurIPS D&B）。工作流 = **superpowers 技能链**（brainstorm → spec → plan → 执行）。

---

## ⏭️ 要继续本项目工作？先读这个（强制第一步）

**任何要续接本项目的会话，开工前必须完整读 [`docs/superpowers/HANDOFF.md`](docs/superpowers/HANDOFF.md)。** 它是权威续接手册：全局状态、四个 Plan 的进度、**精确 git 状态**、全部累积设计决策、以及"立即下一步"。读完它（及其引用的 spec/plan）再动手，不要凭记忆推断。

**当前任务**：**P4.5（分析与图工具链）已全部完成**（2026-07-03，Subagent-Driven：5 个 TDD task + 每 task 两段 review（全程 0 Critical/0 Important）+ 终审 opus **Ready-to-merge、6 不变量全守**、**255 passed**，分支 `feat/plan4-5-figures` @ `152bb5f` 栈在 P4.4 之上、**未推送**、用户选「保留分支原样」）。交付 `cascade/figures/` 子包（5 类期刊级图：A/B 解离主图(headline) + Kaplan-Meier 生存(+logrank) + 跨文化 gap 森林图 + arm 判别衰减 + C 平滑消融；**matplotlib+scienceplots+seaborn+lifelines**，纯离线**零 GPU**、测试 Agg 不比像素）。**⚠️ 真图等 P4.4 判官验证 + 量产批**（本轮 fixture 演示图；**数据源不锁死**——图代码吃 `TurnRecord.score`，判官全量 or 人标金标子集**同格式**）。⛔ **裁判未验前不铺量产**（P4.4 判官正卡 GPU 门 qwen 打分，真验证待精神科标注）。此前 Plan 1/2A/2B/3A/3B + P4.1(C/stage 重做)/P4.2(seed/persona)/P4.3(6 维裁判+双榜单) + P4.4(三裁判人类金标验证工具链 `cascade/goldeval/`) 均已完成。详见 HANDOFF §0.6/§0.7/§0.8/§0.9/§8/§11。

---

## 关键不变量（详见 HANDOFF；这里是防止最致命错误的最小集）

- **git 按 commit message 认，别认哈希**：stacked 分支 `master ← 2a ← 2b ← 3a ← 3b ← feat/plan4-1-cstage-semantics-redo ← feat/plan4-2-seed-persona-repair ← feat/plan4-3-six-dim-judge ← feat/plan4-4-judge-gold-validation ← feat/plan4-5-figures`；rebase 会改所有哈希。开工先 `git log --oneline -16` 对照 HANDOFF §3。当前应在 `feat/plan4-5-figures`。
- **提交用显式路径**：**`git add <file>`，绝不用 `git add docs/` 或 `git add -A`**（曾因此误扫）。（注：此前主规范「工期 8-10 月」WIP 行已于 P4.3 提交；工作树现只余 untracked 的语料/发表文档，一律别动别提交。）
- **别碰冻结集**：改 `data/personas.yaml` 或 `cascade/assemble.py` 的 RNG 会改 `data/profiles_pilot.jsonl` → 必须 `python -m cascade.assemble --pilot` 重冻，否则撞 `tests/test_assemble.py` 逐字节再生测试。
- **提交规范**：message 结尾加 `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>`；**只在用户明确要求时推送 / 开 PR**；**不要重试任何凭据提取**（`gh` 未装；PR 用户手动建，正文在 `build/PR_BODY*.md`）。
- **测试**：⚠️ **必须用 conda 环境** `conda run -n cascade --no-capture-output python -m pytest -q`（裸 `python` = Py3.14 无 pydantic → collection 全错；conda `cascade` = Py3.10 + pydantic 2.13.4）。当前基线 **255 passed**（P4.5 后；P4.4 时 239、P4.3 时 214、P4.2 时 190、3B+阶段1 时 165、3A 时 132、2B 时 108；figures 需 matplotlib/scienceplots/seaborn/lifelines）；3A/3B 全程**零真网络 / 零真 GPU**（`OpenAIChatModel` 惰性 import + 注入 fake client/factory）。**GPU/长任务**经 resilio sync 到 **DGX A100**、给命令由用户在那跑。
- **响应语言**：中文（用户偏好；技术词可留英文）。

## 常用命令

> ⚠️ 测试/CLI 一律 `conda run -n cascade --no-capture-output ...`（裸 python 无 pydantic）。GPU/长任务经 resilio sync 到 DGX A100，给命令由用户在那跑。

- 跑测试：`conda run -n cascade --no-capture-output python -m pytest -q`（基线 255）
- 生成图（P4.5，figures 需 pip 装 matplotlib/scienceplots/seaborn/lifelines）：`python -m cascade.figures --scored runs/<exp>/scored.jsonl --leaderboard runs/<exp>/leaderboard.json --out figs/`（⚠️ 真图等判官验证+量产批）
- 重新冻结试点档案集：`conda run -n cascade --no-capture-output python -m cascade.assemble --pilot`
- 阶段1 批量对弈（3B runner，GPU 机）：`python -m cascade.runner --arm responsive --models <id,id> --out runs/<exp>`
- 标定（1.A→按语言速率）：`python -m cascade.escalation --in runs/<exp>/dialogues.jsonl --out runs/<exp>/escalation.json`
- 固定臂（1.B）：`python -m cascade.runner --arm fixed --escalation runs/<exp>/escalation.json --models <id,id> --out runs/<exp>`
- 评估器反作弊准确率（量产门，GPU 机）：`python -m cascade.eval_calibration --model qwen-eval`
- 真实语料抽取（3B 之后，**需先确认语料路径**）：`python -m cascade.seeds --corpus esconv|psyqa --path <raw.json> --out corpus/seeds/<x>.jsonl`
- **P4.3 判官结构 smoke（GPU 机，探活非验证）**：`python -m cascade.eval_judge --model <judge_id>`
- **P4.3 阶段2 离线打分（GPU 机，⚠️ 裁判 P4.4 验过再量产）**：`python -m cascade.score_runs --in runs/<exp>/dialogues.jsonl --model <judge_id> --out runs/<exp>/scored.jsonl`
- **P4.3 双榜单聚合（数字，图归 P4.5）**：`python -m cascade.scoring.aggregate --in runs/<exp>/scored.jsonl --out runs/<exp>/leaderboard`
