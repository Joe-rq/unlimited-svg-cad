# 决策点 · figure-guide 与 writing-guide 对本项目有何参考价值

> 2026-12-18。**这一份是给 AI 用的裁刀，不是给你答的题。**
> 先写下不可妥协的几条，让候选逐格回答；**允许大量功能根本不读**。
> ✅ 三条草稿已由 AI 先填，你只改这三条。

## 我要作的决定

figure-guide（zlab-princeton-internal/figure-guide）与 writing-guide（zlab-princeton-internal/writing-guide）对本项目——当前在写的 Markdown 技术报告、`showcase/` 作品说明、顶层 README、研究记录，以及以后可能写的论文——有哪些可落地的参考价值；哪些条目采纳、哪些不采纳。

## 一、这件事上，我不可妥协的是哪几条

逐条编号。每条要能被「原生支持 / 部分 / 没有」回答，答不了的说明写得太虚。

| # | 不可妥协的 | 为什么它是命门 | 怎么算满足 |
|---|---|---|---|
| 1 | **能落到本项目实际在写的产出上**：`papers/usvg-tech-report/report.md`、`showcase/README.md`、顶层 `README.md`、`research/` 记录 | 本仓没有 LaTeX/`.bib`，也没有出版物管线（全仓无 `.tex`/`.bib`）；一条建议若只有转成会议论文才用得上，对本项目就是零收益 | 每条采纳项能对应到具体文件与行号/缺口；不引入 LaTeX、Overleaf、arXiv 等新依赖 |
| 2 | **不破坏真相源与数字账本**：`ledger.json` 的精确值、`[L:<id>]` 引用链、`scripts/showcase_check_ledger.py` 校验 | 本项目的可信度来自「每个数字可回查到源文件 + SHA-256」；写作建议若要求改账本数字或削弱可追溯性，就是拿规范换命根 | 采纳后账本与引用仍可校验通过（`showcase_check_ledger.py:13-31` 只校 id 与源文件哈希，不校报告里数字的字符串形式）；不引入未经核实的外部说法 |
| 3 | **许可与来源边界清楚**：两份指南均无 LICENSE 文件，README 写明「面向组内成员，欢迎参考或改编」（两仓 `README_CN.md:9`） | 本仓是 MIT 公开仓 + 魔搭公开演示；把他人原文搬进公开作品区是侵权，不是「引用」 | 外部条目只做成改写后的检查项 + 出处链接/行号，不复制原文段落；`resources/` 的克隆不入库 |

## 二、知道了它们，我要作的是哪一个决定

> 从两份指南里收哪几条进本项目自己的写作检查表（落 `specs/style/` 或 `papers/README.md`），以及是否按这些条目对技术报告做一轮定点修订；论文专用条目（LaTeX/投稿/引用格式）现在不启用。

## 三、哪些看起来相关，但知道了也不改变这个决定

**排除项。一条不看的，抵十条要看的。**

- LaTeX/Overleaf/Dropbox 同步、`\citet`/`\citep`、`.bib` 规范、60+ 条参考文献、9 页页数、related work 摆放、appendix 排版、会议/arXiv 提交流程（`writing-guide/README_CN.md:72-121,184-199,247-297`）——本仓当前不是投稿稿；除非 Sato 决定写论文，否则不纳入采纳范围。
- 传播类 D.2 Twitter/X、D.3 LinkedIn、D.5 视频、D.6 talks（`:326-334`）——与当前作品包/技术报告无关。
- `figure-guide` 的 matplotlib 细节与 PDF 导出规则（`README_CN.md:31,123-138`）——本仓没有 plot、没有 matplotlib 脚本（`scripts/`、`papers/`、`showcase/` 均无命中），3 张截图是网页 PNG；等真画数据图/出论文 PDF 时再回头看。
- 相关仓库 `ai-paper-checking`、`peer-review`、`paper-rating`（两份 README 顶部链接）——本次问题没点名，不评估。
- 两份指南的英文版与中文版是同一内容（`README.md` / `README_CN.md` 各 154 / 359 行）——不重复读。

## 四、我的预判

**不必假装客观。** 写下你现在的猜测，让 AI 回源码去推翻它。

| 我怀疑 | 请核实 |
|---|---|
| 两份指南面向英文 LaTeX 会议论文，大部分条目对本项目的 Markdown 技术报告不适用，真正能用的是少数通用原则 | ✅ **成立但比预想的具体**：writing-guide 359 行里大块是引用/投稿/LaTeX/传播；figure-guide 154 行里 matplotlib/PDF/版面规则对无图报告用不上。但少数通用原则直接命中现存问题：零图、16 位小数、缩写未展开、结论措辞偏强（见 `gap.md`） |
| figure-guide 要求「图表一律 PDF 矢量」对当前网页截图也适用 | ❌ **不适用**：`figure-guide/README_CN.md:31` 的语境是论文；`showcase/` 面向网页/魔搭，PNG 截图合理。若给 Markdown 报告加图，用 SVG/PNG 即可 |
| 这两份公开指南没有版权约束，可以摘抄进项目文档 | ❌ **不能**：两仓均无 LICENSE（GitHub API `license: null`，`private: false`）；只能改写 + 出处，不能复制原文进 MIT 公开仓 |

---

**放行**：三条命门都填了、都能被「有 / 部分 / 没有」回答，就可以开始取材。
