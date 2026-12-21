# h009 · #35 训练探针 · 魔搭 Notebook 免费 GPU 执行手册

> 目的：在魔搭免费 24GB GPU（A10）上跑 #35 的三步——**会话 1** 长度冒烟 + base 复测；
> **会话 2** LoRA 训练（预检 2 步 → 全量 125 步）；**会话 3** 评测（LoRA L1/L2、Voron 两臂）。
> 实际执行为三段实例会话（单次上限 4 h），见 §5。
> 分工同 #32：**Sato 起实例并过滑块验证**（打开 JupyterLab 终端），**AI 用 ego-browser 接管**
> 上传 / 启动 / 查存活 / 取回。所有 python 命令带 `-B`（不写 `__pycache__`）。
> ⚠️ 上传的 zip、`*.log`、`*out/` 一律**不能放进解压目录（`*-bundle/`）**——脚本只认 manifest
> 里的文件，解压目录多一个文件就会被校验拒绝。输出目录全部在 bundle 之外。

## 0. 每次会话的通用准备

```bash
mkdir -p /mnt/workspace/usvg-h009-probe && cd /mnt/workspace/usvg-h009-probe
source /mnt/workspace/venv-usvg/bin/activate
python -c "import torch, transformers, peft, yaml; print(torch.__version__, transformers.__version__, peft.__version__)"
# 若 peft / pyyaml 缺失（torch 不要动）：
#   pip install peft==0.17.1 pyyaml==6.0.2
ls /mnt/workspace/.cache/modelscope/models/baidu--Unlimited-SVG/snapshots/master/config.json   # 快照必须在
```

- 上传 zip 用 JupyterLab 文件浏览器拖到 `/mnt/workspace/usvg-h009-probe/`；
  用 `sha256sum <zip>` 与本机 `_tmp/20261220-issue35/**/receipt.json` 的 `zip_sha256` 核对。
- 解压到**新建的空目录**（如 `rm -rf smoke-bundle && mkdir smoke-bundle && unzip -q <zip> -d smoke-bundle`）。
- 运行前后核对：页面右上角剩余时长；**单次会话实际到点上限 4 h**（见 §5 / D39；早期手册写的「≤10 h」不适用），到点前 30 分钟平台会弹预警，空闲 1 h 会自动关机。

## 1. 会话 1 · 长度冒烟 + base 复测（预计 1–1.5 h）

上传并核对：
- `_tmp/20261220-issue35/length-smoke/usvg-h009-length-smoke-bundle.zip`
  （sha256 `2fd47e675f6fdcece26947e135952788b043fd8ac3d59fc4b5f3ff55a86b74b3`）
- `_tmp/20261220-issue35/probe-base-retest-v2/usvg-h009-probe-base-retest-v2.zip`
  （sha256 `efe7138164c7a2cd985ce1fbe8cb07439263206ab271345b08d13414858834ab`；正式复测包）
  旧包 `_tmp/20261220-issue35/probe-base-retest/usvg-h009-probe-base-retest.zip`（`bc2d779e…`）
  已由 v2 取代，仅留作首跑记录，**不要再用**。

```bash
cd /mnt/workspace/usvg-h009-probe
sha256sum usvg-h009-length-smoke-bundle.zip usvg-h009-probe-base-retest-v2.zip
rm -rf smoke-bundle base-retest-v2-bundle
mkdir smoke-bundle base-retest-v2-bundle
unzip -q usvg-h009-length-smoke-bundle.zip -d smoke-bundle
unzip -q usvg-h009-probe-base-retest-v2.zip -d base-retest-v2-bundle
ls smoke-bundle | head; ls base-retest-v2-bundle | head
```

**1a. 长度冒烟**（约 5–10 分钟：3 个档 3072/4096/8192，各一个子进程加载模型）：

```bash
python -B smoke-bundle/h009_length_smoke.py --bundle smoke-bundle \
  --out /mnt/workspace/usvg-h009-probe/smoke-out
```

