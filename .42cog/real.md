# Unlimited-SVG CAD LoRA 训练 — 现实约束

<meta>
  <document-id>usvg-real</document-id>
  <version>1.0.0</version>
  <project>Unlimited-SVG CAD LoRA 训练</project>
  <type>Reality Constraints</type>
  <created>2026-12-01</created>
</meta>

## Document Purpose

这个系统**改不了的那些条件**。

决策前置化的载体：**开工前把需要你拍板的现实一次性定死，干活中不再反复问你。**
这里写的是**现实**（就是这样），不是**规矩**（应该这样）——规矩在 `CLAUDE.md`。

---

<real>

## 日程

- 截止日期 / 交付节奏：无硬性截止；节奏是 Month 1 跑 pilot 5k + 20k 并测准真实 sec/sample，Month 2 再跑全量 157k（A100-40GB）
- 一次交付的形态是什么：`runs/rNNN-<短名>/` 下的一次训练 run（config 副本 + LoRA adapter + eval 报告 + 成本记录）
- 谁在等这个东西：Sato 自己；无外部交付方

## 底线红线

**越过就出事的那几条**，不是「最好不要」，是「不可以」。

- 合规 / 保密 / 隐私：Modal token、Kaggle token 绝不进聊天、不进仓库；CAD-VGDrawing 商用前先核 DeepCAD 数据许可（目前说法不清）
- 不可对外说的：账号密钥类信息
- 必须保住的最低标准（＝验证红线）：见 `intent.md` 的「作品区」小节

## 资源现实

- 模型 / 账号 / 额度：Unlimited-SVG（baidu/Unlimited-SVG，6.67GB BF16）；Modal Starter $0/月 + $30/月免费额度（按月续，假设不结转）；L4 $0.80/h，A100-40GB $2.10/h
- 硬件 / 网络：本地三台机器均无 CUDA（Lenovo 4 核、Mac mini M4、Win i5-1135G7），训练只能在 Modal 上跑；Modal Functions 可抢占，须每 500 步 checkpoint 到 Volume
- 人手：Sato 一人；Muse 负责脚手架、验证与记录

## 使用者现实

**给谁用，他们真实是什么条件**——这一节最常被跳过，也最容易让系统白做。

- 他们手上有什么工具、什么水平：Sato 本人，AI-native FDE，会自己跑 `modal setup` / `modal run`、自己下载 CAD-VGDrawing 数据
- 一次能记住几件事（认知负荷上限）：每次只推进一个 run，结论写进 board.md 再开下一个
- 在什么环境里用（系统、设备、有没有网）：Muse 侧是 Linux 沙箱（无 GPU），Sato 侧是 Lenovo PC / Mac mini / Win 笔记本

</real>

---

**任何一条变了，回来改。** 现实变了而这份没变，后面所有判断都是按旧世界做的。
