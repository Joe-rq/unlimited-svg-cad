# papers/ — 技术报告

每篇论文（报告）一个目录，含研究账本 `ledger.json`。

## 计划

| 报告 | 状态 | 说明 |
|---|---|---|
| usvg-tech-report/ | 待生成 | Unlimited-SVG 机械 CAD LoRA 训练技术报告；h001/h002 结论后生成 |

## 生成方式

h001/h002 结论后，用 `/research-workflow paper "Unlimited-SVG 机械 CAD LoRA 训练技术报告"` 生成
`papers/usvg-tech-report/`：种子 `project_context.md` + `ledger.json`（假设、记录、产物哈希），
然后进 `paper-workflow` 的 10 阶段成文（大纲 → 写作 → 证据审计 → 评审 → 修改 → 构建）。

门禁：纳入的假设必须已结论，假设卡、预注册哈希、研究记录须通过 `check`。
论文里的数字只能来自账本。

## 模板说明

academic-paper-workflow 自带的三个模板是期刊 / 毕业论文 / 征文，没有技术报告这一型。
本报告用 journal-paper 模板改结构（摘要 / 背景 / 方法 / 实验 / 结论 + 附录），审计、评审、账本机制照用。
