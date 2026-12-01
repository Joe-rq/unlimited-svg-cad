---
prereg_id: 20261201-pilot-smoke
hypothesis: "Unlimited-SVG 的 UnlimitedSVGForCausalLM.forward()（经数值等价的 clone patch 适配 checkpointing 后，见 instrument.have）能接受 Trainer 式的 (input_ids, attention_mask, labels, images, images_seq_mask, images_spatial_crop) batch，并在恰好 10 步中给出有限且下降的 loss（有向：末步 loss < 首步 loss）"
foreknowledge:
  human: 7   # 探索性冒烟已跑完（2026-12-01 19:16 CST，SMOKE_PASS，loss 3.7585→2.0953），结果已披露，故由 6 改为 7
  ai: 7            # ⭐ 默认 7；用了 cutoff 才可下调
  cutoff: ""           # ai < 7 时必填
  note: "未用时间切分。本验证的'数据'是模型源码与已生成的 pilot 数据，不是文献语料——时间切分挡的是检索泄漏，这里无检索环节，不适用。AI 已读过 Unlimited-SVG modeling 源码（forward 契约）与 pilot 数据准备日志（5000/5000，dropped 29）。探索性冒烟 2026-12-01 19:16 跑完 SMOKE_PASS（loss 3.7585→2.0953），human 已按 limitations 改为 7。"
design: "单臂冒烟：Modal L4 上跑 train_lora.py --smoke，10 步、8 个样本、LoRA r=16、冻结 vision encoder。已跑完的那次冒烟（2026-12-01 19:16，SMOKE_PASS）为探索性（未注册），不进入三档宣判；注册验证为冻结后的一次全新重跑。注册跑由 modal/app.py::forward_smoke 执行：训 10 步 → 写 Volume（/data/runs/r001-pilot-smoke/）→ 依次跑 verify_smoke.py 与 check.sh，三者全过才算过。注册跑唯一入口为 forward_smoke()（无参数；10 步、8 样本、configs/lora_pilot_modal.yaml、r=16 均已写死在函数与 config 里）；任何改参的跑都是探索性。verify_smoke.py 核对报告里的 steps/samples/lora_r 与冻结值（10/8/16）；config 哈希与模型 revision 记在报告的 code_sha256/model_revision 里，宣判时与冻结 commit 核对。collator 对每 batch 断言图像 token 数/seq_mask 对齐/labels 位置（见 train_lora.py），违规即报错停跑；报告只记首批审计"
instrument:
  needs: "Modal L4 GPU；pilot 数据（data/cadvg/pilot.jsonl 5000 行 + images/ 5000 张 2048×2048 PNG）；train_lora.py --smoke 与 modal/app.py::forward_smoke"
  have: "L4 可用（Modal $30/月额度内，冒烟约 $0.16，探索性跑实测 $0.1612）；pilot 数据已就绪（2026-12-01 17:46 写完 5000/5000，dropped 29 已补）；forward() 契约已从源码读出（modeling_unlimitedsvg.py:540-602）。现有无缺口——本假设测的是代码契约，不是统计效应，8 样本已够判定；判据执行工具已补齐：verify_smoke.py（7 条约束机器核验）+ check.sh（负面模式）+ SMOKE_PASS（恰好 10 步）。模型 revision（冻结时 main 的 HEAD）：b639846504cd82058351bd2db65da17c4a848b6c（2026-12-01 查 HF API），已钉死在 configs/lora_pilot_modal.yaml 的 base_model_revision 里，snapshot_download 与 tokenizer 均按该 revision 取；报告的 model_revision 在宣判时与冻结值核对，不一致记 uncertain（仪器变了，非证伪——与 limitations 的冻结清单一致）。数据身份：pilot.jsonl（5000 行）冻结时 sha256 为 6fdc99bf83dd88f7143b5bebabc817ef1b89a852db928b10a6ba6f0eecf280da（2026-12-01 在 PC 上实测），报告的 data_sha256 取其前 16 位（6fdc99bf83dd88f7）；宣判时核对，不一致记 uncertain。被测 forward 含一处数值等价的运行时 patch：train_lora.py 在加载前向缓存的 modeling_unlimitedsvg.py 插入 `inputs_embeds = inputs_embeds.clone()`（锚点 `for image, crop_shape in zip(images, images_spatial_crop):` 之前），只为让 checkpointing 的 in-place masked_scatter_ 合法——clone 是恒等操作，数值不变、数学不变；补丁后文件哈希记在报告的 patched_model_sha256 里。宣判的是 patch 后的 forward——因补丁数值等价，通过即证上游 forward 的契约；若锚点移动导致 patch 失败（AssertionError），按 failure 档处理"
  swappable: "换得了——L4 若 OOM 可换 A100-40GB（同代码路径，费用更高），但属换仪器：注册跑内不许换，换了须开新版本（新 prereg、重评审、重冻结）；本地三台机器无 CUDA，换不了本地"
