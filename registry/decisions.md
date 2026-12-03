# 决策登记

| 日期 | 决策 | 理由 | 状态 |
|---|---|---|---|
| 2026-12-01 | train_lora.py 只借模式自己写 | MolSeek-OCR 的模型类不同（DeepSeek-OCR-2 vs Unlimited-SVG），collator 模式可借，forward 部分须按 Unlimited-SVG 自己写 | 已定（research 001） |
| 2026-12-01 | STEP2SVG-Pipeline 第二阶段再说 | 自渲染带尺寸标注图纸是另一个项目，当前只做单视图几何 | 已定（research 001） |
| 2026-12-01 | 搜框架到此为止 | LLaMA-Factory / ms-swift 均不支持 Unlimited-SVG，无人发布过其训练代码 | 已定（research 001） |
| 2026-12-01 | 只做 LoRA，不做全量微调；只用 L4/A100，不用 T4 | 全量微调 AdamW 要 50GB+ 显存超预算；T4 16GB 预期 OOM | 已定（intent.md） |
| 2026-12-01 | 先单视图 FrontTopRight，再扩展多视图 | 4 视图拆成单样本，630k 样本量太大；等轴测先行验证链路 | 已定（intent.md） |
| 2026-12-01 | 研究外框用 research-workflow，执行用 aias-rd，冻结用 rd-prereg 的 receipt 制 | 外框管骨架与门禁，rd-* 管可执行的脚本与对抗评审；receipt 比 lock.json 多带人工签名与评审产物 | 已定（本次接线） |
| 2026-12-01 | 每次 GitHub 推送前过 pr-ready | 2026-12-01 的 346541f 推送漏了 Pillow 补丁文件，事后才发现 | 已定（本次接线） |
