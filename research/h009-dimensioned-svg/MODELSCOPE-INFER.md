# h009 · #32 基线推理 · 魔搭 Notebook 免费 GPU 执行手册

> 目的：在魔搭免费 24GB GPU 上，用 HF 兼容入口对 DraftForge 单视图子集跑 base 贪心推理（预算内 100 + 预算外 20 + 冒烟 3），不花现钱。
> 口径：`infer_service.HFBackend.generate(prepared, GREEDY)`——T=0、seed 42、`max_tokens` 12,288、输入等比放大贴合 2048 后灰 pad。h007 confirm36 的贪心参照臂内部也是这条 `generate(prepared, GREEDY)` 请求；h009 直调，不带 h007 的重试与 selector 过滤。不是 vLLM 部署路径。
> 分工（Sato 2026-12-19）：Sato 起实例并打开 JupyterLab；AI 用浏览器接管上传、启动、查存活、取回。
> 远端只推理不评分（冒烟的渲染判定由 AI 拿回本地用 `h009_score.py` 做）；目标 SVG 不进上传包。
> ⚠️ 上传的 zip、`out/`、`run.log` **都不能放在解压目录（`bundle/`）里**——脚本只认 manifest 里的文件，解压目录多一个文件就会被校验拒绝。所有 python 命令带 `-B`（不写 `__pycache__`）。

## 1. 上传包

本地：`_tmp/20261219-issue32/usvg-h009-infer-bundle.zip`（不入库）。zip 的 SHA-256 记在 `docs/experiments/exp003-dimensioned-baseline/bundle.json`（`zip_sha256`）。

内容（扁平目录）：`h009_modelscope_infer.py` · `h007_modelscope_bench.py`（复用其本地快照加载）· `infer_service.py` · `deploy_bestofn.py` · `eval_render.py` · `items.jsonl`（只含 id、层、族、token 数、输入哈希、图片路径）· `images/*.png` · `manifest.json`（逐文件 SHA-256）。

打包：`uv run --no-project python -I scripts/h009_make_modelscope_bundle.py --receipt docs/experiments/exp003-dimensioned-baseline/bundle.json`

## 2. 起实例

魔搭 → Notebook → 新建实例 → **免费 24GB GPU** → 启动 → 打开 JupyterLab → Terminal。
先核一眼额度（页面右上角剩余时长）；起全量前与下方规则算出的 T_full / T_red 比较，剩余时长不够就停下问 AI。
本地模型快照必须已在（§3 第一行检查）；不在就停（K3），不要临时下载。

## 3. 目录与环境

```bash
# 本地快照必须已在（否则 K3 停，告诉 AI）：
ls /mnt/workspace/.cache/modelscope/models/baidu--Unlimited-SVG/snapshots/master/config.json
mkdir -p /mnt/workspace/usvg-h009/bundle
# 用 JupyterLab 文件浏览器把 usvg-h009-infer-bundle.zip 拖到 /mnt/workspace/usvg-h009/（不是 bundle/ 里）
cd /mnt/workspace/usvg-h009
sha256sum usvg-h009-infer-bundle.zip        # 必须等于 bundle.json 里的 zip_sha256
unzip -o usvg-h009-infer-bundle.zip -d bundle
ls bundle | head                           # 应有 5 个 .py + items.jsonl + manifest.json + images/
# 复用 #25 那次的环境：
source /mnt/workspace/venv-usvg/bin/activate
python -c "import torch, transformers; print(torch.__version__, transformers.__version__, torch.cuda.get_device_name(0))"
```

新装（仅当上面的环境不在）：

```bash
python -m venv /mnt/workspace/venv-usvg && source /mnt/workspace/venv-usvg/bin/activate
pip install -U pip
pip install modelscope transformers==4.46.3 tokenizers==0.20.3 \
  safetensors==0.8.0 pillow einops addict easydict accelerate numpy scipy
python -c "import torch; print(torch.__version__, torch.cuda.get_device_name(0))"
```

目录约定：解压目录 = `/mnt/workspace/usvg-h009/bundle`；日志 = `/mnt/workspace/usvg-h009/run.log`；输出 = `/mnt/workspace/usvg-h009/out`（在 `bundle/` 之外）。

