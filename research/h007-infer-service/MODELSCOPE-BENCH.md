# #25 固定测试集计时 · 魔搭 Notebook 免费 GPU 执行手册

> 目的：Modal 触发 spend limit，用魔搭 Notebook 免费 24GB GPU 跑 #25 的固定测试集（confirm36）计时与质量读数。
> 后端：走 #25 的 **HF 兼容入口**（`deploy_bestofn.run_one` 顺序采样 #25 冻结策略 tau=0.90），不是 Modal 上验证过的 vLLM 批量路径；候选分布与 vLLM 不同，报告会标明 `backend: hf-compatible`。
> 你只需要：启动实例 → 上传一个 zip → 跑两条命令 → 把结果 zip 下回给我。

## 1. 上传包

本地路径：`_tmp/20261217-h007-modelscope/usvg-h007-bench-bundle.zip`（约 3–4 MB）

内容（扁平目录）：

- `h007_modelscope_bench.py`（计时 + 策略执行 + 断点续跑）
- `infer_service.py` / `deploy_bestofn.py` / `eval_render.py`（#25 策略与评分依赖）
- `confirm36.jsonl` + `images/`（36 张固定测试集输入与真值 SVG）
- `manifest.json`（逐文件 sha256）、`README-MODELSCOPE.md`（本文件）

## 2. 启动实例

魔搭 → Notebook → 新建实例 → 选**免费 24GB GPU** 规格 → 启动。
打开 JupyterLab（或 Terminal），进入 `/mnt/workspace`。

## 3. 环境（只需一次）

```bash
cd /mnt/workspace
mkdir -p usvg-h007-bench && cd usvg-h007-bench
# 用 JupyterLab 文件浏览器把 usvg-h007-bench-bundle.zip 拖进来，然后：
unzip usvg-h007-bench-bundle.zip

python -m venv /mnt/workspace/venv-usvg
source /mnt/workspace/venv-usvg/bin/activate
pip install -U pip
pip install modelscope transformers==4.46.3 tokenizers==0.20.3 \
  safetensors==0.8.0 pillow einops addict easydict accelerate \
  numpy scipy cairosvg

# 镜像一般自带 torch；确认版本与 GPU：
python -c "import torch; print(torch.__version__, torch.cuda.get_device_name(0))"
```

如果 `cairosvg` 导入失败（缺 libcairo）：

```bash
apt-get update && apt-get install -y libcairo2
```

## 4. 冒烟（1 张，约 2–4 分钟）

```bash
cd /mnt/workspace/usvg-h007-bench
python h007_modelscope_bench.py --data confirm36.jsonl --image-root images \
  --out /mnt/workspace/usvg-h007-bench/out --limit 1
```

看打印的 `ENV`（gpu / revision_used / model_load_seconds）与第 1 行 `f1` / `total_s`，并确认 `out/rows_confirm.jsonl` 已生成。
若 `pinned revision failed … falling back to ModelScope default branch`：属预期（魔搭通常只有默认分支，会记录 `revision_used: null` 与 `revision_fallback`，继续即可）。

## 5. 全量（36 张，预计 75–110 分钟）

在 **notebook cell** 里跑（避免终端空闲被判定关机；已做按零件断点续跑）：

```bash
!cd /mnt/workspace/usvg-h007-bench && /mnt/workspace/venv-usvg/bin/python \
  h007_modelscope_bench.py --data confirm36.jsonl --image-root images \
  --out /mnt/workspace/usvg-h007-bench/out
```

- 每张图：首批 4 候选（≥0.90 早停）或 8 候选 + 贪心 base 参照；顺序采样约 25–30 s/次。
- 输出：`out/rows_confirm.jsonl`（逐件，追加写）、`out/bench_confirm_ms1.json`（汇总：冷启动/分阶段 P50/P95、可渲染率、F1、严重退化）。
- 中断后重跑同一条命令会跳过已完成零件。

## 6. 取回（把结果给我）

```bash
cd /mnt/workspace/usvg-h007-bench
zip -r usvg-h007-bench-results.zip out
```

用 JupyterLab 下载 `usvg-h007-bench-results.zip`，放到本机
`_tmp/20261217-h007-modelscope/`，告诉我一声；我读取后回填到
`runs/h007/bench_confirm_modelscope.json`、更新 `research/h007-infer-service/README.md` 与 #25，并提交推送。实例用完即关。

## 7. 边界

- 这是 HF 兼容入口的顺序采样读数（冷启动 = 模型加载耗时），不是 vLLM 部署路径延迟；报告会同时记录 `backend` 与 `revision_used`。
- 无预算花费：仅用魔搭免费 24GB GPU 额度（单次 ≤10h、空闲 1h 关机、总额 36h）。
- 若实例启动失败/免费池已满/依赖装不上，直接告诉我卡在哪一步，不改脚本硬扛。
