<!-- 评审留痕 · 谱系 B · 端点 opencode · 模型 magpie/stepfun-cn/step-5 · 20261205-231401 -->
> **本份评审由 `magpie/stepfun-cn/step-5`（opencode）产出。**
> ⛔ 双谱系的分量全在「两边是不是不同家」——⭐ 以这一行为准，别看文件名。

# 对抗性评审结论：⛔ 不可放行

同一根因不重复计数；以下 P0/P1/P2 均须在冻结前闭合。

## 一、攻击清单逐条

| # | 结论 | 理由 |
|---|---|---|
| 1 | 站得住 | 成功/失败阈值均为数值：≤8、≥17、0.980、F1 常数；无“显著改善”“基本成立”类模糊词。 |
| 2 | ⛔ 站不住 | **P0-3**：`uncertain` 定义自相矛盾，且 `inference_criteria` 的检查顺序与代码不一致。 |
| 3 | ⛔ 站不住 | **P0-3**：9–16 档本身不空，但“仅当完整性与双守卫均通过”与“评测未完成”“N≠17（completeness）”不能同时成立。 |
| 4 | ⛔ 站不住 | **P1-1**：注册损失写 `logp`，代码实际用 meanCE；C 腐蚀实现与注册描述不同且未验证仪器可检；flatten 可能改变几何。 |
| 5 | 站得住 | `human=ai=7`，按清单规则 `cutoff` 可空；20 步冒烟已披露，未见 500 步正式评测。 |
| 5b | 站得住 | 没有栏位填 8；冒烟明确标为探索性，不进入宣判。 |
| 6 | 站得住（正式 run） | 固定 500 步、唯一 checkpoint-500、一次性 held-out 宣判；冒烟门槛问题另记 **P1-7**。 |
| 7 | 站得住 | 排除项是设计规则，没有结果后剔点阈值；E 由渲染守卫限制。 |
| 8 | 站得住（试点口径） | 50 张沿用 h002 且明确不做统计确认；训练 1000 对的功效论证偏弱，但不改变试点验收性质。 |
| 9 | ⛔ 站不住 | **P1-6 / P1-4**：未写死分析脚本冻结时点；`eval_render.py`、`train_lora.py` 未进冻结清单。 |
| 10 | 站得住（结论层） | `exploratory` 不进入三档；但 A/C 分项当前仪器无法支持，见 **P2-2**。 |
| 11 | ⛔ 站不住 | **P2-1**：`missing_data` 只写“沿用 h002”，空/非 path、解析异常、报告缺字段、uncertain 落盘均未定义。 |

## 二、P0：结论或主装置不成立

### P0-1　验的产物与算的产物不是同一批

- `scripts/h003_tally.py:38` 从 `{part}_gen.svg` 计算 A/C。
- 同文件 `:108` 却校验 `{part}_FrontTopRight.svg` 的哈希。
- `scripts/h003_bind_gen.py:24` 与 `scripts/eval_render.py:426-427` 生成/绑定的都是 `_FrontTopRight.svg`。

因此被计数的 `_gen.svg` 不在哈希链内，可能来自旧 run 或另一套产物。主读数 `N/L` 无法证明来自本次评测。

### P0-2　矢量仪器可把“假干净”判成 0 错误

- `scripts/h003_vector_ac.py:104-120` 只解析 `<path>`，忽略 `<line>/<rect>/<polyline>/<polygon>` 与 transform。
- `:140` 对空生成采用 `total=1.0`，随后 `extra=0`、`max_ang=0`；空 SVG 或无可解析 path 的合法 SVG 会被记为 `none`。
- 相对 `S/T` 解析有误；A/C 匹配没有一对一约束，C 的第二边还复用第一边角度过滤。

F1 守卫能挡住全空，但不能证明 A/C 主端点测的是同一几何；逐件假干净仍可把 `L` 拉到 ≤8。

### P0-3　三档文本不是唯一、穷尽的决策函数

`prereg.md` 写 `uncertain` “仅当完整性与双守卫均通过”，却又包含“评测未完成”和“N_vector≠17（completeness）”。同时 `inference_criteria` 把 N 检查放在守卫之后，代码却在守卫之前判 `N≠17 → uncertain`。

