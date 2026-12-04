---
prereg_id: 20261201-pilot-5k
hypothesis: "500 个训练零件、1 epoch 的 LoRA 可减少留出集上的 A/C 形状错误，同时保持渲染率与线条 F1。已确认基线至少 7 件，完整计数待复核。"
foreknowledge:
  human: ⬜ 待定   # 1-8，你自己那一档；⛔ 只有你知道看过什么
  ai: 7
  cutoff: ""
  note: "已见原版 50 件基线与低分叠图分类，未见本试验微调结果。human 由 Sato 本人填写。"
design: "固定 50 个零件，原版与 LoRA 逐件对照。先完成原版分类并锁定训练清单，再依同一标准分类微调输出。"
instrument:
  needs: "L4、已登记哈希的训练 JSONL、原版及 LoRA SVG、GT SVG 与可复核的叠图。"
  have: "原版报告、12 件人工分类、1 件不可渲染记录、50 行配对复核表、专用训练配置与 Modal 入口。"
  swappable: "本轮沿用原版评测使用的模型 revision、解码与评分设置。"
variables:
  manipulated: ["同一原版模型加载或不加载 h002 LoRA"]
  measured: ["出现 A 或 C 的零件数（并集）", "可渲染件数/50", "可渲染样本平均线条 F1"]
sample_size: 50
sample_size_rationale: "沿用已评测且与 pilot 按零件隔离的全部 50 件，逐件比较。"
stopping_rule: "一次 500 件、1 epoch 训练，同一 50 件完整评测一次。"
blinding: "人工按参考图及生成图判 A/C。复核时遮住 F1 与另一个模型的分类；初筛的 12 件曾按低 F1 选取。"
models: "configs/lora_h002_500.yaml；r16，lr 1e-4，单卡 batch 1，梯度累积 8，1 epoch。"
inference_criteria: "同一模型 revision、FrontTopRight、贪心、上限 30000 token；评分 512px、容差 2px。阈值沿用 #8，冻结前登记完整原版件数。"
exclusions: "预先固定 50 件。不可渲染件记 E 并进入渲染率分母；可渲染图均须判 A/C，无论 F1。"
missing_data: "缺少产物与模型输出不可渲染分开记录。必要产物缺失或有 pending 时不能作成功宣判。"
exploratory: ["错配对照", "B/D/E 的变化", "修复件与新增错误件的 ID"]
verdict_rules:
  success: "数据完整且 A/C 并集 ≤3，至少 49/50 可渲染，可渲染均值 F1 ≥0.8739。"
  failure: "数据完整且 A/C ≥7，或数据完整且任一守卫指标跌破阈值。"
  uncertain: "必要数据不完整，或守卫均满足且 A/C 在 4 至 6 件之间。"
limitations:
  - "在同一批 50 件上发现和复测目标错误，结论仅用于决定是否扩训。"
  - "人工复核有主观性，须记录边界案例；单视图、无标注几何图不能代表真实加工图。"
---

# h002 首轮微调（冻结前草案）

## 逐件复核

用 review-50.csv 对照原版报告。已确认 A（多画无依据的边或结构）4 件、C（本应等宽的长方体画成楔形）3 件、B 4 件、D 1 件、E 1 件；其余 37 件待看。对所有能渲染的图都检查 A 和 C，同件同时命中记 AC，合计只算一件。只有完成目视复核才可记 none；B/D 与目标错误共存时优先记目标类，其他现象记在评审记录。LoRA 独立填写同一张表的第三列，记录新增及修复的 ID。E 表示模型输出确实无法渲染，缺失原始文件记 pending。

在有 svg_raw.zip 和原版生成 SVG 的工作树，从仓库根目录执行：

```sh
python runs/h002-baseline-full50/make_overlays.py --all
python scripts/prepare_h002.py data/cadvg
```

## 冻结与运行

1. 完成 37 件复核，登记最终 A/C 件数。训练清单按零件 ID 的 SHA-256 顺序从 pilot 取 500 件。抽查实际长条、盒体、台阶样例，在评审记录列出代表 ID；覆盖不足则在冻结前调整并重审清单。
2. 记录 h002-500.jsonl 的完整 SHA-256，将同一文件上传至已有训练 PNG 的 Volume。Sato 本人填写 foreknowledge.human；按 #8 完成双谱系评审，单独提交冻结版，另一个提交保存 receipt。此 PR 是冻结准备。
3. 冻结后从仓库根目录执行以下命令。训练按配置运行 1 epoch（有效 batch 8，约 63 个优化步；以 Trainer 实际日志为准）。训练入口逐次创建独立输出目录，并在加载模型前核对传入的清单哈希。

```sh
modal volume put unlimited-svg-cad data/cadvg/h002-500.jsonl /cadvg/h002-500.jsonl
modal run modal/h002.py::train_h002 --manifest-sha256 <冻结的SHA256>
modal run modal/app.py::evaluate --adapter <训练日志中的绝对adapter目录> --n 50
```

2026-12-02 的原始低分分类见 runs/h002-baseline-full50/error-classes.md；2026-12-03 本修订将全量复核与固定训练处方纳入设计。
