# exp006 · h009 训练探针：长度冒烟、有界 LoRA SFT 与三臂评测（#35）

> 2026-12-20。对应 issue #35（h009 训练探针）。假设与冻结判据：`research/h009-dimensioned-svg/prereg.md`
> （prereg commit `e962990`，Sato 签 receipt `87b41e0`，freeze manifest `a32dba3`）。
> 偏离登记：`research/h009-dimensioned-svg/implementation-notes.md`（#35 段 D34–D38）。
> 数据与产物：`data/draftforge-train*`、`data/draftforge-subset` 与 `_tmp/20261220-issue35/`（不入库）；
> 入库的是本文件、`docs/experiments/exp006-training-probe/` 下的下列 JSON 与本目录引用的报告。
> **冻结之后只许在「结果」「复跑记录」两节追加。**

## 冻结产物（`docs/experiments/exp006-training-probe/`）

| 文件 | 说明 |
|---|---|
| `config.json` | 训练冻结配置（max_seq_len 4096、125 步、LoRA r=16 α=32、lr 1e-4 cosine 5% warmup、batch 1×8、seed 42） |
| `length_smoke.json` | 长度冒烟读数（3072/4096 ok，8192 OOM） |
| `length-smoke-bundle.json` | 冒烟 bundle 收据（zip SHA、脚本 SHA、三档样本 id/tokens） |
| `train-subset.json` | 1,000 视图训练子集摘要（族分布、tokens、隔离扫描、文件 SHA） |
| `train-bundle.json` | 训练 bundle 收据（zip/内部 manifest/config/train.jsonl/脚本 SHA） |
| `probe-bundles.json` | 三个推理包（base_retest / lora / voron_base_retest / voron_lora）的收据汇总 |

## 数据：DraftForge train 分片

- `dattasid/draftforge-cad-engineering-drawings` v2.0（commit `c9bd71ea`，CC BY 4.0）的 20 族 train 分片
  （37 parquet、19,953 行、2.26 GB；`research/h009-dimensioned-svg/draftforge-train-manifest.json`，逐文件 SHA 对 git-lfs 指针）。
- 单视图定义、裁图框、准入规则与 #32 冻结子集同一套（只读复用 `scripts/h009_make_subset.py`）。
- 全量隔离：脚本读取全部 37 个 train 分片与 20 个 test 分片的 `part_id` 列 → train 16,625 / test 1,851，交集 0。
- 派生：候选阶段按 `sha256(seed|drawing|drawing_id)` 每族取约 125 张（2,500 图 → 5,505 视图，合格 4,489）；
  select 按 `sha256(seed|drawing_id|view)`、按族等额配额、budget = 4096−1−1057−2−1 = **3,035** 抽出 **1,000** 视图
  （20 族：17 族 53–54、locknut 48、pin 34、masterrod 13；tokens 中位 2,066 / 最大 3,035；标注 4,392 条）。
  pass-2 重派生对身份/统计/input+target SHA 逐字段比对一致；两次独立重派生逐字节一致。
  摘要：`train-subset.json`（items SHA `0722b672…`、train.jsonl SHA `6605ce53…`）。

## 长度冒烟（2026-12-20，魔搭免费 A10 24GB）

模型：base 本地快照 + LoRA（r=16/α=32，h005 targets 81 个，routed=0）、gradient checkpointing、bf16、AdamW fused、batch 1；
每档一条预算内最长真实 train 视图；warm-up 优化器步后 3 次计时；每档独立子进程。

| max_seq_len | 样本 target/预算 | 序列 | 状态 | peak_allocated | peak_reserved | 中位步秒（1 样本） |
|---|---|---|---|---|---|---|
| 3072 | 2,011 / 2,011 | 3,072 | ok | 12.682 GiB | 14.760 GiB | 2.093 s |
| **4096（选中）** | **3,035 / 3,035** | **4,096** | **ok** | **14.476 GiB** | **17.234 GiB** | **2.557 s** |
| 8192 | 7,108 / 7,131 | 8,169 | OOM（要 3.94 GiB；总 22.30 GiB） | — | — | — |

选型规则（跑前写死）：从 8192 往下，选第一个不 OOM、peak_reserved ≤22.5 GiB 且 1,000 样本折算 ≤4 h 的档 → 4096
（折算 1,000 × 2.557 s = 0.71 h）。

## 训练

