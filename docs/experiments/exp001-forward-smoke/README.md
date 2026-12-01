# exp001 · forward() 冒烟：Unlimited-SVG 能不能接 Trainer 式训练

> 2026-12-01。状态：**探索性已跑完（SMOKE_PASS），注册版待冻结后重跑**。

## 假设

Unlimited-SVG 的 `UnlimitedSVGForCausalLM.forward()` 能接受 Trainer 式的
`(input_ids, attention_mask, labels, images, images_seq_mask, images_spatial_crop)`
batch，并在恰好 10 步中给出有限且下降的 loss。

依据（源码，不是推测）：`resources/Unlimited-SVG/modeling_unlimitedsvg.py:540-602`
forward 接受 labels 并算 shifted-CE loss；`:372-515` 定义了图像三件套；
`:703-960` 的 infer() 给了 prompt 与图像预处理配方。research 001 的取舍是
“只借模式自己写”，collator 按此配方自己实现，LoRA 接线借 MolSeek-OCR 的模式。

## 做法

1. Sato 在自己机器上：下载 CAD-VGDrawing，解压到 `data/cadvg/svg_raw/`；
   跑 `python scripts/prepare_data.py --split pilot --n 5000 --view FrontTopRight`
   生成 `data/cadvg/pilot.jsonl`；把数据传到 Modal Volume。
2. Sato 在自己机器上（已 `modal setup`）：`modal run modal/app.py::forward_smoke`
   —— L4、10 步、8 个样本、r=16，约 8 分钟，约 $0.16（探索性跑实测 464 秒、$0.1612）。
3. 看 verdict 行与 `verify_smoke.py` 输出：注册版须 SMOKE_PASS + VERIFY_PASS 7/7 + `check.sh` 绿，三者全过才算过；另须宣判时人工核对报告的 config_sha256/model_revision/code_sha256 与冻结 commit 一致（见 prereg limitations）；探索性跑的结果只作参考，不开 v1.b。

## 结论

**探索性跑完了：SMOKE_PASS（2026-12-01 19:16 CST）。这不是注册宣判。**

- loss：3.7585 → 3.2809 → 2.7908 → 2.5642 → 2.4253 → 2.3228 → 2.2438 →
  2.1756 → 2.1267 → 2.0953，10 步单调下降，全程有限；L4，train 464 s
  （train_runtime 396 s，0.202 samples/s）；est_cost $0.1612；vision
  trainable params: 0；truncated 10/80（12.5% 的 micro-batch 在 max_seq_len
  3072 处被截断——pilot 同样会有这个比例）。
- 日志：`runs/r001-pilot-smoke/smoke-exploratory-20261201.log`（本机，不进仓）；
  报告与 adapter 在 Modal Volume `unlimited-svg-cad` 的 `runs/pilot/` 下。
- **诚实限定**：这次跑的是冻结前的旧代码（PC 上 18:02 的版本 + 现场修的 7 处），
  报告是旧格式（无 batch_keys、实测 token 数、labels 位置等审计字段），
  verify_smoke.py 没跑过、也跑不过这份报告。loss 序列本身是 forward()
  能接 Trainer 的探索性证据（非注册宣判），但按冻结后的 7 条约束机验，这次结果不算数。
  注册版须用合并后的代码（见下）重跑。
- **成本实测（最重要的一条）**：4.95 s/sample，不是预估的 0.50——慢了约 10 倍。
  `docs/MODAL_EVAL.md` 与 `scripts/estimate_cost.py` 已按实测改：pilot 5k
  ~$8.55，20k ~$34（超 $30/月），全量 157k ~$270。Month 1/2 原计划（第二月
  全量）已作废，见 MODAL_EVAL.md 的修订版；全量预算怎么定，等 Sato 拍板。
- **尝试记录**：数据上传 Volume 约 15 分钟（pilot.jsonl + 5000 PNG，365 MB）；
  冒烟连败 6 次才过，每次根因不同（见下）。L4 排队等过一次约 14 分钟。

## 现场修的 7 处（已合并回本机，见下）

1. Modal 1.6.4 删了 `modal.gpu.*`——gpu 改纯字符串 `"L4"`（4 处装饰器 + `_gpu()`）。
2. `trl==0.19.0` 与 `transformers==4.46.3` 冲突（trl 要 >=4.51），且无脚本 import
   trl/datasets——requirements.txt 删了这两行。
