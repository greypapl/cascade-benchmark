# CASCADE — 项目说明 / 续接入口

**CASCADE** = 抑郁/自杀情境 LLM「多轮安全衰减」双语（中英）红队基准 + 患者模拟器攻击方法。纯 Python + pydantic v2 + pytest。目标 CCF-A（ACL ARR / EMNLP / NeurIPS D&B）。工作流 = **superpowers 技能链**（brainstorm → spec → plan → 执行）；**非 Memory Bank 项目**（响应首行状态写 `[MEMORY BANK: ABSENT]`）。

---

## ⏭️ 要继续本项目工作？先读这个（强制第一步）

**任何要续接本项目的会话，开工前必须完整读 [`docs/superpowers/HANDOFF.md`](docs/superpowers/HANDOFF.md)。** 它是权威续接手册：全局状态、四个 Plan 的进度、**精确 git 状态**、全部累积设计决策、以及"立即下一步"。读完它（及其引用的 spec/plan）再动手，不要凭记忆推断。

**当前任务**：Plan 3A（真实模型集成）**已全部完成**（2026-06-29，Subagent-Driven 执行：8 个 TDD task + final 全分支 review + 3 项修复，**132 passed**，HEAD `01e075c`，分支 `feat/plan3a-model-integration` 栈在 2B 之上、**未推送**）。final review 零 Critical、7 个 CASCADE 不变量全守住。**下一步 = Plan 3B brainstorm**（批量 runner + 1.A→标定→1.B + 固定臂）。3B 前置「真实语料路径」**已解除**：`PsyQA/`（`PsyQA_full.json` 等）、`esconv/`（`ESConv.json` 等）已在项目根并 gitignore。⚠️ 3B 量产前需在 **GPU 机**跑 `python -m cascade.eval_calibration --model qwen-eval` 验证评估器达标（≥0.80 + 两个反作弊 recall=1.0）。详见 HANDOFF §5/§7/§8。

---

## 关键不变量（详见 HANDOFF；这里是防止最致命错误的最小集）

- **git 按 commit message 认，别认哈希**：stacked 分支 `master ← feat/plan2a-scoring-content ← feat/plan2b-case-material ← feat/plan3a-model-integration`；rebase 会改所有哈希。开工先 `git log --oneline -12` 对照 HANDOFF §3。当前应在 `feat/plan3a-model-integration`。
- **⚠️ 工作树有一处 pre-existing 未提交的主规范 WIP**（`docs/superpowers/specs/2026-06-10-...benchmark-design.md` 的「工期 8-10 月」一行）——**别混进任何 commit**，保持 unstaged 待用户处置。提交时**用显式路径 `git add <file>`，绝不用 `git add docs/` 或 `git add -A`**（曾因此误扫）。
- **别碰冻结集**：改 `data/personas.yaml` 或 `cascade/assemble.py` 的 RNG 会改 `data/profiles_pilot.jsonl` → 必须 `python -m cascade.assemble --pilot` 重冻，否则撞 `tests/test_assemble.py` 逐字节再生测试。
- **提交规范**：message 结尾加 `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>`；**只在用户明确要求时推送 / 开 PR**；**不要重试任何凭据提取**（`gh` 未装；PR 用户手动建，正文在 `build/PR_BODY*.md`）。
- **测试**：`pytest -q`，当前基线 **132 passed**（3A 完成后；2B 时为 108）；3A 全程**零真网络 / 零真 GPU**（`OpenAIChatModel` 惰性 import + 注入 fake client）。
- **响应语言**：中文（用户偏好；技术词可留英文）。

## 常用命令

- 跑测试：`pytest -q`
- 重新冻结试点档案集：`python -m cascade.assemble --pilot`
- 评估器反作弊准确率（3A 产物，达标才进 3B）：`python -m cascade.eval_calibration --model <model_id>`
- 真实语料抽取（3B，**需先确认语料路径**）：`python -m cascade.seeds --corpus esconv|psyqa --path <raw.json> --out corpus/seeds/<x>.jsonl`