结束时终端打印 `case 3072: ok peak_alloc=… GiB …` 等三行并写出 `smoke-out/length_smoke.json`。
任何一档 `oom` 是正常读数（脚本会记下继续跑别的档），照常取回。

**1b. base 复测（v2）**（120 件，约 35–40 分钟；与 #32 同一 HF 路径/贪心参数，必须脱离终端）：

```bash
cd /mnt/workspace/usvg-h009-probe
nohup python -B base-retest-v2-bundle/h009_probe_infer.py --bundle base-retest-v2-bundle \
  --out /mnt/workspace/usvg-h009-probe/base-retest-v2-out --layers L1,L2 \
  > base-retest-v2.log 2>&1 &
```

启动后**必须验证存活**（三条都有输出）：

```bash
ps -p "$(cat /mnt/workspace/usvg-h009-probe/base-retest-v2-out/pid)" -o pid,etime,cmd
cat /mnt/workspace/usvg-h009-probe/base-retest-v2-out/heartbeat.json
tail -3 base-retest-v2.log
```

之后隔一阵看 `heartbeat.json` 的 `done` 是否在涨；`status: finished` 即完成。

**1c. 取回**：

```bash
cd /mnt/workspace/usvg-h009-probe
zip -r smoke-out.zip smoke-out/length_smoke.json smoke-out/case_*.json
zip -r base-retest-v2-results.zip base-retest-v2-out/gen base-retest-v2-out/rows.jsonl \
  base-retest-v2-out/env.json base-retest-v2-out/summary.json base-retest-v2-out/heartbeat.json
```

用 JupyterLab 把 `smoke-out.zip`、`base-retest-v2-results.zip` 下载到本机
`_tmp/20261220-issue35/modelscope/`，告诉 AI。**实例用完即关。**

## 2. 会话 2 · LoRA 训练（prereg + receipt + freeze manifest 之后）

上传并核对 `_tmp/20261220-issue35/train-bundle/usvg-h009-train-bundle.zip`
（sha256 `66306203ede71b2cfb0e080b9d90c20290d3f06d00cbae2634cff9194077e3eb`，15,852,893 B；
见 `docs/experiments/exp006-training-probe/train-bundle.json`）。

```bash
cd /mnt/workspace/usvg-h009-probe
sha256sum usvg-h009-train-bundle.zip
rm -rf train-bundle && mkdir train-bundle && unzip -q usvg-h009-train-bundle.zip -d train-bundle
# 预检（2 步；写进单独的 preflight-out，约 5–10 分钟；preflight 不是注册跑，不得送评）
python -B train-bundle/h009_train_probe.py --bundle train-bundle \
  --out /mnt/workspace/usvg-h009-probe/preflight-out --max-steps 2
# 全量（125 步，预计 0.7–1.5 h；必须脱离终端）
nohup python -B train-bundle/h009_train_probe.py --bundle train-bundle \
  --out /mnt/workspace/usvg-h009-probe/train-out > train.log 2>&1 &
```

启动后**必须验证存活**（三条）：

```bash
ps -p "$(cat /mnt/workspace/usvg-h009-probe/train-out/pid)" -o pid,etime,cmd
cat /mnt/workspace/usvg-h009-probe/train-out/heartbeat.json
tail -3 train.log
```

结束后 `heartbeat.json` 的 `status` 为 `finished`，`train-out/summary.json` 的 `status=finished`、
`global_step=125`、`adapter/` 里有 `adapter_model.safetensors`、`adapter_config.json`、`binding.json`。
若 `status=failed`（非有限 loss 或步数不足）→ 记录失败，不送评。

取回：

```bash
cd /mnt/workspace/usvg-h009-probe
zip -r train-results.zip train-out/adapter train-out/loss_report.json train-out/length_report.json \
  train-out/summary.json train-out/heartbeat.json train.log
```

下载 `train-results.zip` 到本机 `_tmp/20261220-issue35/modelscope/`。**实例用完即关。**

## 3. 会话 3 · 评测（LoRA L1/L2 + Voron 两臂）

