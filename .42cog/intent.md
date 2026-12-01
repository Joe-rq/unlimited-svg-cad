# Unlimited-SVG CAD LoRA 训练 · 意向书

> 意向即行动。这一份文件决定这个系统会长成什么样。
> **只有一处必须你亲自过目：收敛方向。其余是草稿，看不顺眼再动。**
> **它现在一定是粗的。跑完 `-research` 会回来改——四步是循环，不是直线。**

## 收敛方向（唯一）

为百度 Unlimited-SVG 做机械 CAD 工程图方向的 LoRA 后训练，让它把单视图机械工程图转成结构准确、可编辑的 SVG。先单视图（等轴测 FrontTopRight）跑通，再扩展到多视图。

怎么算数：每件产出与这个方向的关联度，看三件事——① held-out 图纸上生成 SVG 与真值渲染图的几何/结构相似度（渲染后比对，不只看 loss）；② 一次 run 的 Modal 花费，是否在 $30/月额度内；③ pilot 5k 的 10 步冒烟 loss 是否下降。三件缺一，方向就没落到实处。

## 真难题

- 百度只放了推理代码，没放训练代码，custom 模型 forward() 能不能接 Trainer 式训练，至今未验证——pilot 的第一关就是它。
- 数据是瓶颈：CAD-VGDrawing 只有几何，没有文字、没有尺寸标注，教不会 Unlimited-SVG 最强的“小文字”那一手；真实机加工图纸要自己渲染才有。
- 输出常超 10k tokens、上限 30k，推理就要 12GB+ 显存；本地三台机器都没有 CUDA，只能走 Modal，成本和抢占都得算进去。

## 不做什么

| 不做 | 为什么不做 |
|---|---|
| 全量微调 | AdamW 要 50GB+ 显存，不在 $30/月预算内，只做 LoRA |
| 用 T4 训练 | 16GB 预期 OOM，只做推理/评估也不推荐 |
| 直接训带尺寸标注的真实机加工图纸 | CAD-VGDrawing 里没有这类数据，要做需另建渲染管线，另立项 |
| 引入真实病人或真实市场数据 | 与本项目无关，且是红线 |

## 真相源与权重

冲突时信谁，从高到低（`-research` 那一步再排）：

1. 本地实测：verifier 与渲染对比（scripts/eval_render.py 产出的渲染图与分数）
2. CAD-VGDrawing 原始 SVG/PNG 与其 DeepCAD 来源
3. Unlimited-SVG 官方 README 与 HF config（推理参数、显存口径）
4. Modal 官方定价页（成本口径）

## 作品区

- 目录：`runs/`
- 系统实际产出什么：一次训练 run（`runs/rNNN-<短名>/`），含 config 副本、LoRA adapter、eval 报告、成本记录
- **怎么算合格（验证闭环）**：冒烟 loss 下降 + held-out 渲染对比优于 base 模型 + 单次 run 成本在当月额度内

---

*`aias-meta-init` 起草于 2026-12-01。改这份文件不需要跑任何命令。*
