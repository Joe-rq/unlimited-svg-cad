# 来源登记

| 来源 | 类型 | 可信度 | 覆盖什么 | 备注 |
|---|---|---|---|---|
| 本地实测（verifier / 渲染对比 / 冒烟日志） | 本地实测 | 高 | 判据是否成立、成本与速度 | 冲突时最高优先级，见 brief.md |
| CAD-VGDrawing 原始 SVG/PNG 与 DeepCAD 来源 | 官方数据 | 高 | 训练数据的几何内容 | 数据许可继承 DeepCAD，未明确 |
| Unlimited-SVG 官方 README 与 HF config | 官方 | 高 | 模型结构、推理参数、显存口径 | 只含推理代码，无训练代码 |
| Modal 官方定价页 | 官方 | 高 | 成本口径 | 2026-12-01 核实：Starter $0/月 + $30/月额度 |
| resources/Unlimited-SVG/modeling_unlimitedsvg.py | 本地逆向 | 高 | forward() 契约（labels 的 CE loss、图像三件套） | h001 判据的出处 |
| resources/MolSeek-OCR（HaCTang/MolSeek-OCR，MIT） | 他人积累 | 中 | DeepSeek-OCR-2 LoRA SFT 的 collator 模式与 LoRA 接线 | 只借模式自己写；模型类不同，照抄是错的 |
| star-vector（Apache 2.0） | 他人积累 | 中 | SVG 训练范式与 SVG-Bench 评测指标 | 模式参考 |
| LLaMA-Factory / ms-swift | 他人积累 | 低 | 框架选型 | 已证伪：不支持 Unlimited-SVG，见 research 001 |

> 冲突时按可信度排序，可信度相同取更接近原始材料的那条；模型记忆不算来源。
> 传闻必须单列，不得和官方材料混在一张表里。