## 4. 冒烟（3 件，不入评）

```bash
cd /mnt/workspace/usvg-h009/bundle
python -B h009_modelscope_infer.py --bundle . --out /mnt/workspace/usvg-h009/out --layers smoke
```

脚本先校验 `bundle/` 里每个文件与 manifest 一致（不一致 / 多文件 / 符号链接直接拒绝），再做一次模型快照加载（必须是本地快照 `local-snapshot`，否则报错）并打印 `ENV`。
跑完把冒烟结果打包取回给 AI（用来判 K2 与算耗时）：

```bash
cd /mnt/workspace/usvg-h009
zip -r smoke-results.zip out/gen out/rows.jsonl out/env.json out/summary.json out/heartbeat.json
```

用 JupyterLab 下载 `smoke-results.zip`，放到本机 `_tmp/20261219-issue32/modelscope/smoke/`（AI 解包后会用 `scripts/h009_score.py --layers smoke` 按正式渲染路径判 `renderable`，并看每件 `status` / `tokens` / `seconds`）。
AI 只看**耗时与可渲染性**，按冻结规则决定下一步：

- 任一件缺 `generated_tokens` 或 `generation_seconds` 非正 → 无法折算 → 不缩不跑，停下报告。
- 吞吐 r = Σ generated_tokens ÷ Σ generation_seconds（冒烟 3 件；冒烟件偏短——目标 token 中位 896，L1 是 1,488——必须按 tokens/s 折算，不能直接看秒数）。
- T_full = (1,488 × 100 + 3,094.5 × 20) ÷ r；T_red = (1,488 × 60 + 3,094.5 × 12) ÷ r。
- 派单优先级：K3（环境 / 本地快照 / 剩余额度）→ K2（可渲染）→ K4（耗时）。
- T_full ≤ 9 h → 全量；T_full > 9 h 且 T_red ≤ 9 h → 缩规模（`--limit-l1 60 --limit-l2 12`；评分 `--l1-plan 60 --l2-plan 12`）；T_red > 9 h → 停并报告（K4）。
- 冒烟 3 件里 ≥ 2 件 `renderable=false`（本地 `h009_score.py --layers smoke` 判定）→ 停（K2），先诊断，不跑全量。
- 冒烟件的 F1、召回、目检印象一律不看、不用。

## 5. 全量（预计 3–8 h，必须脱离终端跑）

```bash
cd /mnt/workspace/usvg-h009
nohup python -B bundle/h009_modelscope_infer.py --bundle bundle \
  --out /mnt/workspace/usvg-h009/out --layers L1,L2 > run.log 2>&1 &
```

缩规模时加 `--limit-l1 60 --limit-l2 12`（按 `items.jsonl` 的冻结顺序取前 N 件）。

**启动后必须验证存活**（三条都要有输出）：

```bash
ps -p "$(cat /mnt/workspace/usvg-h009/out/pid)" -o pid,etime,cmd   # 脚本自己写下的进程号
cat /mnt/workspace/usvg-h009/out/heartbeat.json      # 每完成一件重写一次：done / total / last_item
tail -3 /mnt/workspace/usvg-h009/run.log             # 每件一行 JSON
```

之后每隔一段时间再看一次 `heartbeat.json` 的 `done` 是否在涨、`updated_at` 是否新鲜。**Notebook 页面可以关，实例不能停**（空闲 1 h 会关机；nohup 进程在跑一般不算空闲，但请别依赖这一点——隔一两小时回来看一眼）。

## 6. 取回

跑完（`heartbeat.json` 的 `status` 为 `finished`，`out/summary.json` 已更新）后：

```bash
cd /mnt/workspace/usvg-h009
zip -r usvg-h009-results.zip out/gen out/rows.jsonl out/env.json out/summary.json out/heartbeat.json
```

用 JupyterLab 下载 `usvg-h009-results.zip`，放到本机 `_tmp/20261219-issue32/modelscope/`，告诉 AI。AI 解包校验后跑 `scripts/h009_score.py`，回填 exp003、issue #32 评论。**实例用完即关。**

