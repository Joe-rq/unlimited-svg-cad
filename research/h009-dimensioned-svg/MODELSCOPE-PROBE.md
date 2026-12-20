# h009 · #35 训练探针 · 魔搭 Notebook 免费 GPU 执行手册

> 目的：在魔搭免费 24GB GPU（A10）上跑 #35 的三步——**会话 1** 长度冒烟 + base 复测；
> **会话 2** LoRA 训练（预检 2 步 → 全量 125 步）；**会话 3** 评测（LoRA L1/L2、Voron 两臂）。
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
- 运行前后核对：页面右上角剩余时长；单次会话 ≤10 h，空闲 1 h 会自动关机。

## 1. 会话 1 · 长度冒烟 + base 复测（预计 1–1.5 h）

上传并核对：
- `_tmp/20261220-issue35/length-smoke/usvg-h009-length-smoke-bundle.zip`
  （sha256 见 `_tmp/20261220-issue35/length-smoke/receipt.json` 的 `zip_sha256`）
- `_tmp/20261220-issue35/probe-base-retest/usvg-h009-probe-base-retest.zip`
  （sha256 `bc2d779e50d8c72bb70f067146ca8b029a42c05e16383714fd5ff13fdd9164eb`）

```bash
cd /mnt/workspace/usvg-h009-probe
sha256sum usvg-h009-length-smoke-bundle.zip usvg-h009-probe-base-retest.zip
rm -rf smoke-bundle base-retest-bundle
mkdir smoke-bundle base-retest-bundle
unzip -q usvg-h009-length-smoke-bundle.zip -d smoke-bundle
unzip -q usvg-h009-probe-base-retest.zip -d base-retest-bundle
ls smoke-bundle | head; ls base-retest-bundle | head
```

**1a. 长度冒烟**（约 5–10 分钟：3 个档 3072/4096/8192，各一个子进程加载模型）：

```bash
python -B smoke-bundle/h009_length_smoke.py --bundle smoke-bundle \
  --out /mnt/workspace/usvg-h009-probe/smoke-out
```

结束时终端打印 `case 3072: ok peak_alloc=… GiB …` 等三行并写出 `smoke-out/length_smoke.json`。
任何一档 `oom` 是正常读数（脚本会记下继续跑别的档），照常取回。

**1b. base 复测**（120 件，约 35–50 分钟；与 #32 同一 HF 路径/贪心参数，必须脱离终端）：

```bash
cd /mnt/workspace/usvg-h009-probe
nohup python -B base-retest-bundle/h009_probe_infer.py --bundle base-retest-bundle \
  --out /mnt/workspace/usvg-h009-probe/base-retest-out --layers L1,L2 \
  > base-retest.log 2>&1 &
```

启动后**必须验证存活**（三条都有输出）：

```bash
ps -p "$(cat /mnt/workspace/usvg-h009-probe/base-retest-out/pid)" -o pid,etime,cmd
cat /mnt/workspace/usvg-h009-probe/base-retest-out/heartbeat.json
tail -3 base-retest.log
```

之后隔一阵看 `heartbeat.json` 的 `done` 是否在涨；`status: finished` 即完成。

**1c. 取回**：

```bash
cd /mnt/workspace/usvg-h009-probe
zip -r smoke-out.zip smoke-out/length_smoke.json smoke-out/case_*.json
zip -r base-retest-results.zip base-retest-out/gen base-retest-out/rows.jsonl \
  base-retest-out/env.json base-retest-out/summary.json base-retest-out/heartbeat.json
```

用 JupyterLab 把 `smoke-out.zip`、`base-retest-results.zip` 下载到本机
`_tmp/20261220-issue35/modelscope/`，告诉 AI。**实例用完即关。**

## 2. 会话 2 · LoRA 训练（预检 2 步 → 全量 125 步；待 prereg 冻结后）

（待 bundle 建好后回填：zip 路径、sha256、解压目录、命令）

```bash
# 预检（2 步，写进单独的 preflight-out，约 5–10 分钟）
python -B train-bundle/h009_train_probe.py --bundle train-bundle \
  --out /mnt/workspace/usvg-h009-probe/preflight-out --max-steps 2
# 全量（nohup）
nohup python -B train-bundle/h009_train_probe.py --bundle train-bundle \
  --out /mnt/workspace/usvg-h009-probe/train-out > train.log 2>&1 &
```

取回：`train-out/adapter/`（`adapter_model.safetensors`、`adapter_config.json`、`binding.json`）、
`train-out/{length_report,loss_report,summary,heartbeat}.json`、`train.log`，zip 下载到
`_tmp/20261220-issue35/modelscope/train/`。**实例用完即关。**

## 3. 会话 3 · 评测（LoRA L1/L2 + Voron 两臂；与训练同会话或另起）

（待 LoRA bundle 建好后回填）
