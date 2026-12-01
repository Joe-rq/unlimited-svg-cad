# exp001 · forward() 冒烟：Unlimited-SVG 能不能接 Trainer 式训练

> 2026-12-01。状态：**待跑**（代码已写好，数据与 Modal 还在 Sato 那边）。

## 假设

Unlimited-SVG 的 `UnlimitedSVGForCausalLM.forward()` 能接受 Trainer 式的
`(input_ids, attention_mask, labels, images, images_seq_mask, images_spatial_crop)`
batch，并在 10 步内给出有限且下降的 loss。

依据（源码，不是推测）：`resources/Unlimited-SVG/modeling_unlimitedsvg.py:540-602`
forward 接受 labels 并算 shifted-CE loss；`:372-515` 定义了图像三件套；
`:703-960` 的 infer() 给了 prompt 与图像预处理配方。research 001 的取舍是
“只借模式自己写”，collator 按此配方自己实现，LoRA 接线借 MolSeek-OCR 的模式。

## 做法

1. Sato 在自己机器上：下载 CAD-VGDrawing，解压到 `data/cadvg/svg_raw/`；
   跑 `python scripts/prepare_data.py --split pilot --n 5000 --view FrontTopRight`
   生成 `data/cadvg/pilot.jsonl`；把数据传到 Modal Volume。
2. Sato 在自己机器上（已 `modal setup`）：`modal run modal/app.py::forward_smoke`
   —— L4、10 步、8 个样本、r=16，约 5 分钟，<$0.1。
3. 看 verdict 行：`SMOKE_PASS loss A -> B` 或 `SMOKE_FAIL: <原因>`；
   再跑 `bash runs/r001-pilot-smoke/check.sh <日志文件>` 过一遍护栏。

## 结论

（待跑完填写。）

## 准备中的修正（2026-12-01 ~16:55，未跑先记）

`prepare_data.py` 原先假设 `svg_raw/<id>/<View>.svg`，但实测 zip 是分片布局
`svg_raw/<shard>/<id>/<id>_<View>.svg`（如 `svg_raw/0000/00000007/00000007_FrontTopRight.svg`）。
旧写法会对每个分片记 missing_view，产出空的 pilot.jsonl。已改成
`rglob(f"*_{view}.svg")`，并用 zip 里 1 个真实模型验证过：written=1，
PNG 2048×2048 RGB，JSONL 字段正确。修好的文件还在我这边，同步到 PC +
在 PC 上装 cairosvg 这两步要等前台会话再做（后台准备会话连不上 PC）。

## 改变了哪一个取舍

- 若 PASS：train_lora.py 的写法取舍定型——forward 闸门关闭，v1.b（pilot 5k，500 步）
  可以开工；`docs/MODAL_EVAL.md` 的 sec/sample 估计换成实测值。
- 若 FAIL：按日志里的失败模式分流——TypeError/shape 问题改 collator；
  loss 不下降改 lr 与掩码；OOM 改 batch/seq——改完重跑本实验，不开新实验。
