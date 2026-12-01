# 两类发现 · 选哪些 GitHub 项目作为 Unlimited-SVG CAD LoRA 训练的参考

> 2026-12-01。读完两类来源，落成两类发现：**它们做到的** 与 **它们没做的**。

## 一、它们做到的

| # | 不可妥协的那条 | 状态 | 差距是什么 | 修起来要什么 | 分级 |
|---|---|---|---|---|---|
| 1 | 有可复用的 VLM LoRA SFT 训练管线 | 部分（缺“同构”） | MolSeek-OCR 有一整套跑通过的管线：`lora_sft.py:507-515` LoraConfig + get_peft_model、`DeepSeek_OCR_2.py:416-436` collator 建 labels（-100 掩图像 token 与 prompt）、`lora_sft_config.yaml:152-181`（r=64、lr 2e-4、bs 4×8、target q/k/v/o/gate/up_proj、grad checkpointing、flash-attn-2）；但它是 DeepSeek-OCR-2 的管线，不是 Unlimited-SVG 的 | 按 Unlimited-SVG 的 modeling 类重写 runtime patch 与 forward 接线，collator 模式照搬 | P0 |
| 2 | 训练写法针对 DeepSeek-OCR 系 | 部分（缺“同模型”） | MolSeek-OCR 针对 DeepSeek-OCR-2；ms-swift PR #6238 给 ms-swift 加了 DeepSeek-OCR 支持（未核实是否已合并）；LLaMA-Factory 支持列表里没有 DeepSeek-OCR，只有 DeepSeek LLM/R1 | Unlimited-SVG 的 `modeling_unlimitedsvg.UnlimitedSVGForCausalLM` 仍需自己验 forward()，没有任何一家写过它的训练代码 | P0 |
| 3 | 有 SVG/工程图方向的评测办法 | 部分（缺“工程图专用”） | star-vector 有 SVG-Bench 与一整套度量（`starvector/metrics/`：SSIM、LPIPS、CLIP、DINO、FID、L2、token 长度），且明言像素度量（MSE）抓不住矢量图的特质；但它是通用图标/图表方向，没有工程图几何精度（线宽、平行、尺寸）度量 | 在其度量清单上加工程图专用项（渲染后几何比对），或只借清单不抄实现 | P1 |

## 候选之间

| 不可妥协的那条 | MolSeek-OCR | Drawing2CAD | star-vector | Finetune-Qwen2.5-VL | LLaMA-Factory |
|---|---|---|---|---|---|
| 1 训练管线 | 部分 + `lora_sft.py:507` | 没有（它是 seq2seq CAD 生成，不是 VLM SFT） | 部分 + `starvector/train/train.py`（Deepspeed/FSDP） | 部分（LLaMA-Factory 包装，Qwen2.5-VL 专用） | 没有（不支持 DeepSeek-OCR） |
| 2 针对 DeepSeek-OCR 系 | 部分（OCR-2，不是 Unlimited-SVG） | 没有 | 没有 | 没有 | 没有 |
| 3 SVG 评测办法 | 没有（它评的是 SMILES 准确率，`calc_accuracy.py`） | 没有 | 部分 + `metrics/` | 没有 | 没有 |

## 二、它们没做的

| 找过什么 | 结论 | 是哪一种 |
|---|---|---|
| 针对 Unlimited-SVG 的训练代码 | **无人涉足**：全网（GitHub 搜 Unlimited-SVG 26 个结果）没有任何一家写过它的 SFT/LoRA，百度自己也只放了推理代码 | 没顾上做——模型 2026-12-01 才发布，窗口期刚开 |
| 带尺寸标注/文字的真实机加工图纸训练数据 | **无人涉足**：CAD-VGDrawing 只有几何；Drawing2CAD 另有 STEP2SVG-Pipeline（`lllssc/STEP2SVG-Pipeline`）可自己渲染，但没人发布过带标注的版本 | 没顾上做——是机会，也是本项目第二阶段的事 |
| 2048 尺寸、无裁剪（no-crop）的 VLM SFT 实例 | **无人涉足**：MolSeek 用 768/crop，StarVector 未注明同等口径 | 做不到？不，是没人试过——pilot 要自己测显存与 seq len |
| 工程图几何精度度量 | **无人涉足** | 没顾上做——可从 star-vector 的度量清单上长出来 |

### 该不该自己跑一个

| 判据 | 结论 |
|---|---|
| 搜一下就有答案 | 不用跑——管线模式与评测清单都已查到 |
| 别人做过，只是我没找到 | 先去找——已找过 6 个方向，见 sources.md |
| **这道难题多年没解决** | 不适用——forward() 闸门不是多年难题，是没人试过 |
| 输出清楚，却不知道拿什么喂它 | **跑它**——pilot 10 步冒烟：`docs/experiments/exp001-forward-smoke/`，假设是“Unlimited-SVG 的 forward() 能接 Trainer 式 labels 训练”，做法是照 MolSeek-OCR 的 collator 模式写最小训练步，结论改变 train_lora.py 的写法取舍 |

---

**下一步**：把这张表压成一次取舍，落 `decision.md`。
