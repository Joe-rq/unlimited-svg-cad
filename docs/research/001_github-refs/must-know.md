# 决策点 · 选哪些 GitHub 项目作为 Unlimited-SVG CAD LoRA 训练的参考

> 2026-12-01。**这一份是给 AI 用的裁刀，不是给你答的题。**
> 先写下不可妥协的几条，让候选逐格回答；**允许大量功能根本不读**。

## 我要作的决定

选哪些 GitHub 项目作为 Unlimited-SVG CAD LoRA 训练的参考——clone 进 `resources/` 哪几个、只登记不 clone 哪几个、放弃哪几条路线。

## 一、这件事上，我不可妥协的是哪几条

逐条编号。每条要能被「原生支持 / 部分 / 没有」回答，答不了的说明写得太虚。

| # | 不可妥协的 | 为什么它是命门 | 怎么算满足 |
|---|---|---|---|
| 1 | 有可复用的 VLM LoRA SFT 训练管线：image+text→target 数据组织、labels -100 掩码、冻结 vision encoder、LoRA target modules、Trainer 集成 | train_lora.py 现在卡在 forward() 闸门上，没有现成管线可对照，pilot 就开不了工 | 源码里有一套跑通过的同类管线，能逐行对上我们这五件 |
| 2 | 训练写法针对 DeepSeek-OCR 系（Unlimited-SVG 的同源底座） | Unlimited-SVG 基于 DeepSeek-OCR，模型类不同则 forward/labels 处理全得重写，借来的只是模式不是代码 | 针对 DeepSeek-OCR / DeepSeek-OCR-2 写过训练代码，且注明了模型类 |
| 3 | 有 SVG/工程图方向的评测办法（渲染后比对、几何/结构相似度），而不只报 loss | eval_render.py 的判据现在只有“渲染后比对”一句话，没有可抄的度量 | 源码或论文里有针对 SVG 的度量（像素之外），且说明了为什么像素度量不够 |

## 二、知道了它们，我要作的是哪一个决定

> 决定 `resources/` 里留哪几个参考仓，以及 train_lora.py 是“照抄改造”还是“只借模式自己写”。

## 三、哪些看起来相关，但知道了也不改变这个决定

**排除项。一条不看的，抵十条要看的。**

- 纯扩散式 text-to-SVG（SVGDreamer 等）：方法路线不同，训练与评测都借不上
- Go/JS 的 SVG 生成库、logo 矢量库：与训练无关
- 通用 VLM 微调框架里与 DeepSeek-OCR 无关的部分：只问“支不支持 DeepSeek-OCR”，不支持就停
- YOLO/检测类 VLM 微调示例：任务形态不同

## 四、我的预判

**不必假装客观。** 写下你现在的猜测，让 AI 回源码去推翻它。

| 我怀疑 | 请核实 |
|---|---|
| MolSeek-OCR 的 LoRA SFT 能直接套到 Unlimited-SVG 上 | 回源码确认：它的模型类是 DeepSeek-OCR-2，Unlimited-SVG 是 UnlimitedSVGForCausalLM——核实 collator 与 runtime patch 是否模型专属 |
| StarVector 有完整训练代码可复用 | 回源码确认：训练脚本与数据格式是否在仓里，模型结构是否与 Unlimited-SVG 同构 |
| LLaMA-Factory 支持 DeepSeek-OCR | 回支持列表确认：列表里只有 DeepSeek LLM/R1，没有 DeepSeek-OCR |

---

**放行**：三条命门都填了、都能被「有 / 部分 / 没有」回答，就可以开始取材。
