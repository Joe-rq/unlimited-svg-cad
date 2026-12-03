<!-- 评审留痕 · 谱系 Muse · 端点 本会话 · 模型 Muse Spark · 2026-12-01 -->
> **本份评审由 `Muse Spark`（本会话）产出。**
> ⛔ 双谱系的分量全在「两边是不是不同家」——⭐ 以这一行为准，别看文件名。

# h001 预注册对抗评审（Muse 谱系）

评审对象：`research/h001-pilot-smoke/prereg.md`（prereg_id 20261201-pilot-smoke，未冻结，无实测读数）。
评审依据：`rd-prereg/references/attack-list.md`。任务是推翻，不是点评。

## 逐条攻击

| # | 攻击点 | 结论 | 理由 |
|---|---|---|---|
| 1 | 判据含模糊词 | 站得住 | 三档判据全是数值/机器项：loss 有限（inference_criteria 定义为非 NaN、非 inf）、末步 < 首步、check.sh exit 0。无「显著改善」「基本成立」类表述。 |
| 2 | 三档不互斥或不穷尽 | 站得住 | success 与 failure 以「10 步跑完 + loss 好坏」互斥划分；uncertain 以「其余一切情况」兜底，穷尽。见 P3 备注。 |
| 3 | uncertain 档被架空 | 站得住 | uncertain 覆盖两类真实可能情形：未跑满 10 步中断（OOM/超时/抢占）、loss 通过但非 loss 约束未过。都不是几乎不可能的条件。 |
| 4 | 主自变量与假设不对应 | ⛔ 站不住 | 假设说的是 forward() 接不接受 Trainer 式 batch；`variables.manipulated` 写的是「LoRA 训练步数（固定 10 步）」——步数是固定的，不是要操纵的东西，真正被操纵的是「执行 Trainer 式 LoRA 训练」本身。设计与 inference_criteria 本身测对了东西，错的是这一栏的写法。 |
| 5 | foreknowledge 自报过高 | ⛔ 站不住（流程） | 数字本身诚实：human=6（看过 pilot 日志与源码分析，未做本计划里的分析）、ai=7 且未谎称 cutoff。但**冒烟此刻正在并行跑**，若 smoke  verdict 先于冻结 commit 到达，这份预注册即失去「事前」效力。文档未写明这条时序红线。 |
| 5b | 结果已经出来了 | 站得住 | human=6、ai=7，均非 8；截至评审时无任何训练读数存在。 |
| 6 | stopping_rule 留活口 | 站得住 | 「固定 10 步一次性跑完，不中途加步」，无「跑到稳定为止」类活口。 |
| 7 | 排除规则是事后定的 | 站得住 | 29 个渲染失败模型在数据准备期按机械标准（渲染失败）剔除并补足，发生在训练之前，阈值未针对训练结果调过。 |
| 8 | n 没有依据 | 站得住 | sample_size_rationale 写明 8 是冒烟定额、契约检查不做功效计算——是实质理由，不是「算力允许」。 |
| 9 | 缺分析阶段的盲 | 站得住 | blinding 写「不适用：判据为机器检查，无人工评分」，理由实质。见 P3 备注。 |
| 10 | 探索性与确认性混在一起 | 站得住 | exploratory 只有 sec/sample、耗时、est_cost 三项，且明标「供 MODAL_EVAL 更新，不进结论」。 |
| 11 | 缺失数据处理未定 | 站得住 | missing_data 写「不适用：任一样本缺失即报错停跑」，确定。 |

## 发现

- **P1-1（攻击 4）**：`variables.manipulated` 须改写为「执行 Trainer 式 LoRA 训练（10 步，含 images 三件套的 batch）vs 不执行」，与假设的 X 对齐。只改这一栏的写法，不改设计。
- **P1-2（攻击 5）**：须在 limitations 或正文加一条时序红线：**冻结 commit 必须在 smoke  verdict 到达之前落地；若 verdict 先到，本预注册即作废（判据本身仍以 standard.md 为准，但 receipt 不能再声称事前冻结），须如实登记并重走流程。** 这是流程要求，不是改数字。
- **P2-1（未覆盖项）**：prereg 未锁定代码版本。`train_lora.py` / `modal/app.py` / `check.sh` 若在冻结与开跑之间被改（例如正在并行的 Modal 任务可能改 modal/app.py 的数据路径），跑的是哪版代码将无据可查。须在 design 或 limitations 登记冻结时的代码 commit 哈希，并声明「只许改数据路径 plumbing，不许改 collator/模型逻辑；后者改了须重冻」。
- **P3-1（攻击 2）**：uncertain 档「其余一切情况：……」冒号后的两例易被误读为穷尽列举，建议加一句「以上两例为示例，非穷尽」。
- **P3-2（攻击 9）**：blinding 的「不适用」理由可补一句：check.sh 与 train_lora.py 均写于开跑之前，分析脚本不存在事后补写空间。

## 三个开放问题

1. **最可能被同行一句话问倒**：「冒烟跑的时候预注册还没冻结，你怎么证明判据不是看完结果才定的？」答：判据 2026-12-01 已定在 `runs/r001-pilot-smoke/standard.md`，早于开跑；但 receipt 的冻结时点必须抢在 verdict 之前，否则这句辩护不成立。
2. **如果结论最终不成立，最可能的原因**：collator 的图像三件套拼 batch 时 mask 对不齐（对立解释 2），或 8 样本 10 步的下降只是小样本假象（对立解释 3）。
3. **清单未覆盖的 P0**：无。本轮未发现 P0。

## 总判

⛔ 不可放行：P1 两条、P2 一条须闭环后重审。

```
VERDICT: FAIL
COUNTS: P0=0 P1=2 P2=1 P3=2
SUMMARY: 判据本身站得住，但 manipulated 一栏写错、冻结时序无红线、代码版本未锁定，须改后重审。
```