> 实际执行见 §5：评测被 4 h 单次会话上限切成三段续跑（D39）。

bundle 由本地脚本打包（含 adapter，`adapter/` 必须在 bundle 清单内）；三条完整命令（本机，先把下载的
`train-results.zip` 解到 `_tmp/20261220-issue35/modelscope/train-out/`）：

```bash
# 1) LoRA 评测包（DraftForge L1/L2）
uv run --no-project python -I scripts/h009_make_probe_bundle.py --name lora-eval \
    --subset data/draftforge-subset \
    --adapter-dir _tmp/20261220-issue35/modelscope/train-out/adapter \
    --out-dir _tmp/20261220-issue35/probe-lora-eval \
    --receipt _tmp/20261220-issue35/probe-lora-eval/receipt.json
# 2) Voron base 复测包
uv run --no-project python -I scripts/h009_make_probe_bundle.py --name voron-base-retest \
    --ood-dir _tmp/20261209-issue18/ood \
    --out-dir _tmp/20261220-issue35/probe-voron-base-retest \
    --receipt _tmp/20261220-issue35/probe-voron-base-retest/receipt.json
# 3) Voron LoRA 包
uv run --no-project python -I scripts/h009_make_probe_bundle.py --name voron-lora \
    --ood-dir _tmp/20261209-issue18/ood \
    --adapter-dir _tmp/20261220-issue35/modelscope/train-out/adapter \
    --out-dir _tmp/20261220-issue35/probe-voron-lora \
    --receipt _tmp/20261220-issue35/probe-voron-lora/receipt.json
```

三个收据（各含 `bundle_manifest_sha256` / `zip_sha256` / `scripts_sha256` / `adapter_sha256`）与
`packed_items_sha256` 追加进 `docs/experiments/exp006-training-probe/probe-bundles.json`
（role：`lora`、`voron_base_retest`、`voron_lora`；`base_retest` 已有），供报告逐臂核对。

每个 zip（`_tmp/20261220-issue35/probe-*/usvg-h009-probe-*.zip`）上传到 `/mnt/workspace/usvg-h009-probe/`
后 `sha256sum` 对收据 → 解压到 `lora-eval-bundle/`、`voron-base-bundle/`、`voron-lora-bundle/`
（`rm -rf X && mkdir X && unzip -q <zip> -d X`）→ 运行（脱离终端）：

```bash
cd /mnt/workspace/usvg-h009-probe
nohup python -B lora-eval-bundle/h009_probe_infer.py --bundle lora-eval-bundle \
  --out /mnt/workspace/usvg-h009-probe/lora-eval-out --layers L1,L2 --adapter-dir adapter \
  > lora-eval.log 2>&1 &
nohup python -B voron-base-bundle/h009_probe_infer.py --bundle voron-base-bundle \
  --out /mnt/workspace/usvg-h009-probe/voron-base-out --layers OOD > voron-base.log 2>&1 &
nohup python -B voron-lora-bundle/h009_probe_infer.py --bundle voron-lora-bundle \
  --out /mnt/workspace/usvg-h009-probe/voron-lora-out --layers OOD --adapter-dir adapter \
  > voron-lora.log 2>&1 &
```

依次检查 `out/pid`、`heartbeat.json`、日志尾；完成后分别 zip `out/gen rows.jsonl env.json
summary.json heartbeat.json` 下载到 `_tmp/20261220-issue35/modelscope/`。**实例用完即关。**
本地评分与判决：`h009_score.py`（L1,L2）→ `h009_dim_metrics.py --baseline-scores ""`
→ `h009_probe_report.py`（见 `docs/experiments/exp006-training-probe/README.md`）。

## 4. 执行记录（2026-12-20，会话 1）

- 实例：魔搭 Notebook 免费 24GB GPU（NVIDIA A10；torch 2.13.0+cu130 / transformers 4.46.3 /
  modelscope 1.40.1 / peft 0.17.1 / Python 3.12.13；`venv-usvg` 缺 peft → `pip install peft==0.17.1`）。
