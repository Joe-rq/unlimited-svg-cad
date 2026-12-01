# s001 · 注册重跑（单次尝试）

- 研究：h001 pilot-smoke（prereg 20261201-pilot-smoke，冻结 commit d507706，receipt 6716876）
- 时间：2026-12-01 23:04–23:55 CST（L4 排队约 16 分钟，训练 466 秒）
- 尝试：attempt-01（唯一一次，不重试）
- 产物：`runs/r001-pilot-smoke/attempt-01/`（smoke.log、smoke_report.json、verify.log、check.log、adapter/）

## 做法

1. 跑前核对（PC）：modal/app.py 6a440a58…、train_lora.py 6644a732…、prereg.md 2518ad9d…（= receipt file_sha256），三项全符才跑。
2. PC 上 `~/.venvs/modal/bin/modal run modal/app.py::forward_smoke`（Modal CLI 1.6.4）。容器打印的挂载代码哈希与冻结值一致，attempt-01 在 Volume 上创建。
3. 跑完从 Volume 下载 attempt-01 全部产物到本机（adapter_model.safetensors 310,662,536 B，sha256 9e97f973…，与 PC 侧拷贝一致）。
4. 宣判按冻结的映射表（train × verify × check + 哈希核对），人工对照三份产物定档。

## 结果

**loss（恰好 10 步，全有限，严格单调下降）：**
3.7585 → 3.2814 → 2.7946 → 2.5691 → 2.4279 → 2.3286 → 2.2462 → 2.1788 → 2.1318 → **2.0992**。
GPU NVIDIA L4，466 秒（train_runtime 397.19 秒，0.201 samples/s），预估 $0.162。截断 10 个样本（与探索性跑的 12.5% 一致）。

**verify_smoke.py：VERIFY_PASS 7/7**——① 恰好 10 步、8 样本、r=16、末步<首步；② 10 条 step 行与报告一致；③ batch 键恰为 6 个且无 pixel_values；④ 每图 1057 图像 token、crop [[1,1]]、seq_mask 对齐；⑤ labels 只在 target 段（414/1474，首个非 -100 在 prompt_len=1060 处）；⑥ adapter 已保存且 peft_type=LORA；⑦ 全程 L4、vision trainable params=0。

**check.sh：通过**，16 条护栏全部未触发。

**哈希核对（success 的必要条件，全部一致）：** code_sha256 6 项（train_lora.py 6644a732、verify_smoke.py 04ea2866、app.py 6a440a58、check.sh b9bc5c31、standard.md 472fb639、negatives.md 9561e194）均与 `git show d507706:<path>` 的前 16 位一致；config_sha256 c2810251 与冻结的 lora_pilot_modal.yaml 一致；model_revision b6398465… = 钉死的 revision；data_sha256 6fdc99bf83dd88f7 = 冻结的 pilot.jsonl；patched_model_sha256 47f95a8857c15a73 = 第七轮算出的期望值；sample_images 为预期的 8 张图。

## 宣判（判据原文 → 实测值 → 命中/不命中）

- success 档「train SMOKE_PASS + verify 7/7 + check 绿 + 哈希核对一致」→ 实测三项全绿、哈希全一致 → **命中**。
- failure 档（loss 不降 / 核心契约被证伪 / 代码缺陷）→ 无 → 不命中。
- uncertain 档（基础设施中断 / 证据不一致 / 哈希不一致）→ 无 → 不命中。

** verdict：success。**

## 限定与说明

- 本次运行中途（15:29 UTC）运行时重启导致 SSH 断开，modal 客户端的 exit 码未观测到；主机侧的运行日志（registered-attempt-01.log）截断于断开处。两者不影响宣判：宣判依据 Volume 上的产物（verify.log、check.log 已写完并提交），完整链路 demonstrably 完成；客户端 exit 码不是映射表的输入。
- 本结论只支持 forward() 契约与训练回路接线（loss 能跑、能下降、7 条约束全过）。图像因果（loss 下降是否来自图像内容）不在 h001 范围内，属 h002。
- 探索性跑（旧代码，SMOKE_PASS，loss 3.7585→2.0953）与本次结果一致，但不属于本次宣判的证据。

## 改变了哪一个取舍

- forward 闸门关闭：train_lora.py 的写法取舍定型，v1.b（pilot 5k，500 步）可以开工；`docs/MODAL_EVAL.md` 的 sec/sample 估计换成实测值（4.95 s/sample，pilot 5k 约 $8.55）。
- h001 结论：supported。下一步是 h002（pilot 5k 的评测度量与阈值，issue #4）。