结果里是 DraftForge 测试行的模型输出：只留本地与打包目录，不公开分发、不进任何训练数据；入库的只有分数与计数。

## 7. 中断与续跑

- 实例被关 / 进程被杀：重起后执行**同一条**命令即可（同样的 `--bundle`、`--out`、`--layers`、`--limit-*`、`--model-dir` 等）。已完成的件凭 `out/gen/<item_id>.json`
  （原子写，半截文件自动作废重跑）跳过；只有 sidecar 完好、输入哈希与配置指纹相符、且状态为 `ok` 时 `.svg` 与 `svg_sha256` 对得上才算完成；
  `timeout` / `error` 的件加 `--retry-failed` 才会重跑。全部已完成时重跑会补写 `summary.json` 与 `heartbeat.status = finished`。
- 同一 `--out` 同一时间只允许一个进程：`out/run.lock` 用 `flock` 持有，活着的进程持锁时第二个进程拒绝启动（`ps` 查 `out/pid` 看是谁）；持锁进程死掉后锁自动释放，直接重跑即可。
- **改过配置 / 模型 / 运行时（不同 revision、`--model-dir`、`--max-seconds`、`--limit-*`、bundle、GPU 或 torch / transformers 版本）就必须换一个新的 `--out`**：`env.json` 记了配置指纹（含 limits 与运行时）与模型快照逐文件 SHA-256，对不上时脚本拒绝运行，免得把两套环境的结果混在一起；已有 `env.json` 保留首次记录，不覆盖。
- 输出目录不在：说明 `/mnt/workspace` 被清空，已完成的件丢了——告诉 AI，不要从头硬跑。

## 8. 边界

- 这是 HF 兼容入口的贪心读数，不是 vLLM 部署路径；与真实图一臂（h006，vLLM）后端不同，不跨臂比较。
- 模型必须是魔搭本地快照（master；`load_with_fallback` 返回 `local-snapshot`），不是 HF 的 `b6398465`；不接受回退到默认分支；逐文件 SHA-256 记在 `out/env.json`，评分时会与 h007 那次的口径对照登记。
- 单件时限 900 s 只是防卡死；冻结的 `HFBackend` 在 `run_one` 自计耗时 0.98× 时限（882 s）即抛 `BackendTimeout`（该件记 `timeout`、不留 SVG）。`generation_seconds` 只量生成阶段，`prepare_seconds` 另记；`hit_token_limit` 表示撞到 12,288 tokens 上限。
- `prepare()` 失败记 `status = error`（没有计时）；不加 `--retry-failed` 时它算已完成、不会自动重跑；要重跑失败件就加 `--retry-failed`。
- 免费池满 / 依赖装不上 / 模型快照缺失：告诉 AI 卡在哪一步，不改脚本硬扛。

## 9. 执行记录（2026-12-20，魔搭免费 24GB GPU）

- 实例：NVIDIA A10 24GB 免费 GPU（torch 2.13.0+cu130 / transformers 4.46.3 / modelscope 1.40.1 / Python 3.12.13）；本地快照在 `/mnt/workspace/.cache/modelscope/models/baidu--Unlimited-SVG/snapshots/master`。
- 上传 zip（1,689,909 B，SHA-256 `e11cb5d0…`）→ `sha256sum` 一致 → 解压到 `/mnt/workspace/usvg-h009/bundle`，日志与输出在 `bundle/` 之外；终端用 `python -B` 跑（未生成 `__pycache__`）。
- 冒烟 3 件：3/3 `ok`（17.9 / 11.2 / 11.1 s；545 / 396 / 395 tokens）；本地 `h009_score.py --layers smoke` 判 `renderable=1.0`；r=33.2 tokens/s → T_full = 1.76 h → 全量（未缩规模）。
- 全量：120/120 `ok`，wall 2,108.3 s（35.1 min）；120 件 `ok`，无 `hit_token_limit`。
- 取回：`usvg-h009-results.zip` 204,794 B → 本地 `_tmp/20261219-issue32/modelscope/`；评分结果 `docs/experiments/exp003-dimensioned-baseline/scores.json`（verdict `uncertain`）。实例用完已关。
