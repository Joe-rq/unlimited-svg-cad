# 负例护栏 · pilot 5k 10 步冒烟：验 Unlimited-SVG forward() 接 Trainer

> 2026-12-01。**正例给人看；能被机器判的负例，交给脚本查。**
> 判不了「像不像好东西」，判得了「有没有出现这几十条」——**把判好坏降级成判对错。**

## 规矩

1. **至少三倍**：负例不少于正例的三倍，并且生成的时候就保持这个比例。
2. **每一条都要落成三种形态之一**，让反例成为系统的一部分，不是评审时的一堆意见：
   **数据**（改前/改后对，在 `standard.md` 第二节）· **Skill**（checklist——机器查不了、
   人每次要核对的，进 CHECKLIST 段）· **脚本**（闸——能被机器找到的，进 PATTERNS 段）。
3. PATTERNS 段会被 `check.sh` 直接编译成检查；CHECKLIST 段会被它打印成人工核对清单。

---

## 一、事后：从废稿里抽

> 手上有两版不满意的稿子，先问：**它们共同的毛病是什么？**

| 从哪一版废稿抽的 | 毛病是什么 | 抽成的规矩 |
|---|---|---|
| train_lora.py 脚手架版（2026-12-01） | 只加载模型、不跑步数，forward() 闸门写在注释里当“待办”，等于没验 | 闸门不许只写在注释里——必须是一段能跑、能失败的代码 |
| research 001 之前的假设 | 以为 pixel_values 是图像入口、以为 LLaMA-Factory 能直接接 | 所有“以为”都要回源码核对一行出处，写不出文件:行号的不算依据 |

## 二、事前：逆向想象（红军测试）

> 「我想怎样**快速地毁掉**这个东西？」

1. 把 labels 的 -100 掩码写反：prompt 被训练、target 被掩掉——loss 照样下降，但模型学的是复读 prompt。
2. 图像 token 数算错：1057 写成 1024，images_seq_mask 与 input_ids 错位——masked_scatter 把图像特征撒到文字位置上。
3. 偷偷把 vision encoder 解冻：forward() 里它在 no_grad 下跑，解冻了也没梯度，白白多一份显存与困惑。
4. 用 T4 跑冒烟：16GB 装不下 6.67GB 权重 + 激活，OOM 在第一步。
5. 冒烟过了就直接开全量：500 步没 checkpoint，Modal 被抢占后从头再来。
6. loss 只看最后一步：前 9 步全是 NaN、最后一步偶然有限，verdict 却印 SMOKE_PASS。
7. 数据没下载就开跑：data/cadvg/pilot.jsonl 不存在，脚本报 FileNotFoundError，却被当成“模型问题”去调三天。

---

## 三、脚本（闸）：编译成检查

下面这一段会被 `check.sh` 读走。**格式：一行一条，`模式<TAB>说明`**（中间必须是
TAB，不是空格）。模式一律按扩展正则（`grep -E`）解释。

```PATTERNS
SMOKE_FAIL	冒烟脚本自己判了失败
Traceback	Python 异常（check.sh 除外：块终行全为 SystemExit: 0 或基础设施异常时不计，见 check.sh）
TypeError	forward 签名不对或 batch 键不对
RuntimeError: .*(shape|size mismatch|dimension)	shape/dimension 不匹配的运行时错误（不含 CUDA OOM，见 OutOfMemoryError 行）
OutOfMemoryError|CUDA out of memory	显存爆了
loss (nan|inf)	loss 不是有限数
pixel_values	传错了图像入口键
Killed	进程被 OOM killer 杀掉
FileNotFoundError|No such file or directory	数据或权重文件缺失
ConnectionError|ReadTimeout|\b429\b	权重/数据下载失败或被限流（\b429\b 只匹配独立的 429，不匹配 loss 值里的 2.4291）
CUDA error	CUDA 层错误
ADAPTER_NOT_SAVED	adapter 没存下来
vision trainable params: [1-9]	vision encoder 被误训
T4	用了不该用的 GPU
full fine-tuning|full_ft	全量微调混进来了
No space left on device|Disk quota exceeded	Volume/磁盘满了
```

## 四、Skill（checklist）：机器查不了的

```CHECKLIST
loss 是不是大致单调下降，而不是抖动后偶然回落（提醒，不进 verdict；verdict 只认 SMOKE_PASS 的末步<首步）
图像 token 数是不是 1057，images_spatial_crop 是不是 [[1,1]]
labels 是不是只在 target 段非 -100
adapter 目录里是不是真的有 adapter_model.safetensors
成本记录里的 GPU 是不是 L4、耗时与预估价对不对得上
```

---

## 五、盘点

| | 条数 |
|---|---|
| 正例（`standard.md` 里的硬约束） | 7 |
| 负例·脚本（PATTERNS） | 16 |
| 负例·Skill（CHECKLIST） | 5 |
| 负例·数据（`standard.md` 第二节的亲改格子） | 0（亲改格子是 Sato 跑完冒烟后补的数据条目，不计入当前比例；当前 16+5+0=21，21 ÷ 7 = 3.0 已达标） |
| **负例合计 ÷ 正例** | **目前 21 ÷ 7 = 3.0** |

**别为了凑倍数硬写。** 凑出来的负例查不出东西，只会让脚本变吵。
比值不够，说明你对「什么是坏」还想得不够多——回第一节，再翻两版废稿。
