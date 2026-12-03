<!-- 评审留痕 · 谱系 Muse · 端点 本会话 · 模型 Muse Spark · 2026-12-01 -->
> **本份评审由 `Muse Spark`（本会话）产出。**
> ⛔ 双谱系的分量全在「两边是不是不同家」——⭐ 以这一行为准，别看文件名。

# h001 预注册对抗评审 v2（Muse 谱系 · 复审）

评审对象：`research/h001-pilot-smoke/prereg.md`（修复版）+ 修复后的仪器
（`scripts/train_lora.py`、`scripts/verify_smoke.py`、`runs/r001-pilot-smoke/standard.md`、
`docs/experiments/exp001-forward-smoke/README.md`）。未冻结，无注册验证读数。
评审依据：`rd-prereg/references/attack-list.md`。任务是推翻，不是点评。

## 逐条攻击（复审）

| # | 攻击点 | 结论 | 理由 |
|---|---|---|---|
| 1 | 判据含模糊词 | 站得住 | 三档全是数值/机器项：恰好 10 步、loss 有限、末步 < 首步、verify_smoke.py exit 0、check.sh exit 0。无模糊词。 |
| 2 | 三档不互斥或不穷尽 | 站得住 | failure 含接线错误中断；uncertain 含基础设施中断 + 非 loss 约束未过，并写明「以下两例为示例，非穷尽」。两档按日志定性划分，无重叠。见 P3。 |
| 3 | uncertain 档被架空 | 站得住 | 仍覆盖真实可能情形（OOM/超时/抢占、非 loss 约束未过）。 |
| 4 | 主自变量与假设不对应 | 站得住 | manipulated 已改写为「执行 Trainer 式 LoRA 训练（10 步，含 images 三件套的 batch）vs 不执行」，与假设的 X 对齐。 |
| 5 | foreknowledge 自报过高 | 站得住 | human=6 仍诚实（截至评审时无人见过任何训练读数）；limitations 已写明：冻结前若探索性冒烟结果已出，须补记并把 human 改为 7 再冻结。 |
| 5b | 结果已经出来了 | 站得住 | human=6、ai=7，均非 8；注册验证尚未跑。 |
| 6 | stopping_rule 留活口 | 站得住 | 固定 10 步 + 重跑规则已写入 stopping_rule 与 exp001 README：同一失败模式最多重跑 2 次，第 3 次仍失败即判 failure，所有尝试登记。 |
| 7 | 排除规则是事后定的 | 站得住 | 同 v1：29 个渲染失败在训练前按机械标准剔除并补足。 |
| 8 | n 没有依据 | 站得住 | 同 v1：8 是冒烟定额，契约检查不做功效计算。 |
| 9 | 缺分析阶段的盲 | 站得住 | blinding 已补：分析脚本均写于开跑之前，无事后补写空间。 |
| 10 | 探索性与确认性混在一起 | 站得住 | exploratory 含探索性冒烟的 loss 序列，明标不进结论。 |
| 11 | 缺失数据处理未定 | 站得住 | 同 v1：缺失即报错停跑。 |

## 上轮 step-5 的 P0 是否闭环（逐项核对）

- **P0-A（check.sh 不验 7 条）**：已闭环。新增 `scripts/verify_smoke.py`，7 条约束逐条机验；我用假数据实测过：10 步全过判 PASS（exit 0），9 步判 FAIL（checks 1+2），日志含 pixel_values 判 FAIL（check 3）。`train_lora.py` 的 SMOKE_PASS 已收紧为恰好 10 步；smoke_report.json 新增 batch_keys、token 数、crop、labels 计数、vision 参数、adapter 保存、代码文件哈希。
- **P0-B（TypeError 错进 uncertain）**：已闭环。failure 档新增「因 batch/forward 接线错误在 10 步内中断」，定性结果连同日志行号记入研究记录。
- **P0-C（重跑无上限）**：已闭环。stopping_rule + exp001 README：同一失败模式最多重跑 2 次，第 3 次即判 failure。
- **P0-D（manipulated 不对应）**：已闭环，见攻击 4。
- **P0-E（时序与冻结性）**：已闭环。design 写明当前冒烟为探索性、注册验证为冻结后的全新重跑；limitations 写明冻结红线与 human→7 机制；standard.md §二新增「v1.a 的 7 条约束一经冻结即不再改动，改动即新开一版」。
- **P1-A（判据不可执行）**：已大部闭环——7 条约束现由 verify_smoke.py 执行；剩余人工环节只有接线错误 vs 基础设施的日志定性，已要求记入研究记录。见 P3。
- **P2-A（无可信时间戳）**：已缓解——smoke_report.json 现带代码文件哈希，PC 侧无 .git 也可追溯；「本地 git 不提供不可抵赖性」仍如实列在 limitations 里，不是靠假装解决的。
- **P2-B（审计轨迹缺字段）**：已闭环，见 P0-A 的 report 新增字段。
- **P3（models 措辞、标准示例数字）**：已闭环——models 改为「HF Trainer（训练循环）；损失为 shifted-CE」；standard.md 的 verdict 示例已标「数字为虚构」。

## 发现

- **P3-1**：接线错误 vs 基础设施的定性仍是人工读日志，建议宣判时把定性依据的日志行号原样贴进研究记录（failure 档已要求记入，执行时照做即可）。

## 三个开放问题

1. **最可能被同行一句话问倒**：「探索性冒烟的结果你们看过之后，再跑注册验证，还算预注册吗？」答：算——因为注册验证是冻结后的一次全新重跑，判据在重跑前已冻结；且探索性结果须在冻结前如实补记、human 改为 7。防线在「补记 + 改档」这两步做没做，不在「看没看到」。
2. **如果结论最终不成立，最可能的原因**：同 v1——collator 的图像三件套拼 batch 时 mask 对不齐，或 8 样本 10 步的下降只是小样本假象。
3. **清单未覆盖的 P0**：无。

## 总判

无 P0/P1/P2，可放行（P3 一条不阻断）。

```
VERDICT: PASS
COUNTS: P0=0 P1=0 P2=0 P3=1
SUMMARY: 上轮 5 个 P0 全部闭环并有实测验证，判据与仪器对齐，可放行。
```
