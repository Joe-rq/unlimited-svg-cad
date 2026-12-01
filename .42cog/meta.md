# Unlimited-SVG CAD LoRA 训练 — 项目身份

<meta>
  <document-id>usvg-meta</document-id>
  <version>1.0.0</version>
  <project>Unlimited-SVG CAD LoRA 训练</project>
  <type>Project Metadata</type>
  <created>2026-12-01</created>
</meta>

## Document Purpose

这个系统的**项目身份**：它是什么、归谁、在哪、跟谁交接。

**这里只描述事实，不定规矩。** 怎么干看 `CLAUDE.md`，产出该长什么样（含命名）看 `specs/`，
朝哪儿使劲看 `intent.md`，有哪些改不了的现实看 `real.md`。

---

<project-info>

## 身份

- **系统名**：Unlimited-SVG CAD LoRA 训练 ｜ **系统码**：`usvg` ｜ **开仓**：2026-12-01
- **一句话定位**：在 Modal $30/月额度内，给百度 Unlimited-SVG 做机械 CAD 工程图的 LoRA 后训练
- **负责人**：Sato（Joe-rq）
- **状态**：在建

## 位置

- **作品区**：`runs/` —— 装一次训练 run（`runs/rNNN-<短名>/`）
- **远程仓库**：https://github.com/Joe-rq/unlimited-svg-cad
- **与默认六组的差异**：作品区不用默认 `works/`，用 `runs/`（一次 run 一个子目录）；`data/` 是本项目原有的数据目录（CAD-VGDrawing 落点），与 `vault/` 并存

## 交接

这个系统在更大的链条里是哪一环：

```
（上游）──给我──▶  Unlimited-SVG CAD LoRA 训练  ──我给出──▶（下游）
```

| | 是谁 | 交接什么 | 怎么交 |
|---|---|---|---|
| 上游 | Baidu Unlimited-SVG（baidu/Unlimited-SVG） | 基础模型权重 + 推理代码 | HF 下载，见 docs/ |
| 上游 | CAD-VGDrawing / Drawing2CAD | 157,591 组 SVG→CAD 对 | Sato 从 Google Drive 下载，落 `data/cadvg/svg_raw/` |
| 上游 | Modal | GPU 算力（L4 / A100-40GB）+ Volume | `modal run modal/app.py` |
| 下游 | （暂无） | LoRA adapter + eval 报告，供 Unlimited-SVG 推理使用 | `runs/rNNN-*/` |

**没有上下游就写「独立系统」**——但先想一想，多数系统都有。

## 依赖

| 依赖 | 版本 | 缺了会怎样 |
|---|---|---|
| Python | 3.12（见 `.python-version`） | 训练/准备脚本跑不了 |
| torch / transformers | 2.6.0 / 4.46.3（见 requirements.txt） | 模型加载不了 |
| peft / trl / datasets / cairosvg | 见 requirements.txt | LoRA 训练 / 数据准备跑不了 |
| Modal CLI + 账号 | Starter $30/月额度 | 没有 GPU 可训 |
| CAD-VGDrawing 数据 | 157,591 对，落 `data/cadvg/svg_raw/` | prepare_data.py 拒绝运行 |
| git / gh | — | 不能提交与推送 |

**换台机器能不能跑起来，看这张表填得全不全。**

</project-info>

---

元数据变了就地改，不留历史——**历史在提交链里**。
