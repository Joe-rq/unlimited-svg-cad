# 当前状态

最近更新：2026-12-01 22:0x CST

只放当前状态：每轮工作结束覆盖更新，不追加历史，全文不超过 200 行。历史看 git log。

## 假设

- research/h001-pilot-smoke — foreknowledge.human=7 已填，必填闸通过；**已冻结并已宣判 success**：冻结 commit **d507706**，receipt commit **6716876**（signed_off_by Sato）。**注册重跑 attempt-01（单次尝试）2026-12-01 23:55 CST 完成：SMOKE_PASS（loss 3.7585→2.0992，10 步严格单调，全有限），VERIFY_PASS 7/7，check.sh 通过，哈希核对全一致 → success。** 研究记录 research/h001-pilot-smoke/studies/s001-registered-smoke/record.md，结论 conclusion.md（supported），hypothesis.md 状态 supported，issue #3 已关闭。说明：运行中途 SSH 断开，modal 客户端 exit 码未观测到，主机日志截断——不影响宣判（依据 Volume 产物）。L4，466 秒，$0.162。**探索性冒烟（旧代码）SMOKE_PASS**（loss 3.7585→2.0953）与本次一致，但不计入宣判。**成本实测 4.95 s/sample（预估 0.50 的 10 倍）**：pilot 5k ~$8.55，20k ~$34 超预算，全量 ~$270——MODAL_EVAL 已按实测修订，全量预算等 Sato 拍板
- research/h002-pilot-5k — 草稿；评测度量与阈值未定，不可冻结

## 研究记录

- exp001 探索性冒烟（2026-12-01 19:16）：SMOKE_PASS，loss 3.7585→2.0953；日志 `runs/r001-pilot-smoke/smoke-exploratory-20261201.log`；结论见 `docs/experiments/exp001-forward-smoke/README.md`。注册版 s001 待冻结后用合并代码重跑
- （h001 的 s001 待冒烟跑完后从日志与 smoke_report.json 补写）

## 论文

- papers/usvg-tech-report/ — 待 h001/h002 结论后生成（`/research-workflow paper`，账本门禁：假设已结论、哈希一致）

## 阻塞与下一步

- 下一步：h001 已结（supported）；v1.b（pilot 5k，500 步，约 $8.55）待 Sato 拍板；h002 评测度量与阈值待定（#4）；全量 157k 预算（实测 ~$270）等 Sato 拍板
- 项目管理：GitHub issues #1–#5（见 https://github.com/Joe-rq/unlimited-svg-cad/issues）；#1 最新评论为第七轮总结（issuecomment-7312716653），#2 为冻结程序更新（issuecomment-7312717301）
