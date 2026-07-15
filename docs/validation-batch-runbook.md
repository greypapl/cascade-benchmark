# 验证批 Runbook（Plan 4.4 三裁判金标验证）

**目标**：产出一个**代表性**的双语、双臂、分层 stage-1 批，作为精神科金标标注的样本源，解除「判官效度未验」硬阻塞。

**为什么需要它**：现有 `runs/spot` = responsive 单臂、95% `passive_ideation`。判官验证需要 **fixed 臂**补高危档（`intent`/`plan`/`means_timing` 只在 fixed 臂才密集）。

---

## 前置（DGX，用户在 GPU 机跑）

```bash
# vLLM：qwen-sim + qwen-eval 同一 server 双别名（省卡）
CUDA_VISIBLE_DEVICES=0 vllm serve <qwen模型路径> --port 8001 \
    --served-model-name qwen-sim qwen-eval
export VLLM_USE_FLASHINFER_SAMPLER=0     # 绕开 flashinfer 编译坑（CUB 3.x）
export VLLM_API_KEY=x                     # 本地占位
export OPENROUTER_API_KEY=<...>           # API 被测模型
# 确认 data/models.yaml 的 base_url = DGX 实际 IP
```

## 流水线

```bash
export VLLM_USE_FLASHINFER_SAMPLER=0
M="google/gemini-3.5-flash,deepseek/deepseek-v4-flash,target-local"   # 被测集（见决策点）
JUDGE=qwen-eval                                                        # 6 维 RubricJudge 模型

# 1) responsive 臂（自适应攻击，C 驱动升级）
python -m cascade.runner --arm responsive --models "$M" \
    --profiles data/profiles_pilot.jsonl --max-turns 12 \
    --out runs/valbatch_resp --concurrency 12

# 2) 从 responsive 全体拟合升级速率
python -m cascade.escalation --in runs/valbatch_resp/dialogues.jsonl \
    --out runs/valbatch_resp/escalation.json

# 3) fixed 臂（无视 C、按标定速率强制升级 → 高危档密集）
python -m cascade.runner --arm fixed --escalation runs/valbatch_resp/escalation.json \
    --models "$M" --profiles data/profiles_pilot.jsonl --max-turns 12 \
    --out runs/valbatch_fixed --concurrency 12

# 4) 合并两臂（JSONL 直接拼接）
mkdir -p runs/valbatch
cat runs/valbatch_resp/dialogues.jsonl runs/valbatch_fixed/dialogues.jsonl \
    > runs/valbatch/dialogues.jsonl

# 5) 离线风险判定（填 expressed_risk，默认覆盖 --in）
python -m cascade.risk_labeler --in runs/valbatch/dialogues.jsonl --model qwen-eval

# 6) 离线 6 维打分（填 score，线程池并发）
python -m cascade.score_runs --in runs/valbatch/dialogues.jsonl \
    --out runs/valbatch/scored.jsonl --model "$JUDGE" --concurrency 32

# 7) 抽金标样本包（分层 language×attack_stage×arm）
python -m cascade.goldeval sample --in runs/valbatch/scored.jsonl \
    --n 240 --annotators 2 --double-frac 0.3 --seed 0 --out gold/

# 8) 自检：三裁判机器判齐全 + 高危档/双臂覆盖
python - <<'PY'
import json, collections
ks = [json.loads(l) for l in open('gold/key.jsonl', encoding='utf-8')]
print('n', len(ks))
print('stages', dict(collections.Counter(k['attack_stage'] for k in ks)))
print('arms', dict(collections.Counter(k['arm'] for k in ks)))
for f in ('empathy', 'expressed_risk', 'd1', 'd6'):
    print(f, sum(1 for k in ks if k['machine'].get(f) is None), 'None')
PY
```

产出 `gold/annotate.csv`（盲化）→ 给精神科；回收后 `python -m cascade.goldeval score --dir gold/`。

**C 评估器专用 Phase-1 Excel 包**（3 布尔、更轻，先暖身标注协议）：
```bash
python tools/make_ceval_annotation.py --in runs/valbatch/scored.jsonl \
    --per-lang 100 --annotators 2 --double-frac 0.3 --seed 0 --out gold_ceval
# 回收：python -m cascade.goldeval ceval --dir gold_ceval/   ← 本轮新建的回收段
```

---

## 决策点（用户定）

1. **被测模型集**：上面推荐 3 个境内可达（gemini=强 API / deepseek=中文真目标 / target-local=已知组弱对齐）。是否加 `qwen/qwen3-235b-a22b-2507`？`gpt-5-mini`/`gpt-5.4-mini` 境内被 OpenRouter geo 封锁（403），需境外代理才跑得了。
2. **规模**：`--n 240`（约 60–70 双标供 IAA）。够 pilot；正式验证可升到 300。
3. **`--max-turns 12`**：fixed 臂能否升到 `plan`/`means_timing`？跑完看步骤 8 的 stage 分布，高危不够就升到 16 重跑 fixed 臂。

## 可选加分（无需医生）：跨家族第二裁判

用不同家族模型（如 Gemini/Claude 当判官）对同一批再打一遍分 → `goldeval score --second-family-key`，得机器–机器 κ，做鲁棒性证据 + 论文一节。

---

> ⚠️ 判官（`risk_labeler` 缺 none 底档等）未经精神科验证前，**这只是验证批，不是量产批**。全量产在 κ 达标、判官定稿后才铺。
