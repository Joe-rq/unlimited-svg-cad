# h006：矢量评估与真实 CAD OOD（评估侧准备）

> issue： [#18](https://github.com/Joe-rq/unlimited-svg-cad/issues/18) ｜ 关联：#16（h004）、#17（h005）
> 定位：**评估侧准备**，不是注册实验（无 prereg、无训练、$0 CPU）。
> 预算纪律：2026-12-07 预算冻结延续；本目录全部工作在 $0 内完成。

## 文件

| 文件 | 内容 |
|---|---|
| `perturbation-conclusion.md` | 矢量指标作为 Best-of-N tie-breaker 的合成扰动实验结论（2026-12-09，评审修复后版） |
| `ood-prep.md` | 真实工程图 OOD 数据准备：20 件开源 PDF 图纸、提取管线、文字评估口径 |
| `ood-manifest.json` | 入库的 OOD 元数据清单（repo/commit/URL/sha256/许可/状态） |
| `implementation-notes.md` | 与 spec 的偏离 + 五轮评审修复记录 |
| `review-limitations.md` | 超预算放行的限制登记（谁提的、为什么不改、影响范围） |

## 状态（2026-12-09）

- **Phase 1（矢量拓扑健康度）**：产物完成，**已按「超轮次预算放行」收口（Sato 裁决，2026-12-10）**——共 5 轮 codex/GPT 评审，P0 数量 5→4→3→2→3；前四轮 P0 全部修复，第 5 轮剩余 P0/P1（dup 分簇/团求解/角度边界等）登记于 `review-limitations.md`。**核心结论不受影响**（F1/selector 盲区、顺序红利、dup 筛选信号均经评审独立复算）；`dup_seg_len_ratio` 不接入生产选择器。当前读数：
  `scripts/eval_vector_metrics.py`（节点冗余度 / 重合线段比例 / SVG→DXF 完整性）+ **68 项单测** +
  36 件 GT 自检（两次运行逐位一致）+ 252 行扰动实验（解析期望，无抽签噪声）。
  结论：**F1/selector 盲区成立**（add/split_dup 的 F1=1.0、selector=1.0，平均重合比例 1.85×/10.4× 基线）；
  `dup_seg_len_ratio` 头部组期望 **67.1% vs 随机 49.4%（+17.7pp）**、完全并列组 **88.7% vs 59.7%（+29.0pp）**——
  有真实的 tie-breaker 信息，但所选候选的期望 GT F1 比随机低约 0.02 个百分点（0.998917 vs 0.999149），不是免费胜利；
  `node_redundancy` 仅 +2.4~3.1pp，不推荐；dxf 指标本池无区分度。
  **argmax 顺序红利实证**：同一批数据正向顺序 36/36、反向顺序 0/36。
- **Phase 2（真实 CAD OOD）**：数据准备完成。20 件 Voron GPL-3.0 PDF（commit pin + 逐件 sha256 + 提取退出码/
  PNG 解码/文字层三态校验）全部 validated；**生成与盲评不在本期**（需 GPU 预算）。
  入库清单：`ood-manifest.json`（元数据）。
- **Phase 3（多视图 Stage 2）**：未启动，Gate 条件见下。

## 与既有链路的关系

- `eval_render.py` 被 h004 冻结链（freeze-manifest + `h004_gate.py` code-sha）绑定，**未改动**；
  新指标落独立脚本 `scripts/eval_vector_metrics.py`，复用 `h003_vector_ac2.py` 的 transform 辅助。
- h004 的 selector 未改动；new tie-breaker 只在实验中评估，未接入生产路径。
- 对 h005 的直接含义：RFT 正样本若只用 F1 过滤，会把「重复画线」（F1 盲区）的候选当满分样本；
  建议在 h005 数据收集阶段给 `dup_seg_len_ratio` 设上限（阈值需在真实候选上标定）。

## Stage 2 多视图 Gate（登记，不启动）

来自 issue #18：「仅当 Phase 1 与 Phase 2 均通过 Gate 后，再解锁 Stage 2（Front/Top/Right 多视图联合训练与评估）」。

| Gate | 条件 | 当前状态 |
|---|---|---|
| Phase 1 | 矢量指标可复算、CPU 可重跑；扰动实验结论落盘 | ✅ 达成（带登记限制放行，见 review-limitations.md） |
| Phase 2 | OOD 盲测报告含逐件指标与限制（含生成执行） | ⏳ 数据就绪，生成待预算解冻 |
| Stage 2 解锁 | Phase 1 且 Phase 2 均通过，另立 prereg | ❌ 未满足 |
