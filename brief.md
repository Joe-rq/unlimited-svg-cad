# 研究简报 — Unlimited-SVG CAD LoRA 训练
> 建于 2026-12-01。研究问题的唯一出处，别处只放指针不放副本；要改问题，回这里改。
> 来源：`.42cog/intent.md`（收敛方向）——那份是方向正本，这里是研究口径。

## 要回答什么问题

让百度 Unlimited-SVG 把带尺寸标注的机械工程图转成结构准确、可编辑的 SVG，要回答三问：底模离得多远（#32）？尺寸怎么量才算对（#33）？在 DraftForge 上做一次有界后训练能学到多少（#35）？

## 答案以什么为准

同 `.42cog/intent.md` 的「怎么算数」与「真相源与权重」；冲突时以 intent 为准。

每条假设自己的判据写在它的 `prereg.md` 里；这里只写整个项目共用的那条底线。

## 做到哪为止

基线（#32）→ 尺寸级指标（#33）→ 评测基准是否立项（看基线读数）→ 有界训练探针（#35）→ 技术报告更新。

| 暂不纳入的事 | 缘由 |
|---|---|
| 全量微调 | AdamW 要 50GB+ 显存，不在 $30/月预算内，只做 LoRA |
| 用 T4 训练 | 16GB 预期 OOM |
| 自建带尺寸标注的数据集与生成管线 | 已有 DraftForge（CC BY 4.0），只做它没覆盖的部分 |
| 真实图纸的规模化扩充（如 Onshape） | 公开可核实、许可清楚的只有约 20 张；走 Onshape 要账号与 API 协议，暂不做 |
| 真实病人或真实市场数据 | 与本项目无关，且是红线 |

## 手头有什么、受什么限制

- 材料与数据：CAD-VGDrawing svg_raw.zip（442MB，157,591 模型 × 4 视图，已在 Lenovo PC）；DraftForge（HF，CC BY 4.0，先取测试分片）；Voron 图纸 20 张（GPL-3.0）；Unlimited-SVG 源码与权重（HF，6.67GB）；MolSeek-OCR / star-vector 等参考实现（`resources/`，只读借鉴）。
- 工具与环境：Lenovo PC（Modal CLI 已登录，xinlanlove123）+ Modal L4/A100；本地三台机器都没有 CUDA，训练只能走 Modal。
- 时间：Santa 与 Gemma 截止在即，SVG 项目穿插推进。
- 经费与算力：Modal $30/月免费额度；冒烟约 $0.05–0.1，pilot 5k 约 $0.86（L4 估计，待实测）。
- 伦理与许可：Unlimited-SVG MIT；CAD-VGDrawing 数据许可继承 DeepCAD、未明确，商用前复核。

## 一条假设走到哪一步算完成

本项目自己的完成标准：

- [ ] 可证伪的假设，和至少一条对立解释
- [ ] 冻结的判据：`prereg.md` 与 `prereg.receipt.json`
- [ ] 至少一条能复现的研究记录
- [ ] 三态结论（支持 / 证伪 / 无法判定，哪种都算走完）与适用边界

注：本项目用 rd-prereg 的 receipt 制代替 research-workflow 默认的 `prereg.lock.json`——receipt 多带人工签名与双谱系评审产物，见 `research/README.md` 的接法说明。
