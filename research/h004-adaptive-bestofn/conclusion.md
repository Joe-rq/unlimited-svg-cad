# h004 结论：自适应早停 Best-of-N（部署一致验证）

> 判决日期：2026-12-08 ｜ 机械终判：`runs/h004-bestofn/h004-gate/final/verdict.json` = **success**
> 预注册：`prereg.md`（冻结 commit `03e3108`，receipt `prereg.receipt.json`，Sato 签署）

## 三态结论

**supported**。在 confirm 36 张 fresh 单视图机械工程图上，以 vLLM 0.33.0 实现的自适应早停 Best-of-N（先 n=4；selector 最大值 ≥ tau 则停，否则再补 n=4；base 懒兜底）达到 selection 线条 F1 均值 **0.99691**、严重退化 **0/36**；在 pilot 24 上，组合部署（vLLM 早停）平均单图生成接口墙钟 **4.598s**，相对当前 HF 串行 N=8 部署的 **164.213s** 下降 **97.2%**（比值 0.028）。

## 证据

| 项 | 读数 | 来源 |
|---|---|---|
| 标定 tau | **0.90**（pilot 24；F1 0.9964、0/24 严重退化、停 4 比例 100%） | `final/pilot_calibration.json` |
| 质量 Gate | confirm 36；F1 均值 **0.99691**；严重退化 **0/36**；停 4 比例 100% | `final/quality_confirm_early_rows.jsonl` |
| 成本 Gate | vLLM early **4.598s/图** vs HF 串行 **164.213s/图**；降本 **97.2%** | `final/cost_*`、`final/hf_*` |
| 完整性 | manifest、receipt、数据文件、输入图、逐行身份、smoke、标定复算全部通过 | `verdict.json` |

vLLM 批采样本身承担了主要降本：单图 n=4 与 n=8 的请求墙钟接近（smoke 6–7s vs 5–7s），早停在 vLLM 内部只省候选数，真正拉开差距的是「批量并行」替代「串行 8 次」。组合部署的 97.2% 不归因于早停单项。

## 边界与限制

- **非盲**：AI 在调研阶段看过历史 confirm 结果与多 tau 模拟；confirm 集本身已被历史 Best-of-N 评估看过。本轮是新采样，但不是独立盲集，结论是验证性复算而非独立确认。
- **组合归因**：40% Gate 由「vLLM 批采样 + 早停」共同达成；同后端（vLLM N=8 vs vLLM early）归因未做正式对照。
- **prefix caching 未证实**：vLLM 不报告 cached_tokens；on/off 两次请求耗时差异小，降本来源以批采样为主，缓存收益待测。
- **验证对象是策略而非生产命令**：`modal/h004_vllm_cost.py` 的 early harness 是被验证实现；`deploy_bestofn.py --early-stop` 的 HF 入口不作为 Gate 实现。生产封装另立 follow-up。
- **可信运行者威胁模型**：Gate 做结构、哈希与复算校验，防错误、缺件与事后改判据，不防恶意伪造；运行凭证/nonce、逐件 GT 哈希、跨臂实时预算账本未实现（见 prereg limitations）。
- **计时口径**：单卡生成接口墙钟（HF 为 `model.infer` 墙钟，vLLM 为客户端请求墙钟），不含预处理、selector 渲染、容器启动与模型加载；单次测量，不做统计检验。
- **0/36 的置信边界**：零事件单侧 95% 精确上界约 8%（依赖独立同分布假设）。
- **历史超时件**：HF 基线含 2 个历史超时件（00021526、00038797）；成本按全 24 件计，候选失败仍计 GPU 时间。
- 结论不外推到多视图、真实机加工图纸或带文字/尺寸标注的图；混合温度消融未做。

## 评审与裁决

4 轮双谱系评审（GPT 系 + StepFun 系）均未到「无 P0/P1」，主要剩余项是防伪造级证据链。Sato 于 2026-12-08 裁决接受「可信运行者 + 结构/哈希/复算」威胁模型，写入 prereg limitations，不再加第 5 轮。评审与响应：`review/`。

## 下一步

1. **生产封装**：把 vLLM early harness 封装成单图/批量部署入口，pin revision、记录哈希、补回退策略；`deploy_bestofn.py` 的 HF 早停保留为兼容路径。
2. **同后端归因**：vLLM N=8 vs vLLM early 的受控对照，量化早停与批采样各自贡献；若做，另立 prereg。
3. **prefix caching**：换能报告 cached_tokens 的版本或从服务端指标侧验证。
4. **论文账本**：结论数字写入 `papers/<slug>/ledger.json` 后再生成报告。
5. **issue #16**：评论处理结果并关闭（先回复，再改状态）。
