# 取舍卡 · 选哪些 GitHub 项目作为 Unlimited-SVG CAD LoRA 训练的参考

> 2026-12-01。**这一步的最终产物。一页纸。**

## 这次不可妥协的几条

1. 有可复用的 VLM LoRA SFT 训练管线（数据组织、labels -100 掩码、冻结 vision encoder、LoRA target、Trainer 集成）
2. 训练写法针对 DeepSeek-OCR 系（Unlimited-SVG 的同源底座）
3. 有 SVG/工程图方向的评测办法（渲染后比对、几何/结构相似度），而不只报 loss

## 我选择什么

> 首选 MolSeek-OCR（改造用：借 collator 模式与 LoRA 接线）+ Drawing2CAD（数据管线与 STEP2SVG 留路）+ star-vector（评测度量清单与训练范式）；备选 Finetune-Qwen2.5-VL（只借 LLaMA-Factory 配置形态）。

## 我放弃什么

> 放弃“LLaMA-Factory / ms-swift 直接接入”这条路（前者不支持 DeepSeek-OCR，后者只到 DeepSeek-OCR 且未核实合并状态），放弃“找一个能直接套的 Unlimited-SVG 训练代码”（全网没有），放弃扩散式 text-to-SVG 路线。

## 依据来自哪一类

- [ ] 自有积累 —— 本仓脚手架是改造对象；ReJev 后训练经验只在方法论层面算数
- [x] 他人积累 —— 5 个仓已 clone 进 `resources/`（MolSeek-OCR、Drawing2CAD、star-vector、Finetune-Qwen2.5-VL、Unlimited-SVG），2 个只查未 clone（LLaMA-Factory、ms-swift PR #6238）
- [ ] 自己跑的 —— 尚未跑；pilot 冒烟实验 `docs/experiments/exp001-forward-smoke/` 待开，跑完再改这张卡

---

## 拿两把尺子量一遍

### 一、复用分级：能用到什么程度

| 来源 | 权限 | 这次实际用到哪一步 |
|---|---|---|
| **自家的** | 可照搬，先确认权利与时效 | 本仓脚手架直接改；ReJev 经验只借方法论 |
| **外部的** | 只读借鉴——读懂再自己写，先查协议 | MolSeek-OCR（MIT）、Drawing2CAD（MIT）、star-vector（Apache 2.0）、Finetune-Qwen2.5-VL（Apache 2.0）——读懂后自己写，绝不复制粘贴；交付前回参考区比对有没有抄 |

### 二、满意与最优：什么时候够

| | |
|---|---|
| **最优** | 把所有选项都比一遍，选最好的那个 |
| **满意** | 搜到够好就停 |

**这次的停止线是什么？**：三条命门各有一家“部分满足”且已 clone 到本地，能列出拍板点，就停。不再为“有没有更好的框架”继续搜。

## 支持它的最强依据

> MolSeek-OCR 的 `lora_sft.py:507-515` 与 `DeepSeek_OCR_2.py:416-436` 是一套跑通过的 DeepSeek-OCR 系 LoRA SFT 写法，collator 的 -100 掩码模式可直接照搬；Drawing2CAD 的 README:55/67 把 CAD-VGDrawing 的四视图与 STEP2SVG 渲染管线一次讲清；star-vector 的 `metrics/` 给了 SVG 评测的现成度量清单。

## 反对它的最强依据

> 没有任何一家写过 Unlimited-SVG 本身的训练代码——MolSeek-OCR 是 DeepSeek-OCR-2，模型类不同，forward() 闸门仍须自己验；star-vector 的评测是通用图标/图表方向，没有工程图几何精度；Finetune-Qwen2.5-VL 的 HEAD 停在 2025-02-07，半死。

## 仍未补齐的缺口

> 只写一处——最该补的那一处：pilot 10 步冒烟还没跑，forward() 闸门仍是未知数。在 `docs/experiments/exp001-forward-smoke/` 跑完之前，train_lora.py 的写法取舍定不下来。

## ⚠️ 需要你拍板的地方

| # | 需要拍板的 | 选项 | 我的建议 | 拍了吗 |
|---|---|---|---|---|
| 1 | train_lora.py 是“照 MolSeek-OCR 改造”还是“只借模式自己写” | A 照抄改造 / B 只借模式自己写 | B：模型类不同，照抄会把 DeepSeek-OCR-2 的专属 patch 带进来；collator 模式与 LoRA 接线照搬，forward 部分自己写 | ☑ 2026-12-01 Sato：只借模式自己写 |
| 2 | 是否把 STEP2SVG-Pipeline 也 clone 进 resources/，为以后加尺寸标注留路 | A 现在 clone / B 第二阶段再说 | B：第一阶段单视图几何已够，带标注是第二阶段的事；但先把它记进 sources.md 备查 | ☑ 2026-12-01 Sato：第二阶段再说 |
| 3 | 是否接受“满意就停”——不再继续搜框架 | A 停 / B 再搜一轮 | A：三条命门已有答案，继续搜只会拖 pilot | ☑ 2026-12-01 Sato：可以停了 |

---

## 停，还是再补一个

**判据**：能列出上面那些拍板点，就够了。列不出来，是还没读懂。

停不下来时的自检：**关掉搜索**，写下我选什么、我舍什么，
再找一条**对这个选择最不利**的依据攻击它——选择不变、命门无空白，就停。

---

## 收尾三件

1. **判断落回真相源**：这张卡上确认下来的结论，整理进 `vault/truth/`，句句带出处。
   材料留在参考区（可重建，不进仓），**你的判断必须进仓**。
2. **交付前回一趟参考区**：拿它比对，查自己有没有抄。
   **同一份材料，开工前是老师，交付前是尺子。**
3. **放行**：新开一个空会话，只喂这一份，问三句——选了什么？舍了什么？哪里要我拍板？答得齐就过。