variables:
  manipulated: ["执行 Trainer 式 LoRA 训练（10 步，含 images 三件套的 batch）；单臂，无对照臂"]
  measured: ["每步 train loss（step N loss <float>）", "verify_smoke.py 7 条约束是否全过 + check.sh 负面模式是否触发"]
sample_size: 8
sample_size_rationale: "冒烟定额：standard.md v1.a 写死 8 样本 / 10 步——这是一次契约检查（forward 接不接 Trainer），不是效应量估计，不做功效计算"
stopping_rule: "不适用：固定 10 步一次性跑完，没有可停的收集过程；跑满 10 步即停，不中途加步。重跑规则（2026-12-01 收窄为单次尝试，与 exp001 README 一致）：注册验证只有一次尝试（attempt-01），不重试——任何原因的中断（基础设施 OOM/超时/抢占/Modal 故障，或代码缺陷、loss 不降）都不重跑，该次即按 verdict_rules 与宣判映射三档宣判；上限由 forward_smoke() 强制执行（已有 attempt-01 时第 2 次调用直接退出，不跑）。基础设施中断记 uncertain（非证伪），代码缺陷/loss 不降记 failure，loss 序列有效但 verify 辅助约束未过记 uncertain；修代码或重跑须开新版本（新 prereg、重评审、重冻结）；尝试登记在研究记录里，日志全部保留"
blinding: "不适用：无人工施测与人工评分，判据为机器检查（SMOKE_PASS + verify_smoke.py + check.sh）；分析脚本（train_lora.py、verify_smoke.py、check.sh）均写于开跑之前，不存在事后补写分析的空间"
models: "HF Trainer（训练循环与优化器）；损失为 modeling_unlimitedsvg.py 的 shifted-CE（labels 段）；collator 按 :372-515 的图像三件套构造 batch"
inference_criteria: "末步 loss < 首步 loss 且 10 步 loss 全程有限（train_lora.py SMOKE_PASS，要求恰好 10 步）；scripts/verify_smoke.py 7 条约束全过（exit 0）；check.sh 负面模式全未触发（exit 0）；单次判定，不做多重比较。verify 1/3/4/5 属核心契约约束（失败即 failure），verify 2/6/7 属辅助约束（失败即 uncertain），见 verdict_rules 与宣判映射"
exclusions: "数据准备期 29 个渲染失败模型已在 prepare_data.py 阶段剔除并补足（prepare_pilot.log: written=5000 dropped=29）；训练阶段无额外排除"
missing_data: "不适用：8 个样本全部来自已写好的 pilot.jsonl，任一样本缺失即报错停跑，不存在可处理的缺失模式。pilot.jsonl 不足 8 行时 train_lora.py 在训练前报错停跑（SMOKE_FAIL），该次记 uncertain（数据未就绪，非证伪）"
exploratory: ["smoke_report.json 的 sec/sample、耗时与 est_cost（供 docs/MODAL_EVAL.md 更新实测值，不进结论）", "探索性冒烟的 loss 序列（冻结前跑完的那次，仅作参考，不进结论）", "若注册版 PASS，换 8 个新样本（pilot.jsonl 的第 9–16 行，固定顺序，不挑）跑同一 10 步冒烟（探索性）。复核通过不提升结论强度（单一样本集的未发现反例）；复核失败时研究记录须明文写出对结论的限定（对立解释 3 未被排除），不得只报 PASS（该复核是 hypothesis.md 判别预测的后续检验，非宣判条件，不改动 verdict）"]
verdict_rules:
  success: "10 步跑满（SMOKE_PASS，要求恰好 10 步），loss 全程有限且末步 < 首步，verify_smoke.py 7 条约束全过，check.sh 绿，且哈希核对一致（config/model/data/code 均与冻结值相符——哈希不一致时不命中本档，见 uncertain 档）"
  failure: "10 步跑完但 loss 出现 NaN/inf 或末步 >= 首步；或开跑后因代码缺陷在 10 步内中断；或 loss 序列有效但 verify 1/3/4/5 任一条未过（loss 不降、batch 键、图像 token 数、labels 掩码——核心 batch 契约被证伪）；或（train 与 verify 均通过时）check.sh 触发契约类模式（SMOKE_FAIL、Traceback、TypeError、RuntimeError: shape/size/dimension、pixel_values、loss nan/inf、vision trainable params、full fine-tuning）。代码缺陷的判定（fail-closed 默认，第八轮收敛）：定性只看导致跑中断的最后一条 Python Traceback 的异常类型，日志中途出现的任何 token（包括重试成功的 429）都不参与定性。终行异常除基础设施清单与 SystemExit: 0/2 外，一律按代码缺陷处理，不重试。TypeError、ValueError、AssertionError、KeyError、AttributeError、ImportError、ModuleNotFoundError、RuntimeError（除 CUDA out of memory 外）、FileNotFoundError（缺失路径为代码/模型/权重文件时）、IndexError、NameError、ZeroDivisionError 等均属代码缺陷——枚举是示例而非穷尽，未列出的 Python 异常同样按代码缺陷处理。终行为 SystemExit: 0（成功退出）或 SystemExit: 2（数据未就绪）时不属代码缺陷。其中形状不匹配、labels/键错误、prompt 占位符 ValueError、patch 锚点 AssertionError 均属代码缺陷。SMOKE_FAIL 的区分：train_lora.py 对 loss 失败与数据未就绪都打印 SMOKE_FAIL，但文本不同——loss 失败只打印「SMOKE_FAIL: loss did not decrease」或「SMOKE_FAIL: only N/10 steps」，数据未就绪打印「data file missing」「dataset is empty」「dataset has N samples, need 8」；重试门只认前两条 loss 文本，数据未就绪的 SMOKE_FAIL 不拦重试（forward_smoke 在 train 结束后立即 volume.commit()，使 smoke.log 在抢占后仍可见）。定性结果连同日志行号记入研究记录。基础设施原因的定义（白名单）：导致跑中断的原因属 OOM/超时/抢占/Modal 故障/磁盘满/数据未就绪——以日志末尾的中断原因为准（最后一条 Traceback 的异常属 OutOfMemoryError / CUDA out of memory / ConnectionError / ReadTimeout / TimeoutError / Killed / No space left on device / FileNotFoundError（缺失路径在 data/ 下，如 pilot.jsonl、images/），或日志无 Python Traceback 且 modal run 异常退出）"
  uncertain: "其余一切情况（以下为示例，非穷尽）：未跑满 10 步即中断且属基础设施原因（OOM/超时/抢占/Modal 故障，按 failure 档的定义判定）；或 loss 序列有效但 verify 2/6/7 未过（日志与报告对不上 / adapter 未保存 / GPU 不符——辅助约束失败，未证伪假设）；或（train 与 verify 均通过时）check.sh 触发基础设施类模式（OutOfMemoryError、CUDA out of memory、Killed、ConnectionError、ReadTimeout、429、CUDA error、T4、FileNotFoundError、ADAPTER_NOT_SAVED、磁盘满 No space left on device）；或 pilot.jsonl 不足 8 行致训练前停跑（数据未就绪）；或三者全过但哈希核对不一致（config/model/data/code 任一与冻结值不符——仪器或数据变了，非证伪）⇒ 记为不确定，不许叙述成支持假设。注意：verify 1/3/4/5 失败属 failure 档（核心契约），不在此处"