- 配置：`config.json`（base = ModelScope 本地快照，copy 出工作副本并打 exp001 inputs_embeds clone 补丁，快照不动；
  LoRA r=16 α=32 dropout 0.05 on attention q/k/v/o + shared experts（routed=0 断言）；vision 冻结；
  lr 1e-4 cosine + 5% warmup；batch 1 × grad_acc 8；1 epoch = 125 步；bf16；gradient checkpointing；
  AdamW fused；seed 42 在模型/LoRA 初始化前设置；无续跑、无 plateau 早停；逐 microbatch 原始 loss 在反向/优化器步前检查非有限值）。
- 训练 bundle：`usvg-h009-train-bundle.zip`（sha `66306203…`，15,852,893 B；含 `eval_render.py`）。
- 预检（2 步）：成功（`train_runtime 38.7 s`，2 步 loss 2.0708；仅验证脚本与导入链路，**不作注册证据**；见 D37 apex stub）。
- 全量训练：见「结果」。

## 评测（三臂 + Voron OOD）

- 评测子集与指标全部沿用 #32/#33 冻结产物：L1 100 件（主读数）+ L2 20 件（描述）；Voron 20 张仅作 OOD 诊断臂。
- 三臂：base（#32 冻结输出）、base 复测（`base-retest-v2`，最终版入口脚本重跑 120 件）、LoRA（同 HF 路径/贪心参数加载 adapter）。
- 评分：冻结 `h009_score.py`（line F1 / 可渲染 / 召回）与 `h009_dim_metrics.py --baseline-scores ""`（#33 命中率 / 一致性）；
  `scripts/h009_probe_report.py` 独立按 sidecar 重建每臂合法输出集合并复算逐标注状态与逐件 line F1，验证冻结链、
  训练身份、env/入口/包收据后按预注册规则给出三态判决。
- 判决规则（prereg）：P1 line F1 配对差（±0.005 定胜负）单侧精确符号检验 p<0.05 且均值差 ≥+0.03（1e-6 整数精确比较）；
  P2 #33 一致性 Δ=(fail→pass − pass→fail)/n_evaluable >0 且按件聚类 bootstrap 95% CI 下限 >0；
  守卫：L1 可渲染件数 LoRA ≥ base、严重退化（逐件 F1 差 <−0.10）0 件；完整性失败→无法判定。

## 结果

**判决（`report.json`，`h009_probe_report.py`，2026-12-21T08:25:02Z，SHA `b9a7d234…`）：`verdict = uncertain`（无法判定），
`verdict_reasons = ["integrity check failed"]`。** 冻结规则：L1 有效件数 <90 或 L2 <18 → 完整性失败 → 无法判定。
完整结论：`research/h009-dimensioned-svg/conclusion.md`。

### 训练结果

- 全量 125/125 步成功（`train-out/summary.json` `finished`，elapsed 2,303.4 s）；loss 20 步窗口均值 1.7617 → 0.6439（125 条全部有限）；
  长度 min 1654 / median 3127 / max 4096、0 超长；adapter SHA `3b57d83a16f5a335…`、attempt `a5c36331…`；`integrity.training_failures` 为空（`training_checks` 通过）。

### 完整性（`report.json.integrity`）

| 项 | base | base 复测 | LoRA | 门槛 | 结果 |
|---|---:|---:|---:|---:|---|
| L1 有效输出 | 100 | 100 | **70** | ≥90 | **失败** |
| L2 有效输出 | 20 | 20 | **14** | ≥18 | **失败** |

其余完整性检查全过：冻结链、训练身份、三臂 env（复测 / LoRA 另有入口 SHA 与 probe bundle 收据；base 臂由 #32 冻结 scores /
输出 manifest 哈希绑定）、sidecar 与评分/dim 行交叉复算、line F1 复算；base 复测 120/120 SVG sha256 与 #32 冻结 manifest
一致率 1.0。复测与 LoRA 两臂 `rows.jsonl` / sidecar attempts 全 1（base 臂为 #32 遗留 sidecar，无 attempts 字段，报告按 1 处理）。

### L1 主读数（n=100；失败件按 0 计、不剔除）

