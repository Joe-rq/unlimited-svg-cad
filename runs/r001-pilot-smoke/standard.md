# 标准样本 · pilot 5k 10 步冒烟：验 Unlimited-SVG forward() 接 Trainer

> 2026-12-01。**这一步的最终产物之一。一页纸。**
> 「我亲手改的那一处」**AI 不许代填**——AI 出十版，挑与改必须是人。

## 一、正——先立一个样本

### 第一眼层：先改哪一层

冒烟跑完，Sato 第一眼看到的是一行 verdict（示例——数字为虚构）：

```
SMOKE_PASS loss 7.2143 -> 5.9810 steps=10 gpu=L4 secs=187 est_cost=$0.05
```

外加三件东西：Volume 上的 `runs/r001-pilot-smoke/attempt-NN/adapter/`（第 N 次尝试的独立目录，存下来的 LoRA）、同尝试目录的 `smoke_report.json`（loss 序列与成本）、一份日志（每步一行 `step N loss X.XXXX`，存为同尝试目录的 `smoke.log`）。三件都在 Volume 上（容器内 `/data/runs/r001-pilot-smoke/attempt-NN/`），这三件齐了，pilot 5k 才有资格开工。

另：check.sh 的 16 条负面模式全未触发（exit 0）是 prereg 成功档的第三个条件，不属于 7 条约束，是独立的护栏层。

### 参照物：照着什么做

| 给什么 | 具体是哪一份 | 照它的哪一层 |
|---|---|---|
| 别人的成品 | `resources/MolSeek-OCR/lora_sft.py:507-515`、`DeepSeek_OCR_2.py:416-436` | 只照 collator 的 -100 掩码模式与 LoRA 接线，不照模型专属部分 |
| 别人的成品 | `resources/Unlimited-SVG/modeling_unlimitedsvg.py:540-602`（forward + labels 的 CE loss）、`:372-515`（图像三件套与 no_grad）、`:703-960`（infer 的 prompt 与图像配方） | 只照 forward 契约——这是判据的出处 |
| 同一对象的上一版 | 本仓 `scripts/train_lora.py`（脚手架版，只加载模型、不跑步数） | 照它的冻结逻辑与 LoRA target 解析，补上 collator 与 Trainer |

自己的旧作可照搬，**但先确认权利与时效**；别人的**只读借鉴**——读懂再自己写。

### 硬约束：可判定的那几条

1. 恰好 10 步，loss 全程有限（非 NaN、非 inf），且末步 loss < 首步 loss。
2. 每步打印一行 `step N loss X.XXXX`，可被 `scripts/verify_smoke.py` 解析。
3. 传给 forward() 的 batch 键只能是 input_ids / attention_mask / labels / images / images_seq_mask / images_spatial_crop——不出现 pixel_values。
4. 每张图的图像 token 数 = 1057（no-crop、image_size 2048：num_queries=32，(32+1)×32+1），images_spatial_crop = [[1,1]]。
5. labels 只在 target 段非 -100；prompt 与图像 token 段全为 -100。
   约束 4、5 由 collator 对每 batch 构造时断言（违规即报错停跑），
   审计日志只记首批。
6. 跑完保存 adapter 到 Volume 上的 `runs/r001-pilot-smoke/attempt-NN/adapter/`（第 N 次尝试的独立目录，容器内 `/data/runs/r001-pilot-smoke/attempt-NN/adapter/`），并写同尝试目录的 `smoke_report.json`（loss 序列、GPU 机型、耗时、预估 $，另含 batch_keys、图像 token 数、labels 掩码计数、vision trainable params、adapter 是否保存、代码文件哈希、补丁后模型文件哈希——供 `verify_smoke.py` 核验）。
7. 全程 L4，不用 T4；不做全量微调；vision encoder 参数 requires_grad 全为 False。

**能数的才能查。** 「简洁一点」查不了，「组块不超过四个」查得了。

### 要几版，各是什么角度

| 版本号 | 角度 | 一句话说明 |
|---|---|---|
| v1.a | 只验 forward | 10 步、8 个样本，7 条约束全过 + check.sh 绿即过；这是 exp001 |
| v1.b | pilot 5k | 500 步，5,000 样本，测真实 sec/sample，更新 MODAL_EVAL |
| v1.c | 20k | 20,000 样本，r=32，第一个真正可评的 adapter |