limitations:
  - "冻结程序（第七轮定稿，本次执行）：prereg.md 单独 commit → 推送到 GitHub main（GitHub 的 push 记录即时间证据，force-push 会在仓库活动里留下痕迹）→ receipt（文件 sha256 + prereg commit + Sato 签名 + 两份评审）再 commit 推送。冻结后判据不再改，改即新版本（新 prereg、重评审、重冻结）。本地 git 本身无可信时间戳，本次不追求不可抵赖，只求 commit 记录 + 远程 push 记录 + 签名 receipt 三重留痕。探索性 PASS 已见（2026-12-01 19:16），注册重跑规则基于已知探索结果制定，不能倒填时间线——本次冻结不是对结果盲见的强预注册，而是冻结后的重跑规则"
  - "verdict_rules 为自然语言三档，尚未写成可执行判定函数（rd-verify 已知缺口）；宣判时逐条列出判据原文 → 实测值 → 命中/不命中"
  - "10 步 loss 下降只验证 forward 接线，不验证 pilot 5k 能训出好 adapter（那是 h002）"
  - "本次冻结针对的是修复后的重跑，不是当前正在跑的探索性冒烟。冻结 commit 必须在重跑的 verdict 到达之前落地，否则本预注册作废"
  - "冻结时登记 train_lora.py / modal/app.py / verify_smoke.py / check.sh / standard.md / negatives.md 的 commit 哈希与代码文件哈希（见 smoke_report.json 的 code_sha256，含上述 6 个文件；config 另记 config_sha256）；模型源码只许保留冻结时登记的 clone patch（锚点与补丁文本写死在 train_lora.py，补丁后文件哈希记在报告的 patched_model_sha256 里），其余模型逻辑不许改；只许改数据路径 plumbing，不许改 collator/模型逻辑与判据脚本，后者改了须开新版本重冻。宣判时用 git show <冻结 commit>:<path> 的 sha256 与报告的 code_sha256 核对；config 哈希、模型 revision（报告的 model_revision，须与 instrument.have 登记的 b639846504cd82058351bd2db65da17c4a848b6c 一致）与数据哈希（报告的 data_sha256，须为 6fdc99bf83dd88f7）同样核对——verify_smoke.py 不校验哈希，核对是宣判的人工步骤；任一哈希不一致记 uncertain（仪器或数据变了，非证伪），见 verdict_rules"
  - "本验证只证 forward 能接 batch 并给出下降的 loss，不证图像输入对 loss 的因果贡献（无图像消融对照、无最小下降幅度）；loss 下降只证训练循环跑通，接线正确由 collator 的每 batch 断言 + 首批审计证明（图像 token 数、seq_mask 对齐、labels 位置），而非由 loss 证明。图像因果贡献属 h002 的评测范围"
  - "探索性冒烟结果已出（2026-12-01 19:16 CST，SMOKE_PASS），已如实补记，foreknowledge.human 已由 6 改为 7；冻结前若再有新探索性结果，同样先补记再冻结"
