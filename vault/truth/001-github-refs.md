# 真相源 · GitHub 参考项目取舍（2026-12-01）

结论来自 `docs/research/001_github-refs/`，句句带出处。

## 已确认

- MolSeek-OCR（HaCTang/MolSeek-OCR，MIT）有一套跑通过的 DeepSeek-OCR-2 LoRA SFT 管线：`resources/MolSeek-OCR/lora_sft.py:507-515`（LoraConfig + get_peft_model）、`resources/MolSeek-OCR/DeepSeek_OCR_2.py:416-436`（collator 建 labels，-100 掩图像 token 与 prompt）、`resources/MolSeek-OCR/lora_sft_config.yaml:152-181`（r=64、lr 2e-4、bs 4×8、target q/k/v/o/gate/up_proj）。
- 它不能直接套 Unlimited-SVG：模型类是 DeepSeek-OCR-2，Unlimited-SVG 是 `UnlimitedSVGForCausalLM`；图像口径也不同（768/crop vs 2048/no-crop）。
- Drawing2CAD（lllssc/Drawing2CAD，MIT）是 CAD-VGDrawing 的来源：README 讲清四视图、预处理与 CairoSVG 转 PNG，另有 STEP2SVG-Pipeline 可自己渲染。
- star-vector（joanrod/star-vector，Apache 2.0）有完整 SVG 训练与评测：Deepspeed/FSDP 训练脚本、`starvector/metrics/`（SSIM、LPIPS、CLIP、DINO、FID、L2），且明言像素度量抓不住矢量图特质。
- LLaMA-Factory 的支持列表里没有 DeepSeek-OCR（只有 DeepSeek LLM/R1）；ms-swift PR #6238 加了 DeepSeek-OCR 支持，但未核实是否已合并。
- 全网没有任何一家写过 Unlimited-SVG 的训练代码；百度自己也只放了推理代码（`resources/Unlimited-SVG/` 只有 infer_hf.py、infer_vllm.py）。

## 取舍

- 选：MolSeek-OCR（改造）+ Drawing2CAD + star-vector；备选 Finetune-Qwen2.5-VL（只借配置形态）。
- 舍：框架直接接入、直接套用的训练代码、扩散式 text-to-SVG 路线。
- 待拍板：三条已于 2026-12-01 由 Sato 拍板——① 只借模式自己写；② STEP2SVG 第二阶段再说；③ 搜到这儿停。
- 待补缺口：pilot 10 步冒烟（`docs/experiments/exp001-forward-smoke/`）还没跑。