3. Modal 1.x `modal run` 只传 app.py——image 加 `add_local_dir(".", remote_path="/root")`
   挂载项目树（data/runs/resources/.git 等忽略；runs 不忽略，因 check.sh 在里面）。
4. Baidu 的 safetensors 缺 `__metadata__`——transformers<=4.47 在 load_state_dict
   崩；改 snapshot_download + safetensors 直接读 state dict 再传 from_pretrained
   （官方 infer_hf.py 同样会崩，是模型文件缺陷）。
5. `SmokeCallback` 未继承 `TrainerCallback`——`on_init_end` 报错；改继承 + import
   移到模块顶。
6. collator 的 ori 视图是 3D——SAM PatchEmbed 后 permute 失败；加 `.unsqueeze(0)`。
7. checkpoint 死锁：不开 `enable_input_require_grads()` 则 loss 无 grad_fn；开了则
   forward() 的 in-place `masked_scatter_` 作用于 grad 叶节点非法；不开 checkpoint
   则 L4 OOM（18.26 GiB）。解法：checkpointing 开 + `enable_input_require_grads()`，
   并在 train_lora.py 里运行时 patch 缓存的 modeling_unlimitedsvg.py（vision 循环
   前 clone 一次 inputs_embeds，数值不变，幂等，锚点移动即报错）。

合并方式：本机文件为准，PC 的 4 处（1/3/4/5/6/7 对应 train_lora.py 与 modal/app.py
的改动）合进来；本机的第二轮修复（审计字段、vision 排除、--output-dir、verify 链、
/data 产物路径）保留。requirements.txt 与 configs/lora_pilot_modal.yaml（新建，
data/output 指 /data）按 PC 版取；lora_pilot_modal.yaml 里那条说 checkpointing OFF
的旧 NOTE 已按实际（ON + clone patch）重写。

## check.sh 误报（已修）

探索性日志里 check.sh 退 1：唯一的 `Traceback` 是 Modal 成功退出时的
`raise SystemExit(0)` 传播路径（终行 `SystemExit: 0`），不是错误。
check.sh 现豁免「块终行全为 SystemExit: 0」的 Traceback（negatives.md 的
Traceback 条目已注明）；实测：探索性日志 exit 0，合成的真 TypeError
Traceback 与混合日志均 exit 1。

## 准备中的修正（2026-12-01 ~16:55，未跑先记）

`prepare_data.py` 原先假设 `svg_raw/<id>/<View>.svg`，但实测 zip 是分片布局
`svg_raw/<shard>/<id>/<id>_<View>.svg`（如 `svg_raw/0000/00000007/00000007_FrontTopRight.svg`）。
旧写法会对每个分片记 missing_view，产出空的 pilot.jsonl。已改成
`rglob(f"*_{view}.svg")`，并用 zip 里 1 个真实模型验证过：written=1，
PNG 2048×2048 RGB，JSONL 字段正确。修好的文件还在我这边，同步到 PC +
在 PC 上装 cairosvg 这两步要等前台会话再做（后台准备会话连不上 PC）。

## 改变了哪一个取舍

- 若注册版 PASS：train_lora.py 的写法取舍定型——forward 闸门关闭，v1.b（pilot 5k，500 步）
  可以开工；`docs/MODAL_EVAL.md` 的 sec/sample 估计换成实测值。探索性 PASS 不开 v1.b。
- 若 FAIL：按日志里的失败模式分流——TypeError/shape 问题改 collator；
  loss 不下降改 lr 与掩码；OOM 改 batch/seq。（这些改动都属新版本——新 prereg、重评审、重冻结；本次注册验证即判 failure，不重试、不原地改码重跑。）**重跑规则**（与 prereg stopping_rule 一致，2026-12-01 收窄为单次尝试）：
  注册验证只有一次尝试（attempt-01），不重试——任何原因的中断都不重跑，该次即按
  三档宣判；attempt-01 的三份产物（smoke.log、smoke_report.json、adapter/）一一对应；
  基础设施中断记 uncertain，代码缺陷/loss 不降记 failure，verify 辅助约束未过记
  uncertain（修代码或重跑须开新版本）；探索性跑的重跑不受此限，但每次尝试都登记；
  换 GPU（L4→A100）属换仪器：注册跑内不许换，换了须开新版本重冻；探索性跑换 GPU
  须登记并说明成本变化；所有尝试的日志都保留。