---

# 预注册正文

## 判据怎么来的

判据在 2026-12-01 定于 `runs/r001-pilot-smoke/standard.md`（7 条硬约束 + v1.a/v1.b/v1.c 三版），写在任何一次冒烟之前。本文件是把判据转成 rd-prereg 格式。评审中共改过三处表述：standard.md 约束 1 的“10 步内”→“恰好 10 步”、约束 2 的“可被 check.sh 解析”→“可被 verify_smoke.py 解析”、standard.md §三与 v1.a 的“判据只有一条：10 步 loss 下降”“loss 下降即过”统一为 7 条约束。前两处是执行口径收紧，第三处是判据口径修正——此前一句“判据内容未变”是错的，已删。判据内容以本文件为准；standard.md 是同一判据的另一份表述，两处须逐条一致。

写这份文件时，一次探索性冒烟已于 2026-12-01 19:16 CST 跑完（SMOKE_PASS，loss 3.7585→2.0953）——它在 prereg 冻结前开跑，故不进入三档宣判；注册验证为冻结后的一次全新重跑。

探索性冒烟的结果已披露，foreknowledge.human 已改为 7。注册跑的宣判对象是冻结后的 7 条约束机验（不是 forward() 本身是否能跑——后者探索性跑已初步证实）；注册跑证实的是冻结程序的通过。

