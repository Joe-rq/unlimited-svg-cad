---
status: supported
---

# h001 · pilot 5k 10 步冒烟：Unlimited-SVG forward() 能不能接 Trainer

## 假设

Unlimited-SVG 的 `UnlimitedSVGForCausalLM.forward()` 能接受 Trainer 式的
`(input_ids, attention_mask, labels, images, images_seq_mask, images_spatial_crop)`
batch，并在恰好 10 步中给出有限且下降的 loss。
（被测 forward 含一处数值等价的 clone patch，见 prereg instrument.have；
补丁只改 autograd 合法性，不改数学。）

依据（源码，不是推测）：`resources/Unlimited-SVG/modeling_unlimitedsvg.py:540-602`
forward 接受 labels 并算 shifted-CE loss；`:372-515` 定义图像三件套；
`:703-960` 的 infer() 给了 prompt 与图像预处理配方。

## 对立解释

1. **labels 不在训练路径上**：forward() 的 labels 参数只在推理路径被处理，Trainer 调 forward 时 loss 计算走另一条路，读到的 CE loss 实际不生效。
2. **batch 拼不对**：图像三件套在 collator 拼 batch 时对不齐（images_seq_mask 与 input_ids 长度不一致），第一步就报 shape / TypeError。
3. **下降是假象**：8 样本 10 步的下降只是小样本 + 学习率硬压出来的噪声，换一批样本或降 lr 就消失，说明不了接线正确。

## 判别预测

- 本假设成立：10 步 loss 有限且下降，`verify_smoke.py` 7 条约束全过且 `check.sh` 绿。
- 对立解释 1 成立：loss 为常数 / NaN，或报 labels 相关错误。
- 对立解释 2 成立：第一步即 shape / TypeError 中断。
- 对立解释 3 成立：换 8 个新样本或降 lr 后下降消失。

分开三者的观测量：loss 序列 + `verify_smoke.py` 与 `check.sh` 的退出码 +（若通过）换样本复核。复核失败时，研究记录须明文写出对结论的限定（对立解释 3 未被排除），不得只报 PASS；复核通过不提升结论强度（单一样本集的未发现反例）。若多条对立解释同时成立，以日志中先出现的失败点定性，并在研究记录中并列记入。

## 三档判据

见 `prereg.md` 的 `verdict_rules`（成功 / 失败 / 不确定）。冻结前以 prereg 为准。

## 边界

- 只验 forward 接线（standard.md v1.a），不验 pilot 5k 训练效果（那是 h002）。
- 只验 L4 单卡、单视图 FrontTopRight、8 样本。
- 判据的出处与版本见 `runs/r001-pilot-smoke/standard.md`；研究记录见 `studies/s001-`（冒烟跑完后补）。