代码的 N-first 分支本身互斥且穷尽，但注册文本与代码不一致，结果出来后仍可两头解释。

## 三、P1：会带偏读数，须改后放行

### P1-1　处理实现与注册不一致

- 注册式写 sequence `logp`，`train_pair_lora.py:151-153` 实际用 meanCE 差；A 负例通常更长，归一化会改变 pairwise 语义。
- 注册写 C 为线性收窄楔形；`h003_make_pairs.py:58-78` 实际是 homography，且 `:111-116` 明确不对 C 腐蚀做仪器可检性门控。
- `flatten_svg` 把同一 path 的所有 subpath 合成一个 `M + L...`，可能添加连接线；chosen 并非几何保持的干净 GT。

### P1-2　训练数据哈希自相矛盾

`freeze-manifest.json:7` 写 `e686...`，`:9` 与 `pairs-stats.json` 写 `e9ba...`。本地数据文件不在工作区，无法裁决。必须统一为一个真实文件哈希，否则完整性检查必然失效。

### P1-3　heldout 与评测参数未真正绑定

`h003_tally.py` 不检查报告的 `data_sha256`、`mismatch`、`scored_only`、`eval_size/tol/ink_threshold/max_new_tokens`。base 报告哈希虽对得上，但对应评测代码与推理配置未冻结，不能保证“同一推理设置”。

### P1-4　核心依赖未进冻结链

`train_pair_lora.py` 依赖 `train_lora.py` 的 collator/目标模块选择；守卫依赖 `eval_render.py`。两者都不在 manifest，`h003_verify_freeze.py` 也不会检查它们。

### P1-5　产物 provenance 链不闭合

gen 哈希 sidecar 未与 eval report/attempt 绑定；base gen 哈希未预冻结。`eval_render.py --score-only` 或旧 gen 文件可被重新包装成新 adapter 的报告，而 tally 不拒绝 `scored_only=true`。

### P1-6　分析冻结/盲法时点缺失

没有明确写“分析脚本与阈值在 checkpoint-500 评测前冻结、见结果后不得修改”。仪器阈值与成功阈值又都在同一批 50 张上选出，必须把冻结动作和时点写死。

### P1-7　冒烟门槛测的不是步级目标

`train_pair_lora.py:161-163` 只记录最后一个 microbatch 的 CE/margin，而非 8 个 microbatch 的累积均值；冒烟证据也没有 data/config/script binding。该门槛可能因单对样本噪声放行，且未限制冒烟尝试次数。

## 四、P2/P3

- **P2-1**：缺失数据规则不完整；解析异常、空 path、畸形报告及 uncertain 输出文件均未定义。
- **P2-2**：验证只比较 A/C “有无”，不比较类型；A 优先级会遮蔽 C，探索性 A/C 分项不可用。
- **P2-3**：冻结验证器不检查 data/base_eval；`freeze_commit` 仍为占位符。
- **P2-4**：`configs/h002_finetune_1000.parts` 的选择来源、训练依赖版本与正式训练日志未绑定。
- **P3-1**：“同轮 base”与实际复用 h002 历史报告的表述不一致。
- **P3-2**：`design-proposal.md` 的 13/50 与矢量基线 17/50 未明确区分。
- **P3-3**：`instrument.needs`、`hypothesis_id`、`save_steps` 等字段未同步当前实现。

## 五、三个开放问题

1. **最可能被一句话问倒**：你哈希验的是 `_FrontTopRight.svg`，A/C 算的是 `_gen.svg`，凭什么证明算的是这次评测产物？
2. **结论最可能不成立的原因**：处理没有真正对准仪器——C 负例未验证会触发 C 通道，meanCE 可能退化为长度/SFT 偏好，flatten 还可能引入连接线；于是 `L` 的变化主要反映仪器误差而非几何修复。
3. **清单未覆盖的 P0**：有，即 **P0-2**——空 SVG 或非 path 合法 SVG 会被矢量仪器记作 0 个 A/C，主端点可被“假干净”骗过。

VERDICT: FAIL
COUNTS: P0=3 P1=7 P2=4 P3=3
SUMMARY: 预注册存在产物错配、仪器假干净与三档逻辑歧义等 P0，且处理实现、数据哈希和冻结链均未闭合，不可放行。
