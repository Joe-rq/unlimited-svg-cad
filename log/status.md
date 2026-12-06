# 当前状态

最近更新：2026-12-04（补齐 12-02～12-03 欠账）

只放当前状态：每轮工作结束覆盖更新，不追加历史，全文不超过 200 行。历史看 git log。

## 假设

- research/h001-pilot-smoke — **已宣判 supported**（2026-12-02 00:16，c43b100）。冻结 d507706 + receipt 6716876（signed_off_by Sato）；注册重跑 s001（单次尝试，2026-12-01 23:55）：SMOKE_PASS（loss 3.7585→2.0992，10 步严格单调、全有限），VERIFY_PASS 7/7，check.sh 通过、哈希核对一致；L4，466 秒，$0.162。研究记录 studies/s001-registered-smoke/record.md，issue #3 已关闭。探索性冒烟（旧代码，loss→2.0953）与注册版一致但不计入宣判。说明：运行中途 SSH 断开、modal exit 码未观测到，不影响宣判（依据 Volume 产物）。**成本实测 4.95 s/sample（预估 0.50 的 10 倍）**：pilot 5k ~$8.55、20k ~$34、全量 ~$270，MODAL_EVAL 已按实测修订。
- research/h002-pilot-5k — **两段式基线先行（issue #6 采纳）。基线段已完成（2026-12-02，78356e7）**：50 张 held-out 原版基线，可渲染率 0.980（49/50）、线条 F1（可渲染）均值 0.8739 / 中位 0.9282、11 张满分；错误五类，微调目标锁 **A+C**（A 多画边 4 张 + C 长方体画成楔形 3 张 = 7/50；B 坐标漂移 4、D 粗填充 1、E 生成跑飞 1 只记录）。产物 runs/h002-baseline-full50/（含 error-classes.md），Volume runs/h002-baseline/base-for6faoe。**微调段 prereg 已修订（20261201-pilot-5k）**：主指标 A+C ≤3/50，守卫 可渲染率 ≥0.980、F1 ≥0.8739，4–6 判 uncertain；500–1000 张 LoRA r=16，固定 500 步约 $7–9。**未冻结：缺 foreknowledge.human（只能 Sato 填）**，填完 → 对抗评审 → 冻结（prereg 单独 commit + receipt 另 commit）→ 才准跑微调。跟踪 issue #8。

## 研究记录

- exp001 探索性冒烟（2026-12-01 19:16）：SMOKE_PASS，loss 3.7585→2.0953；日志 runs/r001-pilot-smoke/smoke-exploratory-20261201.log；结论 docs/experiments/exp001-forward-smoke/README.md。
- s001 注册冒烟（2026-12-01 23:55）：success，见上方 h001。
- h002 基线：probe3（5 张，F1 0.9252，5/5 可渲染）→ full50（50 张，数字见上方 h002）；probe1/2 因 Volume 路径问题失败，教训已记 baseline-report.md（镜像不放项目文件、输出目录不在 Volume 上即 loud fail）。

## 论文

- papers/usvg-tech-report/ — 待 h002 结论后生成（/research-workflow paper，账本门禁：假设已结论、哈希一致）。

## 阻塞与下一步

- **冻结已完成（2026-12-05）**：C=cb7a6ca / R=a19ebd7 / tag h002-freeze；训练已启动（attempt 20055d77…）。原"等待签到"条目作废。
- ~~冻结等待 Sato 签 receipt~~：prereg 已按 17 轮评审修订完毕，机验通过；receipt 草稿待生成。签完后 C（prereg commit）→ R（receipt+manifest）→ tag `h002-freeze` → push → 训练（约 $7–9，Sato 已授权冻结后直接开跑）。
- **h003-B 已终止**（3 轮评审仍 FAIL；不冻结不训练；仅冒烟 $0.3）。h003 以 A（矢量仪器 83.7%）+D（后处理上界）收尾。
- **h002 已收口：failure**（守卫跌破：可渲染率 0.940<0.980，F1 0.7161<0.8565；base 复测与基线逐位一致）。A+C 盲标不做（Sato 2026-12-05 决定）。
- 后续：conclusion.md、issue #4/#6/#8 收口；全量/20k 预算另议。


- **下一步唯一缺口**：Sato 填 h002 `foreknowledge.human` → 对抗评审 + 冻结 → 跑微调段（$7–9，预算内）。
- 预算拍板：v1.c 20k ~$34、全量 157k ~$270 超 $30/月，等 Sato。
- GitHub issues（https://github.com/Joe-rq/unlimited-svg-cad/issues）：#8 为当前跟踪项（微调待冻结）；#4/#6 待微调段结果结；#1 #2 #5 OPEN；#3 CLOSED。