| 指标 | base（= 复测） | LoRA | 预注册门槛 | 结果 |
|---|---:|---:|---|---|
| 可渲染件数（守卫） | 99 | **49** | LoRA ≥ base | 未过 |
| 严重退化件数（逐件 F1 差 <−0.10，守卫） | — | **80** | 0 | 未过 |
| line F1 全样本均值（P1） | 0.863329 | **0.198647** | 差 ≥+0.03 且单侧精确符号检验 p<0.05 | 差 −0.664683；胜/负/平 5/92/3；p=1.0；95% CI [−0.734, −0.592] → 未过 |
| #33 一致性率（P2） | 189/290 = 0.651724 | **18/290 = 0.062069** | Δ>0 且 bootstrap 95% CI 下限 >0 | fail→pass 4、pass→fail 175，Δ=−0.589655，CI [−0.6645, −0.5073] → 未过 |

（line F1 显示 6 位；LoRA 原始均值 0.1986465，`h009_score` 记 0.198646、`primary` 记 0.198647，差 −0.664683 按 micro 整数和计。）

- 尾部：L1 line F1 p10 0.69152 → 0.0；最差 3 件 `key-1800091-d0__front`（−0.999739）、`plate-600267-d0__front`（−0.996082）、
  `key-1800314-d0__right`（−0.987181）；LoRA 不可渲染 51/100（30 empty + 21 ok 但不可渲染），base 1/100。
- L2（描述性）：line F1 0.907642 → 0.146005（胜/负/平 1/19/0）；一致性 56/96 = 0.583333 → 5/96 = 0.052083。
- LoRA 生成行为：120 件中 36 件 `empty`（12,288 token 上限仍未闭合合法 SVG；单件 464–489 s），L1 30 / L2 6；按计划不重试（attempts 全 1）。

### Voron 20 张（OOD 诊断臂，不进判决）

| 臂 | ok | 可渲染率 | line F1 cairo（全 20 零填） | line F1 PyMuPDF（全 20 零填） | token recall（pdftotext） | numeric recall |
|---|---:|---:|---:|---:|---:|---:|
| base 复测 | 20/20 | 1.0 | 0.844816 | 0.844044 | 0.937085 | 0.958625 |
| LoRA | 16/20（4 empty） | 0.55 | 0.442769 | 0.439199 | 0.588145 | 0.6 |

注：两个 F1 列均为全 20 件零填、n_valid 11；可渲染率 0.55 = 11/20（16 个有效输出中 5 个不可渲染）。
LoRA 4 个 empty：`trident-buildplate-300`、`trident-buildplate-350`、`v0-hotend-mount`、`v2-buildplate-350`。

## 复跑

```bash
# 取数（幂等）
uv run --no-project --with pyarrow python -I scripts/h009_fetch_draftforge_train.py \
    --out data/draftforge-train \
    --manifest research/h009-dimensioned-svg/draftforge-train-manifest.json
# 派生（candidates 约 13 min；select 约 7 min；两次独立运行逐字节一致）
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with pyarrow --with "tokenizers<1" \
    --with pillow --with cairosvg python -I scripts/h009_make_train_subset.py candidates \
    --data data/draftforge-train --manifest research/h009-dimensioned-svg/draftforge-train-manifest.json \
    --test-data data/draftforge --test-manifest research/h009-dimensioned-svg/draftforge-test-manifest.json \
    --tokenizer _tmp/20261219-exp002/usvg-tokenizer/tokenizer.json \
    --out data/draftforge-train-subset --seed 20261220 --max-drawings 2500
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with pyarrow --with "tokenizers<1" \
    --with pillow --with cairosvg python -I scripts/h009_make_train_subset.py select \
    --data data/draftforge-train --manifest research/h009-dimensioned-svg/draftforge-train-manifest.json \
    --test-data data/draftforge --test-manifest research/h009-dimensioned-svg/draftforge-test-manifest.json \
    --tokenizer _tmp/20261219-exp002/usvg-tokenizer/tokenizer.json \
    --out data/draftforge-train-subset --seed 20261220 --max-seq-len 4096 --n-views 1000 \
    --summary docs/experiments/exp006-training-probe/train-subset.json
# 单元测试
uv run --no-project --with pyarrow python scripts/test_h009_fetch_draftforge_train.py
uv run --no-project python scripts/test_h009_make_train_subset.py
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib .venv/bin/python scripts/test_h009_probe_pipeline.py
```

GPU 步骤（长度冒烟、训练、评测）的操作见 `research/h009-dimensioned-svg/MODELSCOPE-PROBE.md`。

## 限制（跑前已知 + 登记）

同 `prereg.md` › limitations；另见 `implementation-notes.md` D34–D38（评审预算三轮用满、冒烟 bundle 的 `probe_common` 差异、
base-retest-v2 取代首跑、ModelScope 环境修补、推理入口 2 条 P2 登记）。

