# h009 · #32 基线推理 · 魔搭 Notebook 免费 GPU 执行手册

> 目的：在魔搭免费 24GB GPU 上，用 HF 兼容入口对 DraftForge 单视图子集跑 base 贪心推理（预算内 100 + 预算外 20 + 冒烟 3），不花现钱。
> 口径：`infer_service.HFBackend.generate(prepared, GREEDY)`——T=0、seed 42、`max_tokens` 12,288、输入等比放大贴合 2048 后灰 pad，与 confirm36 的贪心参照臂（`runs/h007/bench_confirm_modelscope.json`）是同一条调用。不是 vLLM 部署路径。
> 分工（Sato 2026-12-19）：Sato 起实例并打开 JupyterLab；AI 用浏览器接管上传、启动、查存活、取回。
> 远端只推理不评分；目标 SVG 不进上传包。

## 1. 上传包

本地：`_tmp/20261219-issue32/usvg-h009-infer-bundle.zip`（不入库）。包内文件的 SHA-256 记在 `docs/experiments/exp003-dimensioned-baseline/bundle.json`。

内容（扁平目录）：`h009_modelscope_infer.py` · `h007_modelscope_bench.py`（复用其本地快照加载）· `infer_service.py` · `deploy_bestofn.py` · `eval_render.py` · `items.jsonl`（只含 id、层、族、token 数、输入哈希、图片路径）· `images/*.png` · `manifest.json`（逐文件 SHA-256）。

打包：`uv run --no-project python -I scripts/h009_make_modelscope_bundle.py --receipt docs/experiments/exp003-dimensioned-baseline/bundle.json`

## 2. 起实例

魔搭 → Notebook → 新建实例 → **免费 24GB GPU** → 启动 → 打开 JupyterLab → Terminal，进 `/mnt/workspace`。
先核一眼额度（页面右上角剩余时长）；不足 8 h 就不要起全量，先告诉 AI。

## 3. 环境

若 `/mnt/workspace/venv-usvg` 还在（#25 那次装的），直接用；不在再装：

```bash
cd /mnt/workspace && mkdir -p usvg-h009 && cd usvg-h009
# 用 JupyterLab 文件浏览器把 usvg-h009-infer-bundle.zip 拖进来，然后：
unzip -o usvg-h009-infer-bundle.zip
# 复用已有环境：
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

## 4. 冒烟（3 件，不入评）

```bash
cd /mnt/workspace/usvg-h009
python h009_modelscope_infer.py --bundle . --out /mnt/workspace/usvg-h009/out --layers smoke
```

脚本会先校验包内每个文件的 SHA-256（不一致直接拒绝运行），再打印 `ENV`（GPU、模型来源、**模型快照逐文件 SHA-256** 写在 `out/env.json`）。
把最后几行（每件一行 JSON：`status` / `tokens` / `limit` / `seconds`）贴给 AI。AI 只看**耗时与可渲染性**，按冻结规则决定下一步：

- 折算单件耗时 = 1,488 ÷（冒烟件生成 token 之和 ÷ 生成秒数之和）。冒烟件偏短（目标 token 中位 896，L1 是 1,488），所以必须按 tokens/s 折算，不能直接看秒数。
- 折算值 > 150 s → L1 缩到 60、L2 缩到 12（全量命令加 `--limit-l1 60 --limit-l2 12`，评分加 `--l1-plan 60 --l2-plan 12`）。
- ≥ 2 件 `status` 不是 `ok` → 停（K2），先诊断，不跑全量。
- 冒烟件的 F1、召回、目检印象一律不看、不用。

## 5. 全量（预计 3–8 h，必须脱离终端跑）

```bash
cd /mnt/workspace/usvg-h009
nohup python h009_modelscope_infer.py --bundle . \
  --out /mnt/workspace/usvg-h009/out --layers L1,L2 > run.log 2>&1 &
```

缩规模时加 `--limit-l1 60 --limit-l2 12`（按 `items.jsonl` 的冻结顺序取前 N 件）。

**启动后必须验证存活**（三条都要有输出）：

```bash
ps -p "$(cat /mnt/workspace/usvg-h009/out/pid)" -o pid,etime,cmd   # 脚本自己写下的进程号
cat /mnt/workspace/usvg-h009/out/heartbeat.json      # 每完成一件重写一次：done / total / last_item
tail -3 run.log                                        # 每件一行 JSON
```

之后每隔一段时间再看一次 `heartbeat.json` 的 `done` 是否在涨、`updated_at` 是否新鲜。**Notebook 页面可以关，实例不能停**（空闲 1 h 会关机；nohup 进程在跑一般不算空闲，但请别依赖这一点——隔一两小时回来看一眼）。

## 6. 取回

跑完（`heartbeat.json` 的 `status` 为 `finished`）后：

```bash
cd /mnt/workspace/usvg-h009
zip -r usvg-h009-results.zip out/gen out/rows.jsonl out/env.json out/summary.json out/heartbeat.json
```

用 JupyterLab 下载 `usvg-h009-results.zip`，放到本机 `_tmp/20261219-issue32/modelscope/`，告诉 AI。AI 解包校验后跑 `scripts/h009_score.py`，回填 exp003、issue #32 评论。**实例用完即关。**

结果里是 DraftForge 测试行的模型输出：只留本地与打包目录，不公开分发、不进任何训练数据；入库的只有分数与计数。

## 7. 中断与续跑

- 实例被关 / 进程被杀：重起后执行**同一条**命令即可。已完成的件凭 `out/gen/<item_id>.json`（原子写，半截文件自动作废重跑）跳过；
  只有 sidecar 完好、输入哈希相符、且状态为 `ok` 时 `.svg` 与 `svg_sha256` 对得上才算完成；`timeout` / `error` 的件加 `--retry-failed` 才会重跑。
  全部已完成时重跑会补写 `summary.json` 与 `heartbeat.status = finished`，不会把任务晾在半路。
- 同一 `--out` 同一时间只允许一个进程：`out/run.lock` 里的 pid 还活着时第二个进程会拒绝启动；死进程留下的锁会被自动接管。
- 输出目录不在：说明 `/mnt/workspace` 被清空，已完成的件丢了——告诉 AI，不要从头硬跑。

## 8. 边界

- 这是 HF 兼容入口的贪心读数，不是 vLLM 部署路径；与真实图一臂（h006，vLLM）后端不同，不跨臂比较。
- 模型是魔搭本地快照（master），不是 HF 的 `b6398465`；逐文件 SHA-256 记在 `out/env.json`，评分时会与 h007 那次的口径对照登记。
- 单件时限 900 s 只是防卡死；冻结的 `HFBackend` 在 0.98× 时限（882 s）即判超时并抛 `BackendTimeout`（该件记 `timeout`、不留 SVG）。是否撞 12,288 tokens 上限以 `hit_token_limit` 为准。
- 免费池满 / 依赖装不上 / 模型快照缺失：告诉 AI 卡在哪一步，不改脚本硬扛。