**变体一律带编号。** 一句「这个更好」，三天后没人知道指的是哪一个。

**把样本做便宜，再做好：**

- **做便宜**：v1.a 只要 10 步、不到 5 分钟、不到 $0.1——先把它跑通，再谈 v1.b。
- **多方案对齐**：MolSeek-OCR 的 collator 与 StarVector 的训练范式各出一版思路，合成一套只针对 Unlimited-SVG 的写法。
- **多形态对齐**：CLI 的 `train_lora.py --smoke` 与 Modal 的 `forward_smoke` 是同一份代码的两种入口——标准写成入口无关的形式，任一入口跑出的结果都按同一套判据读；注册宣判以 Modal 链为准（prereg inference_criteria），CLI 只作本地调试，不参与宣判。

---

## 二、我亲手改的那一处

> **这一节是整个技能的核心。填不出来，定标就没开始。**
> 当前状态：v1.a 的代码已由 AI 按 research 的取舍写好，**等 Sato 跑完冒烟、看过日志后亲改**。
> 亲改时把改动按下面格子编号追加（亲改 1、亲改 2……），旧格子永不删改。
> 亲改只针对下一版（v1.b/v1.c）的标准；v1.a 的 7 条约束一经 h001 预注册冻结即不再改动，改动即新开一版。

**标准原件**：本文件夹里的 `____________`（写下亲改过的那份文件名 + 日期）。
之后每次亲改，照下面的格子**编号追加**（亲改 2、亲改 3……），旧格子永不删改。

### 改前

```
（原样贴过来）
```

### 改后

```
（你改成什么样）
```

### 从这次修改里抽出来的那条原则

> （从这次修改里抽一条以后能复用的原则；只改不抽，下一次还得再改一遍。）

**示范**：「帮我改写为这种风格。时间线更清晰，避免读者读起来累。
**通过这个修改你也可以看出我的另一个写作原则：倾向分更小的段。**」

> 这一处「改前/改后」，同时就是负例三形态里的**数据**——
> 第二版起，把它随标准一起喂回去。

---

## 三、合——被攻击之后，还剩什么

做法：让**不同谱系**的模型一起挑毛病 → **摧毁之后，再问一遍「现在还成立的是什么」**。

### 被攻击后仍然成立的

1. forward() 的契约来自模型源码本身（modeling_unlimitedsvg.py:540-602），不是推测——Trainer 式 labels 训练在代码层面是通的，冒烟只是实测确认。
2. 只借模式自己写：collator 与 LoRA 接线照 MolSeek-OCR 的模式，forward 部分按 Unlimited-SVG 自己写——模型类不同，照抄是错的。
3. 判据是 §一的 7 条硬约束（loss 下降是其中第 1 条）。别的（速度、成本、显存）都是顺带记的，不混进通过条件。

### 被攻击掉的（记下来，免得下次又捡回去）

1. “LLaMA-Factory / ms-swift 能直接接 Unlimited-SVG”——已证伪，见 research 001。
2. “pixel_values 是图像入口”——错。入口是 images / images_seq_mask / images_spatial_crop 三件套。
3. “vision encoder 可以一起训”——错。forward() 里 vision 在 torch.no_grad() 下跑，训不了；显式冻结只是双保险。

---

## 四、放行

新开一个空会话，只喂三样：**标准原件**（第二节写下的那份文件）、本文件、`negatives.md`，
让它出一版，然后看两件事：

- [ ] `check.sh` 跑得过吗（负面模式全未触发）
- [ ] `verify_smoke.py` 7 条约束全过吗
- 你看着它，**还想改吗**（提醒，不进 verdict）

想改——把这次改动补回第二节，再跑一遍。
**跑不过、或者还想大改，说明标准还没定完。**

放行之后，规矩就变了：**标准从此先于产出**——第二版起，生成前先读本文件，
生成后跑 `check.sh`，把判好坏降级成判对错；发现标准本身错了，就改标准，
**标准随产出一起演化**。

标准立住了，交给 `aias-meta-evolve`——**放量之后，它还守得住这个标准吗。**

---

## 人手为界

本文件第二节里的「改后」，以及据它产出的第一版作品，**是原件**。
之后所有生成的新版，**不许盲覆盖它**——那几处改动就是标准本身。
