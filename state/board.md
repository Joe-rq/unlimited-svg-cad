# Unlimited-SVG CAD LoRA 训练 · 状态板（给 AI · 跨会话唯一接续点）

> 开工先读 `CLAUDE.md` + **`.42cog/` 四份**（`intent` · `real` · `cog` · `meta`）+ 本文件 + `state/memory/MEMORY.md`。
> **非轮规则：每轮有效工作必更新本文件**（倒序追加，新的在上，带日期与 commit hash）。
> 每完成一个可命名的逻辑单元存一次；破坏性操作之前也存一次。这是给你自己留的后路，不是给别人看的历史。

> ## 🌱 系统开仓（2026-12-01 第一轮）
> `aias-meta-init` 生成六组骨架：① `README.md` `CLAUDE.md` `.42cog/` `specs/` ② `vault/` `notes/` `resources/` ③ `skills/` `scripts/` `plugin.json` ④ `runs/` ⑤ `state/` `docs/` ⑥ `_build/` `_tmp/` `_archive/`（忽略）。
> **收敛方向**（草稿，待人确认）：见 `.42cog/intent.md`——**那句话只有一份，别抄到这里来**。
> **下一步**：确认收敛方向 → `usvg-research` 找依据、排真相源权重 → 回来改这一句。方向第一版粗是正常的，四步是循环。

> ## 2026-12-01 · init 落定（未提交）
> 跑了 `init.sh "Unlimited-SVG CAD LoRA 训练" runs usvg`；intent/real/cog/meta 四份已按本项目事实填成草稿（方向、真难题、不做清单、真相源权重、作品单位 `runs/rNNN-<短名>/`）；`git remote add origin https://github.com/Joe-rq/unlimited-svg-cad.git` 已配；`scripts/check-tools.sh` 专属段已填（modal + py-deps），本机跑下来缺 modal 与 torch 等包——符合预期，训练在 Modal 上跑，不在这台沙箱上装；`.python-version` 锁 3.12。本地 `.git` 刚建，全部文件尚未提交——按 CLAUDE.md 铁律 14，等你确认再提交/推送。
> 冒烟测试（2026-12-01）：只喂 `.42cog/intent.md` 的新会话答齐三句——方向、不做清单、下一步（pilot 5k 10 步冒烟，先验 forward() 能否接 Trainer）。方向写清了，通过。

> ## 2026-12-01 · research 001_github-refs 落定（未提交）
> 找了 6 个方向，5 个仓 clone 进 `resources/`（MolSeek-OCR、Drawing2CAD、star-vector、Finetune-Qwen2.5-VL、Unlimited-SVG），2 个只查未 clone（LLaMA-Factory、ms-swift PR #6238）。结论：MolSeek-OCR 的 LoRA SFT 管线可借模式不可直接套（模型类不同）；star-vector 给了 SVG 评测度量清单；全网没有 Unlimited-SVG 的训练代码。五份文件在 `docs/research/001_github-refs/`，结论已落 `vault/truth/001-github-refs.md`。待拍板三条见 decision.md；待补缺口是 pilot 10 步冒烟（exp001）。
> 放行冒烟测试（2026-12-01）：只喂 decision.md 的新会话答齐三句——选了什么、舍了什么、哪里要拍板。通过。
> 拍板（2026-12-01）：三条全部按建议定——train_lora.py 只借模式自己写；STEP2SVG 第二阶段再说（已记进 sources.md 备查）；搜框架到此为止。research 001 收口。
> proto（2026-12-01）：r001-pilot-smoke 定标完成——standard.md 7 条硬约束、negatives.md 15 闸+5 核对、check.sh 自测通过。关键发现：forward() 契约已从 modeling_unlimitedsvg.py 源码确认（labels 的 CE loss 在 :540-602，图像三件套 :372-515，vision 在 no_grad 下跑），train_lora.py 已按此写好 collator + Trainer + --smoke，modal/app.py 加了 forward_smoke；exp001 待 Sato 跑（需先下载 CAD-VGDrawing 并 modal setup）。