注意 PASS 的含义：PASS 是「forward 接 batch 的契约成立且训练循环跑通」，不是「图像驱动了 loss 下降」——后者须图像消融对照，属 h002；本验证不证图像的因果贡献（见 limitations）。

关于判据修订的时点（评审中提出的问题）：7 条约束的口径在评审轮次中确实改过——单条 loss 判据改为 7 条约束机验、check.sh 改为 verify_smoke.py 机验、SMOKE_PASS 收紧为恰好 10 步、failure/uncertain 按 verify 条目分档。这些修订的方向全部是收紧：探索性跑的旧格式报告（无审计字段）在新判据下不通过；成功阈值（恰好 10 步、末步<首步、8 样本、r=16）自 proto 阶段未变。check.sh 的 SystemExit: 0 误报修复也是同一性质——它区分成功退出与真实错误，未放宽任何一条。修订顺序见 git 历史（standard.md 写于 proto 阶段 → 探索性跑 19:16 → 评审轮次 → 冻结 commit）；冻结 commit 哈希、receipt 与 GitHub push 记录即时间证据（本地 git 无可信时间戳，见 limitations）。

## 宣判映射

机器输出是二元的（train/verify/check 各自 exit 0/1；train 数据未就绪时 exit 2，见下表），三档宣判由研究者按
下表从三份产物（smoke.log、smoke_report.json、adapter/）对照后定：

| train | verify | check | 档 |
|---|---|---|---|
| 失败（代码缺陷：日志末尾的中断原因为 Python 异常且无基础设施原因） | — | — | failure |
| 失败（SMOKE_FAIL：loss 不降或非有限，文本为 loss did not decrease 或 only N/10 steps） | — | — | failure（loss 不降，不重试） |
| 失败（基础设施：OOM/超时/抢占/Modal 故障） | — | — | uncertain |
| 失败（数据未就绪，exit 2：pilot.jsonl 不足 8 行） | — | — | uncertain |
| 过（SMOKE_PASS） | 1/3/4/5 失败 | — | failure（loss 不降或核心契约被证伪） |
| 过 | 2/6/7 失败 | — | uncertain（证据不一致/产物/仪器） |
| 过 | 过 | 触发契约类模式 | failure |
| 过 | 过 | 触发基础设施类模式 | uncertain |
| 过 | 过 | 绿，但哈希核对不一致（config/model/data/code 任一） | uncertain（仪器或数据变了） |
| 过 | 过 | 绿，且哈希核对一致 | success |
| — | — | check.sh 自身出错（exit 2，如日志文件缺失或护栏正则写错） | uncertain（判据无法执行，须人工检查） |

契约类模式：SMOKE_FAIL、Traceback、TypeError、RuntimeError: shape/size/dimension、pixel_values、
loss nan/inf、vision trainable params、full fine-tuning。基础设施类模式：
OutOfMemoryError、CUDA out of memory、Killed、ConnectionError、ReadTimeout、
429、CUDA error、T4、FileNotFoundError、ADAPTER_NOT_SAVED、磁盘满（No space left on device）。check.sh 的两行
只在 train 与 verify 均通过时定档；读 check.log 的命中模式：全属基础设施类
→ uncertain；任一契约类命中 → failure（Traceback 块以终行异常定类，见 check.sh）。

attempt-NN/ 目录里的三份产物一一对应（log/report/adapter 同属一次尝试），
不许跨尝试拼凑。

## 已知局限

- 本地 git 只提供版本留痕，**不提供不可抵赖性**（amend / rebase / 删 ref 都能重写历史）。
- 其余局限见 frontmatter `limitations`。

## 残余风险清单（v7 评审后接受）

