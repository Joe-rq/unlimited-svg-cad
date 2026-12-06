# 步 1 · 魔搭 Notebook 执行手册（Best-of-N）

> 目标：fresh 24 张 × N=8 温度采样，测 oracle@8 与可部署 selection@8。
> 平台：魔搭 Notebook 免费 24GB GPU（单次 ≤10h、空闲 1h 关机、总额 36h、`/mnt/workspace` 100GB）。
> 你只需要：启动实例 → 上传一个 zip → 跑两条命令。评分与分析我来做。

## 1. 上传包

本地路径：`_tmp/20261206-bestofn/usvg-step1-bundle.zip`

里面只有三样（约 2MB）：

- `step1_modelscope.py`（自包含推理脚本）
- `fresh24.jsonl`（24 张 fresh 样本，已与 50 heldout / 1,000 训练集去重）
- `images/`（24 张输入 PNG，来自 Modal Volume）

## 2. 启动实例

魔搭 → Notebook → 新建实例 → 选**免费 24GB GPU** 规格 → 启动。
打开 JupyterLab（或 Terminal），进入 `/mnt/workspace`。

## 3. 环境（只需一次）

```bash
cd /mnt/workspace
mkdir -p usvg-step1 && cd usvg-step1
# 用 JupyterLab 文件浏览器把 zip 拖进来，然后：
unzip usvg-step1-bundle.zip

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

## 4. 冒烟（1 张 × 2 候选）

```bash
python step1_modelscope.py --smoke \
  --data fresh24.jsonl --image-root images \
  --out /mnt/workspace/usvg-step1 --render
```

看 `out/smoke/base.jsonl` 与 `samples.jsonl` 的 `tokens` / `seconds` / `ok`。
如果两张都 `ok`，再跑全量；如果 `tokens` 经常顶到 12288，把 `--max-new-tokens` 调到 30000（会变慢）。

## 5. 全量（24 张 × 8 候选）

在 **notebook cell** 里跑（避免终端空闲被判定关机）：

```bash
!cd /mnt/workspace/usvg-step1 && source /mnt/workspace/venv-usvg/bin/activate && \
python step1_modelscope.py \
  --data fresh24.jsonl --image-root images \
  --out /mnt/workspace/usvg-step1 \
  --n 8 --temperature 0.7 --top-p 0.95 \
  --max-new-tokens 12288 --max-seconds 90 --render
```

- 预计 216 次生成（24 × (1 base + 8 samples)）；20–30 秒/次约 1–2 小时。
- 脚本每完成一条就追加写盘；中断后重跑同一条命令会跳过已完成的 `(part, sample)`。
- token / 时间硬顶已内置；`hit_limit` / `timeout` 会逐条记录。

## 6. 取回

```bash
cd /mnt/workspace
zip -r usvg-step1-results.zip usvg-step1 \
  -x 'usvg-step1/*.png' >/dev/null 2>&1 || true
# 实际需要的是 base.jsonl / samples.jsonl / renders/ / run_meta.json
zip -r usvg-step1-results.zip usvg-step1/base.jsonl usvg-step1/samples.jsonl \
  usvg-step1/run_meta.json usvg-step1/renders
```

用 JupyterLab 下载 `usvg-step1-results.zip`，放到本机
`_tmp/20261206-bestofn/results/`，告诉我路径；我跑 oracle@8 / selection@8 评分。

## 7. 预算与止损

- 魔搭免费额度：本次预计 1–2 小时（36h 总额的 3–6%）；不花 Modal。
- 如果 smoke 就出现大面积 `no_svg` 或 `timeout`：停，把 `smoke/` 发我，先调 cap / 温度。
- 分数门槛：oracle ΔF1 ≥ +0.02 且 selection 捕获 ≥50% 才进确认集；否则按讨论里的停止线处理。
