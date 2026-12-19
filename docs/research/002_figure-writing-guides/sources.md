# 两类来源 · figure-guide 与 writing-guide 对本项目有何参考价值

> 2026-12-18。按**谁积累的**分尽：自己积累的、别人积累的。
> **两类进来都问同一句：它今天还算数吗？**
>
> ⚠️ 「都没有所以自己跑」不在这里——**那不是来源，是做法**，见 `gap.md` 的「它们没做的」。

---

## 一、自有积累 —— 可照搬，先确认权利与时效

### 怎么查

实跑 `bash ~/.claude/skills/aias-meta-research/scripts/scan-own.sh "技术报告"`（2026-12-18）：扫了 `/Users/qrq/AI/code` 下项目、本仓提交历史、Claude Code 过往对话。结果：其他项目（如 `ReJev` 的 `docs/report/technical-report.zh-CN.md`）有中文技术报告，但未发现本仓已有的写作检查表；`specs/style/` 目前只有 README（负例表为空）。

### 登记

| 是什么 | 在哪 | 还算数吗 | 判据 |
|---|---|---|---|
| 配套技术报告 | `papers/usvg-tech-report/report.md`（163 行）+ `ledger.json`（76 条、59 条被引用） | **算**——2026-12-17 刚落地，是本次比对的主体 | 报告数字带 `[L:id]`；`scripts/showcase_check_ledger.py` 校验账本 id 与源文件 SHA-256（`:13-31`） |
| 作品说明与案例包 | `showcase/README.md`（案例表 44-60 行、已知限制 76-90 行）、`showcase/screenshots/`（3 张 PNG）、`showcase/cases/`（6 案例） | **算** | 2026-12-17 版 |
| 顶层 README | `README.md`（作品入口、在线演示、快速开始 34-53 行、研究路线、许可与来源 84-92 行） | **算** | 2026-12-17 版 |
| 规约与风格位 | `CLAUDE.md`（中文、短回复、三层验证）、`specs/style/README.md`（风格档案；负例表尚空） | **算**——决定外部规范能否被本项目收编的落脚点 | 规约空位可直接承接改写后的检查表 |
| 格式现状 | 无 `.tex`/`.bib`；无 matplotlib/plot 脚本（`grep -rln "matplotlib\|savefig\|plotly" scripts/ papers/ showcase/ web/ modal/` 无命中）；`report.md` 无嵌入图片（`![]` 无命中） | **算**——限定指南哪些章节用得上 | 2026-12-18 实测 |
| 前一次系统分析 | `docs/research/001_github-refs/`（2026-12-01，框架选型） | **算**——提供本目录格式与「外部只读借鉴」先例 | 已落 `vault/truth/001-github-refs.md` |

⚠️ **不自动可信**：本仓报告与作品包也是审查对象，不能用「自己写的」当免检理由。

---

## 二、他人积累 —— 只读借鉴，先查协议

### 查四类，用同一套方法

本次只涉及「别人的项目」一类：两份 README-only 规范仓库。取材：`clone.sh <url>` 浅克隆（depth=1）进参考区，全文读中文版；仓库元数据用 `gh api` 核对。

### 登记

| 是什么 | 在哪 | 协议 | 角色 | 读多深 | 还活着吗 |
|---|---|---|---|---|---|
| **zlab-princeton-internal/figure-guide**（「Figure & Table Guide」，作者 Zhuang Liu，Princeton Z Lab） | `resources/figure-guide/`；`README_CN.md` 154 行 + `examples/` 11 张示例 PNG | **无 LICENSE**（GitHub API `license: null`，public）；README 写「欢迎其他人参考或改编使用」（`README_CN.md:9`） | 要学的（图表规范清单） | 逐条核查：`README_CN.md` 全文；关键规则带行号 | 活：created 2026-03-28，pushed 2026-12-16，774★，1 个提交（浅克隆 commit `26efd48`） |
| **zlab-princeton-internal/writing-guide**（「Writing Guide - Zhuang Liu Lab @ Princeton」） | `resources/writing-guide/`；`README_CN.md` 359 行 | **无 LICENSE**（同上，public）；`README_CN.md:9` 同句 | 要学的（写作规范清单） | 逐条核查：`README_CN.md` 全文（G/S/C/L/N/T/P/AP/SUB/A、D、LLM 使用） | 活：created 2026-04-05，pushed 2026-12-17（`bcdf2aa` "Revise citation guideline in README"），1513★，API 计 2 个提交 |
| `ai-paper-checking` / `peer-review` / `paper-rating`（README 顶部链接的相关仓） | 未 clone、未读 | 未查 | — | — | 不在本次问题范围，仅登记 |

⚠️ **无 LICENSE = 默认版权保留**。README 的「欢迎参考或改编」是作者表态，不等于正式开源许可；本仓是 MIT 公开仓，只能改写后注明出处，不能整段搬运。交付前回 `resources/` 逐句比对是否抄写。
⚠️ **来源性质**：两个仓是**单一实验室、面向英文 LaTeX 会议论文的内部规范**（`:9` 自述面向组内成员），不是会议官方格式指南，也没有多来源交叉验证。**判时效**：两份都很新（2026-12-16/17 仍在改），引用行号时记 commit hash 以防漂移。

---

## 两类都不算数时

本轮两类都算数：他人积累提供规范清单，自有积累提供对照对象；不需要开实验。

## 最后

**读，是复用别人的；跑，是长出你自己的。** 这一份只管前半——材料从哪来；
后半在 `gap.md` 与 `decision.md`。