以下为 step-5 v7（P1=5 P2=3 P3=1）与 Muse v7（P2=1 P3=1）的未修复项。第七轮只修四个 P0（见上），其余全部记入本清单，由 Sato 在冻结签字时接受，不再为它们修改判据：

- P1-1 分析盲法未真正落地：宣判由研究者按自然语言三档人工定档并人工核哈希，与 blinding 字段「无人工评分」不完全一致。接受：判据机验部分（verify + check.sh）无人工评分；人工步骤（哈希核对、按表定档）已在 limitations 中明文。
- P1-2 探索性复核参与结论限定：复核结果会改变研究记录中的结论表述。接受：复核只记入研究记录的探索性附录，不进入结论表述、不改 verdict（见 exploratory）。
- P1-3 patch 后模型文件无冻结期望哈希：报告记 patched_model_sha256 但无冻结值可比对。接受：宣判时只核对 config/model/data/code 四项；patched_model_sha256 仅作记录，不作比对。期望值已算出（47f95a8857c15a73，按 train_lora.py 的精确补丁文本对钉死 revision 的 base 文件本地复算），记于此备查。
- P1-4 adapter 核验只查文件存在：零字节或损坏的 adapter_model.safetensors 仍可通过 verify 6。接受：adapter 内容正确性由训练日志（10 步 loss 序列）与首批审计间接证明，不作深度校验。
- P1-5 图像字节未冻结：数据身份只哈希 pilot.jsonl，替换图片内容不会触发哈希不一致。接受：8 张样本图的联合哈希已算出（51905a5830c2eafa）但不入判据；图片内容以 PC 与 Volume 上的实际文件为准，宣判时不比对。
- P2-1 哈希截断到 64 位：code/config/data/patch 哈希均只取前 16 位十六进制。接受：64 位指纹用于标识而非防碰撞，同一项目内文件数 < 2^20，碰撞可忽略。
- P2-2 身份核对事后人工且覆盖不全：verify 不校验 model revision；code_sha256 不含 prereg/hypothesis/requirements。接受：prereg/hypothesis 由 receipt 的文件 sha256 + prereg commit 钉死，不由 code_sha256 覆盖；requirements.txt 未入 code_sha256，宣判时不核对。
- P3-1 标准与机器约束表述漂移：standard 的 adapter 约束未明言 peft_type=LORA；verify 1/2 增加了 8 样本、r=16、日志/报告对账等操作化条件。接受：verify_smoke.py 为可执行判据，standard.md 为同一判据的人话表述，两处以 verify 为准；冻结后如发现漂移，记入研究记录，不改判据。
- Muse v7 P2（代码/patch/数据哈希只记录不机验，宣判时人工比对）：接受，同 P2-2。
- Muse v7 P3（每 batch 断言、重试门、新报告字段未在真实 torch/Modal 上跑过，注册跑时首次行使）：接受，注册跑本身就是首次行使，fail-closed（行使失败即判 failure 或 uncertain，不放行）。

### v9 评审后收窄（单次尝试）

step-5 v9（P0=4）后 Sato 决定收窄范围为单次尝试，不开第九轮。以下为 v9 四项的处理：

- P0-2 verify/check 失败证据在 check 后才 commit：仍为残余。抢占可能丢掉 verify/check 失败的证据；缓解：宣判时同时读 Modal stdout 的 exit 码（verify exit / check exit）与 attempt 目录，任一来源的失败即按映射表宣判，不只看 Volume 上的日志文件。
- P0-3 终行原因子串匹配误放：随重试分类的取消而消除。门不再分类，无误放路径；分类代码保留在 modal/app.py 内（夹具仍覆盖），但单次尝试下不可达，重启用须重评审。
- P0-4 Disk quota exceeded 漏出白名单：随重试分类的取消而消除，同 P0-3。
- P0-1（评审误判）：不记残余。评审用的 `VERIFY_FAIL: constraints [...]` 文本在真实链路上不存在——缺失报告时 verify 打印 `cannot read report`，门不拦，落到终行分类，OOM/数据未就绪均正确放行；已实测证伪。