## 复跑记录（2026-12-20 → 2026-12-21，魔搭免费 24GB A10）

> 手册原按「会话 1/2/3」规划；实际 12-20 的冒烟、复测、训练与 LoRA 评测起跑都在同一次实例会话内完成（单次上限 4 h，到点前
> 30 分钟弹预警、到点自动停止），评测余下件在 12-21 两段实例会话续跑。文首 / 「限制」里的 `D34–D38` 是冻结时文本，
> D39–D43 为后续追加（见 `implementation-notes.md`）。

- **12-20 实例会话（11:07–14:55 UTC，到点前手动关闭）**：长度冒烟（3072 ok / 4096 ok / 8192 OOM → 选 4096）→ base 复测首跑（旧包）
  → 重建 `base-retest-v2`（120/120 ok、120/120 与 #32 冻结输出逐字节一致、wall 2,111.4 s）→ 训练 preflight 2 步 → 全量训练
  125/125 步（elapsed 2,303.4 s）→ 上传 lora-eval / voron-base / voron-lora 三个 probe bundle 并 `sha256sum` 对收据 →
  lora-eval 跑到 38/120 → 存 `lora-eval-partial.zip` 后页面「关闭」→「关闭实例」。
- **12-21 第一段（02:46–06:47 UTC，到点自动停止）**：同一命令 / 同一 `--out` 续跑 lora-eval（跳过已完成 38 件）→ 112/120。
- **12-21 第二段（07:08–08:24 UTC，手动关闭）**：首次「启动」遇平台「当前 GPU 资源使用人数较多」失败，稍后重试成功；续跑 lora-eval
  112→120（`finished`，84 ok / 36 empty）；依次跑 voron-base（20/20 ok，857.1 s）与 voron-lora（16 ok / 4 empty，2,623.4 s）
  （两字为 heartbeat `elapsed_s` 含加载；`summary.wall_seconds` 为 835.4 / 2,603.7）；`zip` 三份结果经 Code Editor 资源管理器下载到
  `_tmp/20261220-issue35/modelscope/`；最后由页面显式「关闭实例」并确认「已停止」（剩余额度 17h45m）。
- 操作偏差（D39–D43）见 `implementation-notes.md`。

本地评分与报告（冻结脚本，2026-12-21）：

```bash
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with numpy --with scipy --with pyarrow \
    --with pillow --with cairosvg python -I scripts/h009_score.py --subset data/draftforge-subset \
    --gen-dir _tmp/20261220-issue35/modelscope/lora-eval/lora-eval-out/gen --layers L1,L2 \
    --out _tmp/20261220-issue35/probe-results/lora-scores.json
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with numpy --with scipy --with pyarrow \
    --with pillow --with cairosvg python -I scripts/h009_dim_metrics.py --subset data/draftforge-subset \
    --data data/draftforge --manifest research/h009-dimensioned-svg/draftforge-test-manifest.json \
    --gen-dir _tmp/20261220-issue35/modelscope/lora-eval/lora-eval-out/gen --layers L1,L2 \
    --baseline-scores "" --out _tmp/20261220-issue35/probe-results/lora-dim.json
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with numpy --with scipy --with pyarrow \
    --with pillow --with cairosvg python -I scripts/h009_probe_report.py \
    --base-retest-scores _tmp/20261220-issue35/probe-results/base-retest-scores.json \
    --lora-scores _tmp/20261220-issue35/probe-results/lora-scores.json \
    --base-retest-dim-scores _tmp/20261220-issue35/probe-results/base-retest-dim.json \
    --lora-dim-scores _tmp/20261220-issue35/probe-results/lora-dim.json \
    --base-gen-dir _tmp/h009-exp003-out/out/gen \
    --base-retest-gen-dir _tmp/20261220-issue35/modelscope/base-retest-v2/base-retest-v2-out/gen \
    --lora-gen-dir _tmp/20261220-issue35/modelscope/lora-eval/lora-eval-out/gen \
    --train-out _tmp/20261220-issue35/modelscope/train-out \
    --voron-base-gen-dir _tmp/20261220-issue35/modelscope/voron-base/voron-base-out/gen \
    --voron-lora-gen-dir _tmp/20261220-issue35/modelscope/voron-lora/voron-lora-out/gen \
    --out docs/experiments/exp006-training-probe/report.json
```