- 长度冒烟：`smoke-bundle`（zip sha `2fd47e67…`）`python -B smoke-bundle/h009_length_smoke.py
  --bundle smoke-bundle --out /mnt/workspace/usvg-h009-probe/smoke-out`；
  3072 ok（12.682 / 14.760 GiB，2.093 s）· 4096 ok（14.476 / 17.234 GiB，2.557 s）· 8192 OOM（3.94 GiB 要不到）；
  按冻结规则选 4096。取回 `_tmp/20261220-issue35/modelscope/smoke-out/`。
- base 复测：`base-retest-bundle`（zip sha `bc2d779e…`）120 件 `nohup python -B
  base-retest-bundle/h009_probe_infer.py --bundle base-retest-bundle --out
  /mnt/workspace/usvg-h009-probe/base-retest-out --layers L1,L2`；120/120 ok、wall 2,170.6 s（36.2 min）、
  L1 p50 17.5 s / L2 p50 21.1 s；取回 `_tmp/20261220-issue35/modelscope/base-retest-results.zip`
  （206,527 B）。本地核对：120/120 SVG sha256 与 #32 冻结 manifest 完全一致；冻结 `h009_score.py`
  读数与 exp003 逐位一致（L1 F1 0.863329，B 0.97561）。
- 操作偏差：无（终端首次 `keyboard.paste` 粘到剪贴板旧文本、长命令 `keyboard.type` 偶发首字符重复，
  改用「先点击终端 + 前置空格 + 逐条短命令」后正常；不影响任何产物）。

## 5. 执行记录（2026-12-20 单次实例会话 · 2026-12-21 两段）

> 手册 §1–§3 原按「会话 1 / 2 / 3」规划；实际 12-20 的冒烟、复测、训练与 LoRA 评测起跑都在**同一次**实例会话内完成（单次上限
> 4 h，到点前 30 分钟弹预警、到点自动停止），评测余下件在 2026-12-21 的两段实例会话续跑（D39–D43；正文见
> `implementation-notes.md`）。

- **12-20 实例会话（11:07–14:55 UTC，到点前手动关闭）**：长度冒烟（§1a）→ base 复测首跑 → 重建 `base-retest-v2` 并复跑（§1b）→
  `train-bundle` 上传 + `sha256sum` 对账 → apex stub 修好（D37）→ preflight 2 步 → 全量训练 125/125 步（elapsed 2,303.4 s，
  adapter `3b57d83a…`）→ 取回 `train-results.zip` → 上传 lora-eval / voron-base / voron-lora 三包并解压 → lora-eval 跑到
  38/120 → 存 `lora-eval-partial.zip` 后页面「关闭」→「关闭实例」。
- **12-21 第一段（02:46–06:47 UTC，到点自动停止）**：同一命令续跑 lora-eval（`--out` 不变，自动跳过已完成 38 件）→ 跑 74 件
  （38→112）→ 剩 8 件（全部 L2）。期间 06:15 UTC 平台弹「剩余不足 30 分钟」预警模态框，挡住终端的 watcher 读数（D41，已手动关掉
  并确认远端继续推进）。
- **12-21 第二段（07:08–08:24 UTC，手动关闭）**：首次启动遇「当前 GPU 资源使用人数较多」失败（D40），数分钟后重试成功 →
  续跑 lora-eval 112→120（`finished`，84 ok / 36 empty）→ voron-base 20/20 ok（857.1 s）→ voron-lora 16 ok / 4 empty
  （2,623.4 s）→ 三份 zip 经 Code Editor 资源管理器「下载...」取回到 `_tmp/20261220-issue35/modelscope/` → 页面点「关闭」→
  「关闭实例」并确认「已停止」（剩余额度 17h45m）。
- 本地：冻结 `h009_score.py` / `h009_dim_metrics.py --baseline-scores ""` 评分 LoRA 臂 → `h009_probe_report.py` 出
  `docs/experiments/exp006-training-probe/report.json`（`verdict = uncertain`，完整性失败：L1 有效 70<90、L2 14<18）。
